"""Real-cluster report: overall table, measurable faults only, per family, paired comparison with Flock.

    python testbed/report.py --records results/real/eval_records.jsonl

A fault *had an effect* when the calls that could have met it failed more often than at baseline, by a plain
one-sided test at the true locus (alpha = 0.01, independent trials, no burst correction; `truth_z` in
testbed/analyze.py).  The label does not depend on what any detector reported.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict

import numpy as np
from scipy import stats

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
from evaluate import load, operating_point, score  # noqa: E402

NAMES = [("rashomon_shared", "**Rashomon** (pair loci + consolidation)"), ("rashomon", "Rashomon without consolidation"),
         ("rashomon_nopairs", "Rashomon without pair loci or consolidation"), ("flock", "Flock (same evidence graph)"),
         ("deepview", "Deepview (same evidence graph)"), ("vote007", "007 voting (same evidence graph)"),
         ("peer_outlier", "Peer outlier detection"), ("server_metrics", "Server-side metrics"),
         ("panorama", "Panorama-style voting"), ("k8s_probe", "Kubernetes probes and restarts"),
         ("envoy_outlier", "Envoy outlier detection")]


def wilson(k, n, z=1.96):
    if not n:
        return float("nan"), float("nan")
    p, d = k / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return max(0.0, (c - h) / d), min(1.0, (c + h) / d)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", default=os.path.join(ROOT, "results", "real", "eval_records.jsonl"))
    a = ap.parse_args()
    R = load(a.records)
    cal, tr = [r for r in R if r["split"] == "cal"], [r for r in R if r["split"] == "train"]
    H = [r for r in R if r["split"] == "test" and r["family"] == "healthy"]
    F = [r for r in R if r["split"] == "test" and r["family"] != "healthy"]
    fl = [n for n in F[0]["outputs"] if n.startswith("flock_pb")]
    ops = {n: operating_point(n, cal) for n in F[0]["outputs"]}
    best = max(fl, key=lambda n: np.mean([score(r, n, ops[n]).get("locus_exact", 0) for r in tr]))
    for r in R:
        r["outputs"]["flock"] = r["outputs"][best]
    ops["flock"] = ops[best]
    names = [(n, t) for n, t in NAMES if n in F[0]["outputs"]]
    meas = [r for r in F if min(r["truth_z"].values()) > 2.33]
    ex = {n: {r["id"]: bool(score(r, n, ops[n])["inst_exact"]) for r in F} for n, _ in names}
    L = [f"# Real cluster: {len(F)} fault windows ({len(meas)} that had any effect), {len(H)} healthy windows", "",
         "| detector | false alarms | detected | exact pods | exact pods, faults with an effect | exact fault |",
         "|---|---|---|---|---|---|"]
    out = dict(n_fault=len(F), n_measurable=len(meas), n_healthy=len(H), detectors={})
    for n, t in names:
        fa = sum(score(r, n, ops[n])["alarm"] for r in H)
        det = sum(score(r, n, ops[n])["alarm"] for r in F)
        lo = [score(r, n, ops[n]).get("locus_exact") for r in F]
        e, em = sum(ex[n].values()), sum(ex[n][r["id"]] for r in meas)
        ci = wilson(e, len(F))
        locus = "–" if lo[0] is None else f"{100 * sum(lo) / len(F):.1f}%"
        L.append(f"| {t} | {fa} of {len(H)} | {100 * det / len(F):.1f}% | {100 * e / len(F):.1f}% "
                 f"({100 * ci[0]:.0f}–{100 * ci[1]:.0f}) | {100 * em / len(meas):.1f}% | {locus} |")
        out["detectors"][n] = dict(false_alarms=fa, detected=det, exact=e, exact_measurable=em,
                                   exact_locus=None if lo[0] is None else int(sum(lo)))
    b = sum(ex["rashomon_shared"][r["id"]] and not ex["flock"][r["id"]] for r in F)
    c = sum(ex["flock"][r["id"]] and not ex["rashomon_shared"][r["id"]] for r in F)
    p = stats.binomtest(b, b + c, 0.5).pvalue if b + c else 1.0
    L += ["", f"Paired against Flock (exact pods): Rashomon alone right in {b} windows, Flock alone in {c}; "
              f"exact McNemar p = {p:.3g}.", "",
          "| fault | windows | had an effect | Rashomon | Flock | peer outlier | server metrics | k8s probes |",
          "|---|---|---|---|---|---|---|---|"]
    out["mcnemar"] = dict(rashomon_only=b, flock_only=c, p=p)
    by = defaultdict(list)
    for r in F:
        by[r["family"]].append(r)
    for f, rs in sorted(by.items()):
        k = lambda n: sum(ex[n][r["id"]] for r in rs)  # noqa: E731
        L.append(f"| {f} | {len(rs)} | {sum(r in meas for r in rs)} | {k('rashomon_shared')} | {k('flock')} | "
                 f"{k('peer_outlier')} | {k('server_metrics')} | {k('k8s_probe')} |")
    d = os.path.dirname(a.records)
    open(os.path.join(d, "report.md"), "w", encoding="utf-8", newline="\n").write("\n".join(L) + "\n")
    json.dump(out, open(os.path.join(d, "report.json"), "w"), indent=1)
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
