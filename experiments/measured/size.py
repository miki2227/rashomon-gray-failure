"""How often does a test of one component fail on real quiet data?  A valid test at level a fails at most a share a.

    python experiments/measured/size.py --sets outages applications hardware cluster --split dev
"""

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments"), str(ROOT / "experiments/measured")]
from clustered import p_values  # noqa: E402

LEVELS = (0.05, 0.01, 0.001)


def quiet(name, split):
    """(design, {correction: views}) of every healthy window."""
    if name == "outages":
        import outages as M
        for r in M.I.incidents(split)[0]:
            p = ROOT / M.DATA[split]
            if not (p / f"{r['id']}.json.gz").exists() or r["id"].startswith("ua-"):
                continue
            rec = M.I.load(p, r)
            base = M.baselines(rec)
            for d in [*rec["control"], *rec["calibration"]]:
                des, v = M.design(rec, d, M.baselines(rec, d) if d in rec["calibration"] else base)
                yield des, {"independent": [], "time": [v["1 round"]], "corrected": [v["1 round"], v["3 rounds"], v["observer 3"]]}
    elif name == "applications":
        import rca
        for f in rca.files(split):
            d, v = rca.case(f, "healthy")
            yield d, {"independent": [], "time": [v["5 s"]], "corrected": [v["5 s"], v["30 s"], v["60 s"]]}
    elif name == "hardware":
        import flock_hw as M
        for kind in ("wred", "corruption", "flap"):
            healthy = lambda train: [f for f in M.files(ROOT / "data/revision/hw", kind, train) if "_0_0_" in f.name]
            tot = np.sum([M.count(f, kind == "flap") for f in healthy(True)], 0)
            for f in healthy(split == "dev"):
                d, v = M.evidence(M.read(f, kind == "flap")[1], float(max(tot[1] / tot[0], 1e-4)))
                yield d, {"independent": [], "time": [v["flow"]], "corrected": [v["flow"], v["source"]]}
    else:
        import cluster as M
        for r in M.jobs(split):
            if r["family"] == "healthy":
                yield r["d"], {"independent": [], **M.views(r["d"])}


def one(job):
    d, sets = job
    if not len(d.n):
        return None
    out = {}
    for t, vs in sets.items():
        p = p_values(d, vs)[0]
        out[t] = [len(p)] + [int((p <= a).sum()) for a in LEVELS] + [int(p.min() * len(p) <= 0.01)]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sets", nargs="+", default=["outages", "applications", "hardware", "cluster"])
    ap.add_argument("--split", choices=("dev", "test"), required=True), ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args()
    print("| quiet data | clusters | windows | tests | p <= 0.05 | p <= 0.01 | p <= 0.001 | windows with a name |\n|---|---|---|---|---|---|---|---|")
    for name in a.sets:
        with ProcessPoolExecutor(a.jobs) as pool:
            rows = [r for r in pool.map(one, list(quiet(name, a.split)), chunksize=4) if r]
        for t in rows[0]:
            x = np.sum([r[t] for r in rows], 0)
            print(f"| {name} | {t} | {len(rows)} | {x[0]} | " + " | ".join(f"{k} ({100 * k / x[0]:.2f}%)" for k in x[1:4]) + f" | {x[4]} |", flush=True)


if __name__ == "__main__":
    main()
