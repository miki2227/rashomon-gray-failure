"""One correction, four localizers, five sources of measured data.

    python experiments/measured/study.py run --split dev --out data/revision/dev.pkl
    python experiments/measured/study.py report --dev data/revision/dev.pkl --test data/revision/test.pkl --out results/measured

`run` stores for every window and system: (exact, right one named, number of names).  `report` picks the parameters of
every system, with and without the correction, on the development windows of the same source (`own`) or on those of the
other sources (`other`), as in a deployment without labelled faults.
"""

import argparse
import csv
import json
import pickle
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments"), str(ROOT / "experiments/measured"), str(ROOT / "testbed")]
SETS = {"outages": "Internet outages", "applications": "Two applications (RCAEval)", "hardware": "Flock's hardware testbed", "cluster": "Kubernetes cluster"}


def run(split, sets, workers):
    import cluster
    import flock_hw
    import outages
    import rca

    out = {}
    for name, (todo, f) in {"outages": (outages.jobs, outages.one), "applications": (rca.jobs, rca.one), "hardware": (flock_hw.jobs, flock_hw.rows), "cluster": (cluster.jobs, cluster.one)}.items():
        if name in sets:
            with ProcessPoolExecutor(workers) as pool:
                out[name] = [r for rows in pool.map(f, todo(split), chunksize=2) for r in rows if r["counts"]]
            print(name, split, len(out[name]), "windows", flush=True)
    return out


def wilson(k, n, z=1.96):
    if not n:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return max(0.0, (c - h) / d), min(1.0, (c + h) / d)


def tally(rows, m):
    """(exact, right, faults, healthy windows with a name, healthy windows)."""
    F, H = [r["res"].get(m, (0, 0, 0)) for r in rows if r["fault"]], [r["res"].get(m, (0, 0, 0)) for r in rows if not r["fault"]]
    return sum(bool(x[0]) for x in F), sum(bool(x[1]) for x in F), len(F), sum(x[2] > 0 for x in H), len(H)


def mcnemar(rows, a, b, healthy):
    """(windows only a gets right, only b, exact two-sided p); right means exact, or no name in a healthy window."""
    good = lambda r, m: (r["res"].get(m, (0, 0, 0))[2] == 0) if healthy else bool(r["res"].get(m, (0, 0, 0))[0])
    R = [r for r in rows if r["fault"] != healthy]
    x, y = sum(good(r, a) and not good(r, b) for r in R), sum(good(r, b) and not good(r, a) for r in R)
    return x, y, float(stats.binomtest(x, x + y, 0.5).pvalue) if x + y else 1.0


def holm(P):
    """Holm's correction of a list of p-values."""
    out, worst = [0.0] * len(P), 0.0
    for i, j in enumerate(sorted(range(len(P)), key=P.__getitem__)):
        out[j] = worst = max(worst, min(1.0, (len(P) - i) * P[j]))
    return out


def value(rows, m):
    """The tuning goal: share of exact answers minus share of healthy windows with a name."""
    e, _, nf, q, nh = tally(rows, m)
    return e / max(nf, 1) - q / max(nh, 1)


def tune(sources, system, variant, later=()):
    """Parameters with the largest mean value over the development windows of `sources`, the first ones on a tie."""
    keys = [m[1] for m in next(iter(sources.values()))[0]["res"] if m[0] == system and m[2] == variant and (len(m) < 4 or m[3:] == later)]
    full = lambda n, g: (system, g, variant, *(later if n == "cluster" else ()))
    score = lambda g: np.mean([value(r, full(n, g)) for n, r in sources.items()])
    return max(keys, key=lambda g: (round(score(g), 9), -keys.index(g)))


def report(dev, test, out):
    out.mkdir(parents=True, exist_ok=True)
    L, tests, table, by_part = [], [], [], []
    for name in [s for s in SETS if s in test]:
        rows = test[name]
        n, steps = tally(rows, None), [("plain",), ("later steps",)] if name == "cluster" else [()]
        L += [f"## {SETS[name]}: {n[2]} fault and {n[4]} healthy windows", "",
              "| system | parameters from | correction | parameters | exact | right one named | healthy windows with a name |", "|---|---|---|---|---|---|---|"]
        systems = [s for s in dict.fromkeys(m[0] for m in rows[0]["res"]) if not (name == "hardware" and s == "Flock")]
        for s in systems:
            for later in steps:
                for source in ["published", "tuned"] if s == "authors' code" else ["own", "other"] if s != "Rashomon" else ["-"]:
                    if source == "other" and name == "hardware":
                        continue  # loss rates of links are a hundred times smaller than failure rates of calls
                    used = {}
                    for t in ("alone", "time", "flow", "corrected"):
                        if not any(m[0] == s and m[2] == t for m in rows[0]["res"]):
                            continue
                        pick = {k: v for k, v in dev.items() if (k == name) == (source == "own") and (source == "own" or k != "hardware")}
                        g = tune(pick, s, "time" if t == "flow" and source == "other" else t, later or ("plain",)) if source in ("own", "other") else () if s == "Rashomon" else source
                        used[t] = m = (s, g, t, *later)
                        e, r, nf, q, nh = tally(rows, m)
                        c = [f"{100 * x:.1f}" for x in (*wilson(e, nf), *wilson(q, nh))]
                        tag = s + (" + later steps" if later == ("later steps",) else "")
                        L.append(f"| {tag} | {source} | {t} | {g if source in ('own', 'other') else '-'} | {e}/{nf} ({c[0]}-{c[1]}) | {r}/{nf} | {q}/{nh} ({c[2]}-{c[3]}) |")
                        table.append(dict(data=name, system=tag, source=source, correction=t, parameters=str(g), exact=e, right=r, faults=nf, named=q, healthy=nh))
                        if t in ("alone", "corrected"):
                            by_part.append((name, f"{tag} {t}" + (f" ({source})" if source != "-" else ""), m))
                    for h in (True, False):
                        tests.append((name, tag, source, "healthy windows" if h else "exact", *mcnemar(rows, used["corrected"], used["alone"], h)))
        L += ["", "Over every parameter setting (smallest to largest):", ""]
        for s in systems:
            for later in steps:
                for t in ("alone", "corrected"):
                    ms = [m for m in rows[0]["res"] if m[0] == s and m[2] == t and m[3:] == later]
                    if len(ms) > 2:
                        T = [tally(rows, m) for m in ms]
                        L.append(f"- {s}{' + later steps' if later == ('later steps',) else ''}, {t}, {len(ms)} settings: exact {min(x[0] for x in T)}-{max(x[0] for x in T)} of {T[0][2]}, healthy windows with a name {min(x[3] for x in T)}-{max(x[3] for x in T)} of {T[0][4]}")
        parts = defaultdict(list)
        for r in rows:
            parts[r["part"]].append(r)
        show = [(t, m) for d, t, m in by_part if d == name and "(other)" not in t]
        L += ["", "Per part: exact / faults, healthy windows with a name / healthy windows", "", "| part | " + " | ".join(t for t, _ in show) + " |", "|---|" + "---|" * len(show)]
        L += [f"| {p} | " + " | ".join("{}/{}, {}/{}".format(*(lambda x: (x[0], x[2], x[3], x[4]))(tally(R, m))) for _, m in show) + " |" for p, R in sorted(parts.items())] + [""]
    L += ["## Paired tests, with the correction against without", "", "| data | system | parameters from | measure | only with | only without | p |", "|---|---|---|---|---|---|---|"]
    L += [f"| {d} | {s} | {g} | {h} | {x} | {y} | {p:.2g} |" for d, s, g, h, x, y, p in tests] + [""]
    main = [t for t in tests if (t[1], t[2]) == (("authors' code", "tuned") if t[0] == "hardware" else ("Flock", "own"))]
    L += ["## The tests of the plan: Flock, tuned on the same source, Holm's correction over all of them", "", "| data | measure | only with | only without | p | corrected p |", "|---|---|---|---|---|---|"]
    L += [f"| {t[0]} | {t[3]} | {t[4]} | {t[5]} | {t[6]:.2g} | {p:.2g} |" for t, p in zip(main, holm([t[6] for t in main]))] + [""]
    (out / "report.md").write_text("\n".join(L), encoding="utf-8", newline="\n")
    with open(out / "table.csv", "w", newline="") as f:
        w = csv.DictWriter(f, table[0].keys())
        w.writeheader(), w.writerows(table)
    json.dump([dict(zip(("data", "system", "source", "measure", "with", "without", "p"), t)) for t in tests], open(out / "tests.json", "w"), indent=1)
    print("\n".join(L))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--split", choices=("dev", "test"), required=True), r.add_argument("--out", type=Path, required=True)
    r.add_argument("--sets", nargs="+", default=list(SETS)), r.add_argument("--jobs", type=int, default=8)
    r = sub.add_parser("report")
    r.add_argument("--dev", type=Path, required=True), r.add_argument("--test", type=Path, required=True), r.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.cmd == "run":
        old = pickle.load(open(a.out, "rb")) if a.out.exists() else {}
        pickle.dump(old | run(a.split, a.sets, a.jobs), open(a.out, "wb"))
    else:
        report(pickle.load(open(a.dev, "rb")), pickle.load(open(a.test, "rb")), a.out)


if __name__ == "__main__":
    main()
