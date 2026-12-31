"""Real outages: does the method name the network or country that the published record names?

The answer key (results/incidents/incidents.csv) comes from Cloudflare's quarterly disruption reports.  The
evidence is something else entirely: RIPE Atlas probes that ping three root servers every 240 seconds.

    python experiments/incidents.py fetch --split dev --data data/incidents     # needs the network
    python experiments/incidents.py analyse --data data/incidents --split dev
"""

import argparse
import bz2
import csv
import gzip
import http.client
import json
import math
import random
import sys
import time
import urllib.request
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TARGETS = {1001: "K", 1005: "I", 1008: "L"}  # built-in IPv4 pings to three root servers
STEP = 240
CONTROLS = (-1, -7)
CALIBRATION = [-d for d in range(2, 29) if d != 7]
N_CAL, MIN_CAL = 10, 5
API = "https://atlas.ripe.net/api/v2/measurements/{}/results/?start={}&stop={}&probe_ids={}&format=txt"
DIRECTORY = "https://ftp.ripe.net/ripe/atlas/probes/archive/{0:%Y}/{0:%m}/{0:%Y%m%d}.json.bz2"


# ---------------------------------------------------------------- incidents and windows
def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def incidents(split=None):
    with open(ROOT / "results/incidents/incidents.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["t0"], r["t1"] = utc(r["start"]), utc(r["end"])
        r["truth"] = {("AS" if r["kind"] == "network" else "CC") + x for x in r["truth"].split(";")}
    return [r for r in rows if split in (None, "all", r["split"])], rows


def window(r):
    """Whole rounds well inside the reported interval: one hour if it is long enough, never less than 5 rounds."""
    minutes = (r["t1"] - r["t0"]).total_seconds() / 60
    skip = 30 if minutes >= 120 else 15 if minutes >= 45 else 5
    rounds = int(min(60, minutes - skip) * 60 // STEP)
    return r["t0"] + timedelta(minutes=skip), rounds


def days(r, every):
    """Day offsets: the incident, quiet controls, calibration.  Known disturbances of the same place are avoided."""
    start, rounds = window(r)
    busy = [(utc(a), utc(b) + timedelta(days=1)) for a, b in
            (x.split("..") for x in r["skip"].split(";") if x)]
    busy += [(o["t0"], o["t1"]) for o in every if o is not r and o["country"] == r["country"]]

    def quiet(d):
        a = start + timedelta(days=d)
        b = a + timedelta(seconds=STEP * rounds)
        return b <= r["t0"] and not any(a < hi and lo < b for lo, hi in busy)

    cal = [d for d in CALIBRATION if quiet(d)][:N_CAL]
    return [0], [d for d in CONTROLS if quiet(d)], cal


# ---------------------------------------------------------------- download
def get(url, tries=6):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "gray-failure-research", "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=90) as f:
                body = f.read()
                return gzip.decompress(body) if f.headers.get("Content-Encoding") == "gzip" else body
        except (OSError, EOFError, http.client.HTTPException, zlib.error) as e:  # includes a cut-off answer
            if i == tries - 1 or getattr(e, "code", 500) in (400, 404):
                raise
            time.sleep(5 * 2 ** i)


def panel(r, probes, every):
    """Up to 10 probes in each of the 40 largest networks, and 30 others, in the incident's country and in 4
    more countries drawn at random.  The same rule for every country; the answer is not marked.  A country with
    an outage of its own on the list at the same time is not drawn: the answer key would call it wrong."""
    also = {o["country"] for o in every if o["t0"] < r["t1"] and r["t0"] < o["t1"]}
    rng = random.Random(r["id"])
    by_cc = defaultdict(lambda: defaultdict(list))
    for p in probes:
        if p.get("status") == 1 and p.get("asn_v4") and p.get("country_code"):
            by_cc[p["country_code"]][p["asn_v4"]].append(p["id"])
    others = sorted(c for c, a in by_cc.items() if c not in also and sum(map(len, a.values())) >= 8)
    out = {}
    for cc in [r["country"], *rng.sample(others, 4)]:
        ases = sorted(by_cc[cc].items(), key=lambda x: (-len(x[1]), x[0]))
        big = [(a, ids) for a, ids in ases if len(ids) >= 3][:40]
        rest = [(a, i) for a, ids in ases[len(big):] for i in sorted(ids)]
        for a, ids in big:
            out.update({i: (cc, a) for i in rng.sample(sorted(ids), min(10, len(ids)))})
        out.update({i: (cc, a) for a, i in rng.sample(rest, min(30, len(rest)))})
    return out


def rounds_of(target, t0, rounds, ids):
    """Per probe, bit masks of the rounds that were reported and of the rounds that were answered."""
    t0 = int(t0.timestamp())
    seen, ok = Counter(), Counter()
    for part in (ids[i:i + 700] for i in range(0, len(ids), 700)):
        body = get(API.format(target, t0, t0 + rounds * STEP - 1, ",".join(map(str, part))))
        for line in body.splitlines():
            m = json.loads(line)
            b = (m["timestamp"] - t0) // STEP
            if 0 <= b < rounds:
                seen[m["prb_id"]] |= 1 << b
                if m.get("rcvd"):
                    ok[m["prb_id"]] |= 1 << b
    return {p: (seen[p], ok[p]) for p in seen}


def fetch(r, every, out, pool, back=1):
    path = out / f"{r['id']}.json.gz"
    if path.exists():
        return f"{r['id']} already there"
    day = r["t0"] - timedelta(days=back)
    who = panel(r, json.loads(bz2.decompress(get(DIRECTORY.format(day))))["objects"], every)
    ids = sorted(who)
    start, rounds = window(r)
    incident, control, cal = days(r, every)
    jobs = {(d, t): pool.submit(rounds_of, t, start + timedelta(days=d), rounds, ids)
            for d in incident + control + cal for t in TARGETS}
    got = {k: f.result() for k, f in jobs.items()}
    rec = dict(id=r["id"], rounds=rounds, start=start.isoformat(), control=control, calibration=cal,
               panel={p: who[p] for p in ids},
               windows={d: {p: [got[d, t].get(p, (0, 0)) for t in TARGETS] for p in ids
                            if any(p in got[d, t] for t in TARGETS)} for d in incident + control + cal})
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps(rec, separators=(",", ":")).encode()))
    tmp.replace(path)
    return f"{r['id']}: {len(ids)} probes, {len(rec['windows'])} windows of {rounds} rounds"


# ---------------------------------------------------------------- evidence
def outcomes(rec, d):
    """Per probe: is it cut off (too many rounds that no target answered)?  If not, which targets does it miss
    although others answer?"""
    full = rec["rounds"]
    out = {}
    for p in rec["panel"]:
        w = rec["windows"][str(d)].get(p, [(0, 0)] * len(TARGETS))
        alive = 0
        for _, ok in w:
            alive |= ok
        live = alive.bit_count()
        cut = live < (1 - LOST) * full
        out[p] = (cut, None if cut else [ok.bit_count() < (1 - LOST) * live for _, ok in w])
    return out


LOST = 1 / 3  # a probe or a path counts as failed when at least this share of its rounds is lost
STRENGTH = 2.0  # best leave-one-day-out prediction on the quiet days of the older outages
FLOOR = 0.005  # ten clean days cannot show a rate below this


def baselines(rec):
    """Baseline probability of each outcome per probe, from the calibration days, shrunk to the panel's mean."""
    cal = [outcomes(rec, d) for d in rec["calibration"]]
    keep = [p for p in rec["panel"] if sum(not c[p][0] for c in cal) * 2 >= len(cal)]
    cut = {p: (sum(c[p][0] for c in cal), len(cal)) for p in keep}
    miss = {(p, i): (sum(c[p][1][i] for c in cal if c[p][1]), sum(c[p][1] is not None for c in cal))
            for p in keep for i in range(len(TARGETS))}

    def shrink(t):
        m = max(sum(k for k, _ in t.values()) / max(sum(n for _, n in t.values()), 1), 1e-3)
        return {x: max(FLOOR, (k + STRENGTH * m) / (n + STRENGTH)) for x, (k, n) in t.items()}

    return keep, shrink(cut), shrink(miss)


def evidence(rec, d, base=None):
    from rashomon import Evidence

    keep, p_cut, p_miss = base or baselines(rec)
    size = Counter(rec["panel"][p][1] for p in keep)
    ccs = sorted({rec["panel"][p][0] for p in keep})
    ases = sorted(a for a, n in size.items() if n >= 3)
    loci = ["atlas"] + [f"CC{c}" for c in ccs] + [f"AS{a}" for a in ases]
    roots = [f"root{t}" for t in TARGETS.values()]
    loci += roots + [f"{x}->{t}" for x in loci[1:] for t in roots]
    ev = Evidence(loci)
    now = outcomes(rec, d)
    for p in keep:
        cc, a = rec["panel"][p]
        net = [f"AS{a}"] if size[a] >= 3 else []
        cut, miss = now[p]
        ev.add(["atlas", f"CC{cc}", *net], 1, int(cut), -math.log1p(-p_cut[p]), label=p)
        for i, t in enumerate(TARGETS.values()):
            if miss:
                ev.add([f"root{t}", *(f"{x}->root{t}" for x in [f"CC{cc}", *net])], 1, int(miss[i]), -math.log1p(-p_miss[p, i]),
                       label=(p, t))
    return ev.build()


# ---------------------------------------------------------------- methods and scoring
def rashomon(design, alpha=0.01):
    from rashomon import Rashomon

    return [set(f.loci) for f in Rashomon(alpha=alpha, max_faults=30).diagnose(design).findings]


def flock(design, rho, p_bad):
    from rashomon.baselines import flock as run

    return [{l} for l in run(None, design, p_bad=p_bad, grid=(rho,), max_faults=30)[1][0][1]]


def shares(rec, d, keep):
    """Share of probes in each network and country that are cut off or miss at least one target."""
    now = outcomes(rec, d)
    n, k = Counter(), Counter()
    for p in keep:
        cc, a = rec["panel"][p]
        for l in (f"CC{cc}", f"AS{a}"):
            n[l] += 1
            k[l] += now[p][0] or any(now[p][1])
    return {l: k[l] / n[l] for l in n if n[l] >= 3}


def majority(rec, d, keep, x):
    """What a dashboard does: a network or country is in trouble when at least a share x of its probes is."""
    return [{l} for l, s in shares(rec, d, keep).items() if s >= x]


def verdict(named, country_of):
    """The networks and countries named, without networks inside a country that is itself named.  Naming a
    network's path to one target names the network; a target by itself is neither network nor country."""
    named = [frozenset(l.split("->")[0] for l in s) for s in named]
    named = list(dict.fromkeys(s for s in named if not all(l.startswith("root") for l in s)))
    ccs = {l for s in named for l in s if l.startswith("CC")}
    return [s for s in named if not all(l.startswith("AS") and country_of.get(l) in ccs for l in s)]


def judge(named, truth):
    hit = any(s & truth for s in named)
    return hit, hit and all(s & truth for s in named)


def elsewhere(named, truth, country, home):
    """Does it name anything outside the affected country?  Networks that depend on the failed one are inside it."""
    return any(not s & truth and not any(home.get(l, l) == f"CC{country}" for l in s) for s in named)


def load(path, r):
    return json.loads(gzip.decompress((path / f"{r['id']}.json.gz").read_bytes()))


def visibility(rec, r, keep):
    """Did the outage leave a mark on the probes of the place in the answer key?  No method's output is used.
    For each kind of trouble (cut off, or no answer from one target): at least 2 probes have it, their share is at
    least 10 points above normal, and it is higher than on every normal day."""
    mine = [p for p in keep if r["truth"] & {f"AS{rec['panel'][p][1]}", f"CC{rec['panel'][p][0]}"}]
    largest = max(Counter(rec["panel"][p][1] for p in mine).values(), default=0) if r["kind"] == "network" else len(mine)
    n = max(len(mine), 1)

    def trouble(d):
        now = outcomes(rec, d)
        return [sum(now[p][0] for p in mine)] + [sum(now[p][0] or now[p][1][i] for p in mine) for i in range(len(TARGETS))]

    now, before = trouble(0), [trouble(d) for d in rec["calibration"]]
    marks = []
    for i, k in enumerate(now):
        usual = sum(b[i] for b in before) / len(before)
        if k >= 2 and k - usual >= 0.1 * n and k > max(b[i] for b in before):
            marks.append((k - usual, k, usual, ("all", *TARGETS.values())[i]))
    best = max(marks, default=(0, now[0], sum(b[0] for b in before) / len(before), "-"))
    return dict(probes=len(mine), cut=best[1] / n, usual=best[2] / n, lost=best[3], testable=largest >= 3, visible=bool(marks))


def study(rec, r):
    """Everything the methods say about one incident: {day: {method: named}}."""
    base = baselines(rec)
    keep = base[0]
    home = {f"AS{a}": f"CC{c}" for c, a in (rec["panel"][p] for p in keep)}
    out = {}
    for d in [0, *rec["control"]]:
        design = evidence(rec, d, base)
        say = {"rashomon": rashomon(design)}
        for a in ALPHAS:
            say[f"rashomon {a:g}"] = rashomon(design, a)
        for rho in FLOCK_RHO:
            for p_bad in FLOCK_BAD:
                say[f"flock {rho:g} {p_bad:g}"] = flock(design, rho, p_bad)
        for x in SHARES:
            say[f"majority {x:g}"] = majority(rec, d, keep, x)
        out[d] = {m: verdict(s, home) for m, s in say.items()}
    seen = visibility(rec, r, keep)
    return dict(id=r["id"], panel=len(keep), said=out, home=home, **seen)


FLOCK_RHO = (1e-8, 1e-7, 1e-6, 1e-5, 1e-4, 1e-3, 1e-2)
FLOCK_BAD = (0.1, 0.2, 0.3, 0.4, 0.5, 0.8)
ALPHAS = (0.001, 0.05, 0.1, 0.2, 0.3)  # added after the result, to compare with Flock's other settings
SHARES = (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
MAIN = {"Rashomon": "rashomon", "Flock": "flock 1e-06 0.3", "Majority of probes": "majority 0.7"}  # best on the older half


def set_lost(x):
    global LOST
    LOST = x


def study_file(path, r):
    return study(load(path, r), r)


def name(sets):
    return " + ".join(sorted("/".join(sorted(s)) for s in sets)) or "nothing"


def report(todo, rows, split):
    from testbed.report import mcnemar, wilson

    truth = [r["truth"] for r in todo]
    every = list(rows[0]["said"][0])
    got = {m: [judge(s["said"][0][m], t) for s, t in zip(rows, truth)] for m in every}
    vis = [i for i, s in enumerate(rows) if s["visible"]]
    quiet = {m: [bool(v[m]) for s in rows for d, v in s["said"].items() if d] for m in every}
    away = {m: sum(elsewhere(s["said"][0][m], t, r["country"], s["home"]) for r, s, t in zip(todo, rows, truth)) for m in every}
    out = [f"# Real outages, {split} half", "",
           f"{len(rows)} outages, {sum(s['testable'] for s in rows)} with at least 3 usable probes in the right place, "
           f"{len(vis)} of them visible on those probes. {len(quiet[every[0]])} quiet windows.", "",
           "| Method | Exactly right, visible outages | Right one named, visible | Exactly right, all | Names another country's network, all | Quiet windows with a name |",
           "|---|---|---|---|---|---|"]

    def pct(k, n):
        lo, hi = wilson(k, n) if n else (0, 0)
        return f"{k}/{n} = {k / max(n, 1):.1%} ({lo:.0%}–{hi:.0%})"

    for label, m in MAIN.items():
        out.append(f"| {label} | {pct(sum(got[m][i][1] for i in vis), len(vis))} | {sum(got[m][i][0] for i in vis)}/{len(vis)} "
                   f"| {sum(x for _, x in got[m])}/{len(rows)} | {away[m]}/{len(rows)} | {sum(quiet[m])}/{len(quiet[m])} |")
    out.append("")
    ours = {i: got["rashomon"][i][1] for i in vis}
    tests = {label: mcnemar(ours, {i: got[m][i][1] for i in vis}) for label, m in MAIN.items() if m != "rashomon"}
    adj = 0.0
    for j, (label, (b, c, p)) in enumerate(sorted(tests.items(), key=lambda x: x[1][2])):
        adj = max(adj, min(1.0, p * (len(tests) - j)))
        out.append(f"- Against {label}: only Rashomon exactly right {b}, only {label} {c}; exact McNemar p = {p:.3g}, "
                   f"Holm {adj:.3g}.")
    out += ["", "| Visible outages | n | " + " | ".join(MAIN) + " |", "|---|---|" + "---|" * len(MAIN)]
    for key in ("kind", "severity", "cause"):
        for value in sorted({todo[i][key] for i in vis}):
            part = [i for i in vis if todo[i][key] == value]
            out.append(f"| {key}: {value} | {len(part)} | " + " | ".join(str(sum(got[m][i][1] for i in part)) for m in MAIN.values()) + " |")
    out += ["", "Every setting (exactly right on visible outages, quiet windows with a name):", ""]
    out += [f"- {m}: {sum(got[m][i][1] for i in vis)}, {sum(quiet[m])}" for m in every]
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("fetch", "analyse"))
    ap.add_argument("--split", choices=("dev", "test", "all"), required=True)
    ap.add_argument("--data", type=Path, default=ROOT / "data/incidents")
    ap.add_argument("--out", type=Path, default=ROOT / "results/incidents")
    ap.add_argument("--back", type=int, default=1, help="use the probe list from this many days before the outage")
    ap.add_argument("--lost", type=float, default=LOST, help="share of lost rounds that counts as failed")
    args = ap.parse_args()
    todo, every = incidents(args.split)
    if args.what == "fetch":
        args.data.mkdir(parents=True, exist_ok=True)
        failed = 0
        with ThreadPoolExecutor(8) as pool:  # at most eight requests at a time
            for r in todo:
                try:
                    said = fetch(r, every, args.data, pool, args.back)
                except Exception as e:  # one unreachable incident must not lose the others
                    failed += 1
                    said = f"{r['id']} FAILED: {e!r}"
                print(time.strftime("%H:%M:%S"), said, flush=True)
        sys.exit(bool(failed))
    absent = [r["id"] for r in todo if not (args.data / f"{r['id']}.json.gz").exists()]
    todo = [r for r in todo if r["id"] not in absent]
    with ProcessPoolExecutor(initializer=set_lost, initargs=(args.lost,)) as pool:
        rows = list(pool.map(study_file, [args.data] * len(todo), todo))
    args.out.mkdir(parents=True, exist_ok=True)
    text = report(todo, rows, args.split)
    if absent:  # the plan leaves these out and lists them
        text += f"\nLeft out because the measurements could not be downloaded: {', '.join(absent)}.\n"
    (args.out / f"{args.split}.md").write_text(text, encoding="utf-8", newline="\n")
    with open(args.out / f"{args.split}.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "window", "probes", "in_trouble", "normally", "targets_lost", "visible", "truth", *MAIN])
        for r, s in zip(todo, rows):
            for d, v in s["said"].items():
                w.writerow([r["id"], d, s["probes"], *(("%.2f" % s["cut"], "%.2f" % s["usual"], s["lost"], int(s["visible"]),
                            name([r["truth"]])) if d == 0 else ("", "", "", "", "nothing")), *(name(v[m]) for m in MAIN.values())])
    print(text)

if __name__ == "__main__":
    main()
