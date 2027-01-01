"""What does the correction cost?  Time for one localizer and for `confirm` on its answer, on development fault windows.

    OMP_NUM_THREADS=1 python experiments/measured/timing.py
"""

import sys
import time
from itertools import islice
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments"), str(ROOT / "experiments/measured")]
from clustered import confirm, flock  # noqa: E402


def windows(name):
    """(design, views of the full correction) of fault windows."""
    if name == "outages":
        import outages as M
        for path, r in M.jobs("dev"):
            rec = M.I.load(Path(path), r)
            d, v = M.design(rec, 0, M.baselines(rec))
            yield d, list(v.values())
    elif name == "applications":
        import rca as M
        for f in M.files("dev")[::4]:
            d, v = M.case(f, "fault")
            yield d, list(v.values())
    elif name == "hardware":
        import flock_hw as M
        for kind in ("wred", "corruption"):
            for f in [f for f in M.files(ROOT / "data/revision/hw", kind, True) if "_0_0_" not in f.name][::6]:
                d, v = M.evidence(M.read(f, False)[1], 1e-4)
                yield d, [v["flow"], v["source"]]
    else:
        import cluster as M
        for r in M.jobs("dev"):
            if r["family"] != "healthy":
                yield r["d"], M.views(r["d"])["corrected"]


def main():
    print("| data | windows | trials | components | named | Flock, ms | correction, ms (median, largest) |\n|---|---|---|---|---|---|---|")
    for name in ("outages", "applications", "hardware", "cluster"):
        rows = []
        for d, v in islice(windows(name), 25):
            t0 = time.perf_counter()
            said = [x for f in flock(d, 0.1 if name != "hardware" else 0.003, 1e-4) for x in f]
            t1 = time.perf_counter()
            confirm(d, v, said)
            rows.append((d.n.sum(), len(d.loci), len(said), 1e3 * (t1 - t0), 1e3 * (time.perf_counter() - t1)))
        m, top = np.median(rows, 0), np.max(rows, 0)
        print(f"| {name} | {len(rows)} | {m[0]:.0f} | {m[1]:.0f} | {m[2]:.0f} | {m[3]:.1f} | {m[4]:.1f}, {top[4]:.1f} |", flush=True)


if __name__ == "__main__":
    main()
