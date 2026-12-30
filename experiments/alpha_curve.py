"""Operating characteristic of Rashomon over the per-window level alpha (no retuning, no fault data).

Uses the `rashomon_cal` grid stored in every record (findings + residual test at each alpha).
Reports, per alpha: false-alarm rate on ALL healthy windows (cal + test), detection and exact
localization on test fault windows, and the implied false alarms per day for a detector that
evaluates one non-overlapping 30 s window at a time (2880 windows/day).

    python experiments/alpha_curve.py --records results/confirm/eval_records.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ALPHA_GRID, ROOT  # noqa: E402
from evaluate import load, score  # noqa: E402


def wilson_upper(k, n, z=1.96):
    if n == 0:
        return float("nan")
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c + r) / d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", default=os.path.join(ROOT, "results", "confirm", "eval_records.jsonl"))
    ap.add_argument("--out", default="")
    ap.add_argument("--window", type=float, default=30.0)
    a = ap.parse_args()
    recs = load(a.records)
    H = [r for r in recs if r["family"] == "healthy"]
    F = [r for r in recs if r["split"] == "test" and r["family"] != "healthy"]
    per_day = 86400.0 / a.window
    rows = []
    for i, al in enumerate(ALPHA_GRID):
        fa = sum(score(r, "rashomon_cal", i)["alarm"] for r in H)
        sc = [score(r, "rashomon_cal", i) for r in F]

        def mean(key):
            return float(np.mean([s.get(key, 0) for s in sc])) if sc else float("nan")

        rows.append(dict(alpha=al, fpr=fa / len(H), fpr_upper95=wilson_upper(fa, len(H)), n_healthy=len(H),
                         false_alarms=fa, false_alarms_per_day=fa / len(H) * per_day,
                         detect=mean("detect"), inst_exact=mean("inst_exact"), locus_exact=mean("locus_exact")))
    L = [f"# Operating characteristic over alpha ({len(H)} healthy, {len(F)} fault windows; "
         f"{a.window:.0f} s windows)", "",
         "| alpha / window | false alarms | false-alarm rate (95% upper) | false alarms per day | detection | exact (instances) | exact (loci) |",
         "|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['alpha']:g} | {r['false_alarms']} | {100 * r['fpr']:.3f}% ({100 * r['fpr_upper95']:.3f}%) | "
                 f"{r['false_alarms_per_day']:.1f} | {100 * r['detect']:.1f}% | {100 * r['inst_exact']:.1f}% | "
                 f"{100 * r['locus_exact']:.1f}% |")
    md = "\n".join(L)
    out = a.out or os.path.dirname(a.records)
    with open(os.path.join(out, "alpha_curve.md"), "w", encoding="utf-8") as fh:
        fh.write(md + "\n")
    with open(os.path.join(out, "alpha_curve.json"), "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1)
    print(md)


if __name__ == "__main__":
    main()
