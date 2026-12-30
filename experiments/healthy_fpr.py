"""False alarms on a long healthy-only run (e.g. one simulated week of 30 s windows).

Baseline thresholds are set on the `cal` half exactly as in evaluate.py; every detector's
false alarms are then counted on the `test` half.  Rashomon has no threshold (fixed alpha).

    python experiments/healthy_fpr.py --records results/healthy_week/eval_records.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alpha_curve import wilson_upper  # noqa: E402
from evaluate import load, operating_point, score  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--window", type=float, default=30.0)
    a = ap.parse_args()
    recs = load(a.records)
    cal = [r for r in recs if r["split"] == "cal"]
    test = [r for r in recs if r["split"] == "test"]
    names = [n for n in test[0]["outputs"]]
    per_day = 86400.0 / a.window
    rows = {}
    for n in names:
        op = operating_point(n, cal)
        fa = sum(score(r, n, op)["alarm"] for r in test)
        rows[n] = dict(false_alarms=fa, windows=len(test), fpr=fa / len(test),
                       fpr_upper95=wilson_upper(fa, len(test)), per_day=fa / len(test) * per_day)
    L = [f"# Healthy-only run: {len(test)} test windows ({len(test) * a.window / 86400:.1f} days of "
         f"{a.window:.0f} s windows), thresholds of tuned baselines set on {len(cal)} other windows", "",
         "| detector | false alarms | rate (95% upper) | per day |", "|---|---|---|---|"]
    for n in sorted(rows, key=lambda n: rows[n]["fpr"]):
        r = rows[n]
        L.append(f"| {n} | {r['false_alarms']} | {100 * r['fpr']:.3f}% ({100 * r['fpr_upper95']:.3f}%) | "
                 f"{r['per_day']:.1f} |")
    md = "\n".join(L)
    out = os.path.dirname(a.records)
    with open(os.path.join(out, "healthy_fpr.md"), "w", encoding="utf-8") as fh:
        fh.write(md + "\n")
    with open(os.path.join(out, "healthy_fpr.json"), "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1)
    print(md)


if __name__ == "__main__":
    main()
