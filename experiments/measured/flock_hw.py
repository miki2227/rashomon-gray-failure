"""The Flock authors' own hardware traces (10 switches, 48 hosts): their code, our version of it, and the correction.

    python experiments/measured/flock_hw.py --data data/revision/hw --bridge build/flock_bridge --split train
"""

import argparse
import pickle
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/measured")]
from clustered import View, answers, confirm  # noqa: E402
from rashomon import Evidence  # noqa: E402

SETS = {"wred": "wred/wred_traces", "corruption": "corr/packet_corruption_traces", "flap": "flap/link_flap_traces"}
PUBLISHED = [(0.003, 0.0002, -15.0), (0.001, 0.0001, -10.0)]  # losses, delays
# the authors' code without the correction: largest F-score (their measure) of the whole grid on the tuning half, first one on a tie
TUNED = {"wred": (0.002, 0.0008, -200.0), "corruption": (0.002, 0.0002, -20.0), "flap": (0.0002, 7e-05, -20.0)}
BRIDGE = ROOT / "data/revision/build/flock_bridge"
LATE = 10000  # us, the authors' limit for a delayed flow


def files(data, kind, train):
    """The authors' split: even seeds for tuning, odd seeds for the test, seeds below 30, one file left out."""
    out = []
    for f in sorted((data / SETS[kind]).glob("plog_*")):
        _, traffic, fault, _, seed = f.name.split("_")
        if int(seed) < 30 and (int(seed) % 2 == 0) == train and not (kind == "wred" and traffic == "skewed" and (fault, seed) == ("1", "6")):
            out.append(f)
    return out


def read(path, delay):
    """(truth, flows), a flow being (links on its path, sent, bad, source host, destination host)."""
    truth, flows, cur = set(), [], None
    for line in open(path):
        t = line.split()
        if t[0] == "Failing_link":
            truth.add(f"{t[1]}->{t[2]}")
        elif t[0] == "FID":
            cur = t
        elif t[0] == "SS":
            sent, lost, us = int(t[2]), int(t[3]), float(t[4])
        elif t[0] == "FPT":
            src, dst, ra, rb = cur[1:5]
            hops = t[1:] or ([ra] if ra == rb else None)
            if hops is None or sent <= 0:
                continue
            nodes = [src, *hops, dst]
            links = [f"{a}->{b}" for a, b in zip(nodes, nodes[1:])]
            flows.append((links, 1, int(us > LATE), src, dst) if delay else (links, sent, min(lost, sent), src, dst))
    return truth, flows


def evidence(flows, p0):
    loci = sorted({x for f in flows for x in f[0]})
    at, g = {}, []
    for f in flows:
        g.append(at.setdefault(tuple(f[0]), len(at)))
    g, n, k = np.array(g), np.array([f[1] for f in flows], float), np.array([f[2] for f in flows], float)
    ev, N, K = Evidence(loci), np.bincount(g, n), np.bincount(g, k)
    for path, i in at.items():
        ev.add(path, N[i], K[i], -np.log1p(-p0), label=i)
    d = ev.build()
    row = np.argsort(np.array(d.labels))  # group i of `at` is row row[i] of the design
    ids = lambda c: np.unique([f[c] for f in flows], return_inverse=True)[1]
    G = len(at)
    return d, {"flow": View(row[g], np.arange(len(g)), n, k, G), "source": View(row[g], ids(3), n, k, G), "destination": View(row[g], ids(4), n, k, G)}


def original(bridge, cases, settings):
    """Named components of the authors' code for every case and setting."""
    text, names = [str(len(cases))], []
    for flows in cases:
        loci = sorted({x for f in flows for x in f[0]})
        at = {x: i for i, x in enumerate(loci)}
        names.append(loci)
        text.append(f"{len(loci)} {len(flows)} {len(settings)}")
        text += [" ".join(map(repr, s)) for s in settings]
        text += [f"{f[1]} {f[2]} {at[f[0][0]]} {at[f[0][-1]]} {len(f[0]) - 2} " + " ".join(str(at[x]) for x in f[0][1:-1]) for f in flows]
    out = subprocess.run([str(bridge)], input="\n".join(text) + "\n", capture_output=True, text=True, check=True).stdout.split("\n")
    it = iter(out)
    return [[[loci[int(i)] for i in next(it).split()] for _ in settings] for loci in names]


def grid(delay):
    """The authors' parameter grid (GetBayesianNetParams)."""
    if delay:
        P, Q, R = np.arange(1, 11) * 1e-4, np.arange(1, 11) * 1e-5, [2.5, 5, 7.5, 10, 12.5, 15, 20, 25, 50, 100]
    else:
        P, Q, R = np.arange(2, 11) * 1e-3, np.arange(1, 9) * 1e-4, [5, 10, 15, 20, 25, 35, 45, 50, 100, 200]
    return [(round(float(p), 9), round(float(q), 9), -float(r)) for p in P for q in Q if q < p - 0.5e-4 for r in R]


VIEWS = {"flow": ["flow"], "corrected": ["flow", "source"]}


def one(job):
    path, kind, p0, bridge, settings, only = job
    truth, flows = read(path, kind == "flap")
    d, v = evidence(flows, p0)
    named, seen = {}, {}
    if not only:  # a link that loses 0.1% of its packets is worth naming
        sets = {t: [v[x] for x in vs] for t, vs in VIEWS.items()}
        named = {m: {x for f in said for x in f} for m, said in answers(d, sets, q_min=0.001).items()}
    step = 60  # their code keeps every hypothesis it visits, so a long grid goes to several processes
    for i in range(0, len(settings), step):
        for s, f in zip(settings[i:i + step], original(bridge, [flows], settings[i:i + step])[0]):
            named["authors' code", s, "alone"] = f = frozenset(f)
            if f not in seen:
                seen[f] = {t: {x for y in confirm(d, [v[x] for x in vs], sorted(f)) for x in y} for t, vs in VIEWS.items()}
            for t in VIEWS:
                named["authors' code", s, t] = seen[f][t]
    return path.name, truth, named


def score(rows):
    """Exact windows, fault windows, healthy windows with a name, healthy windows, mean precision and recall as in the paper."""
    F, H = [r for r in rows if r[0]], [r for r in rows if not r[0]]
    prec = np.mean([len(t & n) / len(n) if n else 1.0 for t, n in rows])
    rec = np.mean([len(t & n) / len(t) if t else 1.0 for t, n in rows])  # as in the authors' GetPrecisionRecall
    return sum(t == n for t, n in F), len(F), sum(bool(n) for _, n in H), len(H), round(float(prec), 3), round(float(rec), 3)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True), ap.add_argument("--bridge", type=Path)
    ap.add_argument("--split", choices=("train", "test"), required=True), ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--grid", action="store_true", help="the authors' whole parameter grid"), ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    res = {}
    with ProcessPoolExecutor(a.jobs) as pool:
        for kind in SETS:
            quiet = [f for f in files(a.data, kind, True) if "_0_0_" in f.name]
            tot = np.sum(list(pool.map(count, quiet, [kind == "flap"] * len(quiet))), 0)
            p0 = float(max(tot[1] / tot[0], 1e-4))
            S = grid(kind == "flap") if a.grid else [PUBLISHED[kind == "flap"], TUNED[kind]]
            rows = list(pool.map(one, [(f, kind, p0, a.bridge, S, a.grid) for f in files(a.data, kind, a.split == "train")]))
            res[kind] = rows
            t = {m: score([(tr, n.get(m, set())) for _, tr, n in rows]) for m in rows[0][2]}
            print(f"## {kind}: baseline {p0:.2e}; exact / faults, healthy named / healthy, precision, recall", flush=True)
            f1 = lambda x: 2 * x[4] * x[5] / max(x[4] + x[5], 1e-9)
            for m in sorted(t, key=lambda m: -f1(t[m]))[:12] if a.grid else t:
                print(f"{str(m):60s}", *t[m], f"F {f1(t[m]):.3f}")
    if a.out:
        pickle.dump(res, open(a.out, "wb"))


def jobs(split):
    """Test windows with the published and the tuned parameters of the authors' code (see TUNED)."""
    out, data = [], ROOT / "data/revision/hw"
    for kind in SETS:
        tot = np.sum([count(f, kind == "flap") for f in files(data, kind, True) if "_0_0_" in f.name], 0)
        out += [(f, kind, float(max(tot[1] / tot[0], 1e-4)), BRIDGE, list(dict.fromkeys([PUBLISHED[kind == "flap"], TUNED[kind]])), False) for f in files(data, kind, split == "dev")]
    return out


def rows(job):
    """Rows of the study."""
    name, truth, named = one(job)
    res = {}
    for m, x in named.items():
        hit = (bool(truth) and x == truth, bool(x & truth), len(x), len(x & truth))
        for tag in [t for t, s in (("published", job[4][0]), ("tuned", TUNED[job[1]])) if s == m[1]] if m[0] == "authors' code" else [m[1]]:
            res[m[0], tag, m[2]] = hit
    return [dict(id=f"{job[1]}/{name}", part=job[1], fault=bool(truth), counts=True, truth=sorted(truth), res=res)]


def count(path, delay):
    _, flows = read(path, delay)
    return sum(f[1] for f in flows), sum(f[2] for f in flows)


if __name__ == "__main__":
    main()
