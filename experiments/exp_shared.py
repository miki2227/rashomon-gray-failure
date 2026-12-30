"""Shared-resource consolidation: does it name the shared fault, and does it ever merge independent ones?

    python experiments/run_eval.py --families host_het,same_host_2,host_contention,nic_loss,multi_2 \
        --per-family 150 --healthy 200 --train-per-family 0 --seed-offset 60000000 --out results/shared/eval_records.jsonl
    python experiments/exp_shared.py --records results/shared/eval_records.jsonl

A merge is *wrong* when the shared locus it reports is not (equivalent to) a locus of an injected fault.
`same_host_2` (two independent instance faults on one host) is the control built to provoke wrong merges.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT  # noqa: E402
from evaluate import load, score  # noqa: E402


def wilson_hi(k, n, z=1.96):
    if n == 0:
        return float("nan")
    p = k / n
    return (p + z * z / (2 * n) + z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5) / (1 + z * z / n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", default=os.path.join(ROOT, "results", "shared", "eval_records.jsonl"))
    a = ap.parse_args()
    st = defaultdict(lambda: defaultdict(int))
    ex = []
    for r in load(a.records):
        if r["split"] == "train" or "outputs" not in r:
            continue
        s = st[r["family"]]
        s["n"] += 1
        for n in ("rashomon", "rashomon_shared"):
            s[n + "_alarm"] += bool(r["outputs"][n]["value"])
            if r["truth"]:
                s[n + "_locus"] += bool(score(r, n, None).get("locus_exact"))
        cls = r["classes"]
        truth = {cls.get(l, l) for l in r["truth"]}
        merges = r.get("shared_merges", [])
        wrong = [m for m in merges if cls.get(m["locus"], m["locus"]) not in truth]
        s["merged"] += bool(merges)
        s["wrong"] += bool(wrong)
        # a wrong merge should at least name the true independent faults as its equally good second reading
        s["wrong_flagged"] += bool(wrong) and all(m.get("split") for m in wrong)
        s["wrong_true_split"] += bool(wrong) and all(
            {cls.get(l, l) for l in m.get("split") or ()} >= truth for m in wrong)
        if wrong:
            ex.append(dict(id=r["id"], family=r["family"], truth=r["truth"], merges=wrong))
    L = ["# Shared-resource consolidation", "",
         "| family | windows | exact locus, before | exact locus, after | windows with a merge "
         "| wrong merges (95% upper bound) | of these, reported as ambiguous | of these, true faults listed as the other reading |",
         "|---|---|---|---|---|---|---|---|"]
    out = {}
    for f in sorted(st, key=lambda f: (f == "healthy", f)):
        s = st[f]
        n = s["n"]
        pc = lambda k: f"{100 * s[k] / n:.1f}%"  # noqa: E731
        b, c = ("–", "–") if f == "healthy" else (pc("rashomon_locus"), pc("rashomon_shared_locus"))
        L.append(f"| {f} | {n} | {b} | {c} | {pc('merged')} | {s['wrong']} ({100 * wilson_hi(s['wrong'], n):.1f}%) "
                 f"| {s['wrong_flagged']} | {s['wrong_true_split']} |")
        out[f] = dict(s)
    d = os.path.dirname(a.records)
    open(os.path.join(d, "shared.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    json.dump(dict(families=out, wrong_merges=ex), open(os.path.join(d, "shared.json"), "w"), indent=1)
    print("\n".join(L))
    for e in ex[:12]:
        print(e)


if __name__ == "__main__":
    main()
