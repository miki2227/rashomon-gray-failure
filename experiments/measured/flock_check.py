"""Does our version of Flock give the answers of the authors' code?  Same evidence, same parameters, all four data sets.

    python experiments/measured/flock_check.py --bridge data/revision/build/flock_bridge
"""

import argparse
import pickle
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments"), str(ROOT / "experiments/measured")]
from clustered import flock  # noqa: E402
from rashomon.evidence import Design  # noqa: E402

SETTINGS = [(0.1, 1e-3, -15.0), (0.3, 1e-3, -15.0), (0.1, 1e-2, -25.0), (0.03, 1e-3, -10.0)]


def original(bridge, d, settings=SETTINGS):
    """The authors' code on a design.  It has one good and one bad rate for all flows and up to ten components per path.
    It exponentiates each flow's log-likelihood, so a large group goes in as many small flows (the same likelihood)."""
    A, rows = d.A.tocsr(), []
    for g in range(len(d.n)):
        n, k = int(d.n[g]), int(d.k[g])
        m = max(-(-n // 200), -(-k // 20), 1)
        path = f"-1 -1 {A.indptr[g + 1] - A.indptr[g]} " + " ".join(map(str, A.indices[A.indptr[g]:A.indptr[g + 1]]))
        ks = [k // m + (i < k % m) for i in range(m)]
        rows += [f"{max(n // m + (i < n % m), ks[i])} {ks[i]} {path}" for i in range(m)]
    text = ["1", f"{len(d.loci)} {len(rows)} {len(settings)}"] + [" ".join(map(repr, s)) for s in settings]
    text += rows
    out = subprocess.run([str(bridge)], input="\n".join(text) + "\n", capture_output=True, text=True, check=True).stdout.split("\n")
    return [{d.loci[int(i)] for i in line.split()} for line in out[: len(settings)]]


def compare(job):
    bridge, d = job
    sig = {}
    for j, l in enumerate(d.loci):
        c = d.csc[:, j]
        sig[l] = c.indices.tobytes()  # components that no evidence separates count as one
    res = []
    for (pb, pg, prior), said in zip(SETTINGS, original(bridge, d)):
        same_rate = Design(d.A, d.n, d.k, np.full(len(d.n), -np.log1p(-pg)), d.loci, d.labels)
        rho = float(1 / (1 + np.exp(-prior)))
        ours = {sig[x] for f in flock(same_rate, pb, rho) for x in f}
        gain = d.k * np.log(pb / pg) + (d.n - d.k) * np.log((1 - pb) / (1 - pg))
        at = {l: j for j, l in enumerate(d.loci)}
        value = lambda H: prior * len(H) + (gain[np.asarray(d.csc[:, [at[x] for x in H]].sum(1)).ravel() > 0].sum() if H else 0.0)  # log posterior
        a, b = value({min(x for x in sig if sig[x] == c) for c in ours}), value(said)
        res.append("same" if ours == {sig[x] for x in said} else "equal" if abs(a - b) < 1e-6 * max(abs(a), 1) else "ours" if a > b else "theirs")
    return res


def designs(name):
    if name == "outages":
        import outages as M
        for r in M.I.incidents("dev")[0]:
            p = ROOT / "data/incidents"
            if (p / f"{r['id']}.json.gz").exists():
                rec = M.I.load(p, r)
                b = M.baselines(rec)
                yield from (M.design(rec, d, b)[0] for d in [0, *rec["control"], *rec["calibration"]])
    elif name == "applications":
        import rca
        for f in sorted((ROOT / "data/revision/rca_trials").glob("*_1.npz")):
            yield from (rca.case(f, w)[0] for w in ("healthy", "fault"))
    elif name == "hardware":
        import flock_hw as M
        for kind in M.SETS:
            yield from (M.evidence(M.read(f, kind == "flap")[1], 1e-4)[0] for f in M.files(ROOT / "data/revision/hw", kind, True)[::4])
    else:
        yield from (r["d"] for r in pickle.load(open(ROOT / "data/revision/cluster3.pkl", "rb"))[::4])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bridge", required=True), ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--sets", nargs="*", default=["outages", "applications", "hardware", "cluster"])
    a = ap.parse_args()
    for name in a.sets:
        with ProcessPoolExecutor(a.jobs) as pool:
            r = np.array(list(pool.map(compare, [(a.bridge, d) for d in designs(name) if len(d.n)])))
        print(f"{name:13s} {len(r)} windows, same answer per setting:", *(f"{x}/{len(r)}" for x in (r == "same").sum(0)),
              "| different answers with the higher posterior: ours", (r == "ours").sum(), "theirs", (r == "theirs").sum(), "equal", (r == "equal").sum(), flush=True)


if __name__ == "__main__":
    main()
