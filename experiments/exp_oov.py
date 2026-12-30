"""Out-of-vocabulary robustness: a fault whose footprint matches no locus.

    python experiments/run_eval.py --families pair_fault --per-family 200 --healthy 300 \
        --train-per-family 0 --seed-offset 30000000 --out results/oov/eval_records.jsonl
    python experiments/exp_oov.py --records results/oov/eval_records.jsonl

pair:A->B = calls from caller instance A to callee instance B fail (stale connection-pool
entry, per-peer TLS/mTLS misconfiguration, host-pair firewall rule, ...).  In the mesh this
is observationally identical to observer A *lying* about target B, so it doubles as the
Byzantine-slander experiment.  There is no right locus to name; what matters is

  detect      an alarm is raised
  convict_B   the target B is blamed (the harmful outcome when A is the broken/lying party:
              one observer's word convicts a server that every other observer sees healthy)
  bystander   an instance other than A and B is blamed
  honest      alarm raised and nothing outside {A, B} blamed (B allowed only together with A)
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT  # noqa: E402
from evaluate import UNEXPLAINED, flagged_at, load, operating_point, score, to_instances  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", default=os.path.join(ROOT, "results", "oov", "eval_records.jsonl"))
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "oov"))
    a = ap.parse_args()
    recs = load(a.records)
    cal = [r for r in recs if r["split"] == "cal"]
    test_f = [r for r in recs if r["split"] == "test" and r["family"] == "pair_fault"]
    names = [n for n in test_f[0]["outputs"] if not n.startswith("flockraw")]
    # Flock: no train split here; use the p_bad chosen on the main benchmark (0.1)
    names = [n for n in names if not n.startswith("flock_pb") or n == "flock_pb0.1"]
    ops = {n: operating_point(n, cal) for n in names}
    rows = {}
    for n in names:
        det = cb = by = hon = une = nam = 0
        for r in test_f:
            out = r["outputs"][n]
            F = flagged_at(out, ops[n])
            F.discard(UNEXPLAINED)
            alarm = score(r, n, ops[n])["alarm"]
            A, B = r["truth"][0][5:].split("->")
            FI = to_instances(n, out, F)
            det += alarm
            nam += bool(score(r, n, ops[n]).get("locus_exact", False))
            cb += B in FI and A not in FI
            by += bool(FI - {A, B})
            hon += alarm and not (FI - {A, B}) and not (B in FI and A not in FI)
            if n.startswith("rashomon"):
                une += (r["rashomon_unexplained"] if n == "rashomon" else
                        r.get("variant_unexplained", {}).get(n, 0)) > 0
        k = len(test_f)
        rows[n] = dict(detect=det / k, convict_target_only=cb / k, bystander=by / k, honest=hon / k, named=nam / k)
        if n.startswith("rashomon"):
            rows[n]["unexplained_reported"] = une / k
    order = sorted(rows, key=lambda n: -rows[n]["honest"])
    L = [f"# Out-of-vocabulary fault (pair:A->B), {len(test_f)} windows", "",
         "| detector | detect | blames target B alone | blames a bystander | honest (alarm, only A/B blamed, never B alone) "
         "| named exactly (pair:A->B) |",
         "|---|---|---|---|---|---|"]
    for n in order:
        r = rows[n]
        L.append(f"| {n} | {100 * r['detect']:.1f}% | {100 * r['convict_target_only']:.1f}% | "
                 f"{100 * r['bystander']:.1f}% | {100 * r['honest']:.1f}% | {100 * r['named']:.1f}% |")
    if "rashomon" in rows:
        L.append("")
        L.append(f"Rashomon reported an *unexplained* residual (detection without a vocabulary explanation) in "
                 f"{100 * rows['rashomon']['unexplained_reported']:.1f}% of windows.")
    ex = [(r["truth"][0], [(f["primary"], round(f["q"], 3), round(f["lr"], 1)) for f in r["rashomon_findings"]],
           r["rashomon_unexplained"]) for r in test_f[:15]]
    L += ["", "Examples (truth -> Rashomon findings, #unexplained groups):"] + [f"- {e[0]} -> {e[1]}, {e[2]}" for e in ex]
    os.makedirs(a.out, exist_ok=True)
    md = "\n".join(L)
    with open(os.path.join(a.out, "oov.md"), "w", encoding="utf-8") as fh:
        fh.write(md + "\n")
    with open(os.path.join(a.out, "oov.json"), "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1)
    print(md)


if __name__ == "__main__":
    main()
