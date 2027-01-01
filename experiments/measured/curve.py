"""Is the correction better than a stricter localizer?  Exact answers against names in healthy windows, for Flock alone
with an ever smaller prior, and for Flock at one fixed prior with the correction at different levels.

    python experiments/measured/curve.py --split dev --out data/revision/curve_dev.pkl --sets applications
"""

import argparse
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments"), str(ROOT / "experiments/measured"), str(ROOT / "testbed")]
from clustered import confirm, flock  # noqa: E402

RHO = tuple(10.0 ** -e for e in (2, 4, 6, 9, 12, 16, 20, 30, 45, 70, 100, 150, 200, 300))
P_BAD = (0.03, 0.1, 0.3)
ALPHA = (0.3, 0.1, 0.03, 0.01, 1e-3, 1e-4, 1e-6)
FIXED = 1e-4  # Flock's prior under the correction


def flat(said):
    return sorted({x for f in said for x in f})


def systems(d, views):
    """(kind, p_bad, setting) -> named sets."""
    out = {}
    for p in P_BAD:
        for r in RHO:
            out["alone", p, r] = flock(d, p, r)
        for a in ALPHA:
            out["corrected", p, a] = confirm(d, views, flat(out["alone", p, FIXED]), alpha=a)
    return out


def outage(job):
    import outages as M

    path, r = job
    rec = M.I.load(Path(path), r)
    base, out = M.baselines(rec), []
    home = {f"AS{a}": f"CC{c}" for c, a in rec["panel"].values()}
    seen = M.I.visibility(rec, r, M.I.baselines(rec)[0])["visible"]
    for day in [0, *rec["control"], *rec["calibration"]]:
        if (day == 0 and not seen) or (day and r["id"].startswith("ua-")):
            continue
        d, v = M.design(rec, day, M.baselines(rec, day) if day in rec["calibration"] else base)
        res = {m: M.I.verdict([set(f) for f in x], home) for m, x in systems(d, list(v.values())).items()}
        out.append((day == 0, {m: (bool(M.I.judge(x, r["truth"])[1]), len(x)) for m, x in res.items()}))
    return out


def application(path):
    import rca as M

    truth, out = path.stem.split("_")[1], []
    for w in ("healthy", "fault"):
        d, v = M.case(path, w)
        res = {m: M.attribute(x, M.touches, d.loci) for m, x in systems(d, list(v.values())).items()}
        out.append((w == "fault", {m: (x == [truth], len(x)) for m, x in res.items()}))
    return out


def window(r):
    import cluster as M

    d, V = r["d"], M.views(r["d"])["corrected"]
    out = {}
    for m, said in systems(d, V).items():
        dg = M.as_diagnosis(d, V if m[0] == "corrected" else [], flat(said))
        out[m] = flat(f.loci for f in M.consolidate(M.direct_evidence(dg, d, 0.01), d, r["shared"], alpha=0.01, reach=r["reach"]).findings)
    r["outputs"] = {k: dict(kind="fixed", level="locus", value=x) for k, x in out.items()}
    ok = {k: bool(out[k]) and bool(M.score({**r, "variant_unexplained": {}}, k, None).get("inst_exact", False)) for k in out}
    return [(r["family"] != "healthy", {k: (ok[k], len(out[k])) for k in out})]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=("dev", "test"), required=True), ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--sets", nargs="+", default=["outages", "applications", "cluster"]), ap.add_argument("--jobs", type=int, default=5)
    a = ap.parse_args()
    import cluster
    import outages
    import rca

    res = {}
    with ProcessPoolExecutor(a.jobs) as pool:
        for name, todo, f in (("outages", outages.jobs, outage), ("applications", rca.jobs, application), ("cluster", cluster.jobs, window)):
            if name in a.sets:
                res[name] = rows = [r for x in pool.map(f, todo(a.split)) for r in x]
                F, H = [r for q, r in rows if q], [r for q, r in rows if not q]
                print(f"## {name}: {len(F)} faults, {len(H)} healthy windows; exact, healthy windows with a name")
                for m in F[0]:
                    print(*m, sum(r.get(m, (0, 0))[0] for r in F), sum(r.get(m, (0, 0))[1] > 0 for r in H), flush=True)
    pickle.dump(res, open(a.out, "wb"))


if __name__ == "__main__":
    main()
