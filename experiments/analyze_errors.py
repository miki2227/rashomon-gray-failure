"""Error analysis of the main detector on benchmark records.

  python experiments/analyze_errors.py [--records results/eval_records.jsonl] [--name rashomon]

Prints (1) every healthy-window false alarm with its findings, (2) a taxonomy of
locus-inexact fault windows: missed fault, spurious extra class, wrong class on
the right instance, wrong instance.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, TOPO, blame_instances  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", default=os.path.join(ROOT, "results", "eval_records.jsonl"))
    ap.add_argument("--split", default="test")
    a = ap.parse_args()
    recs = [json.loads(l) for l in open(a.records, encoding="utf-8")]
    recs = [r for r in recs if "error" not in r and r["split"] == a.split]
    H = [r for r in recs if r["family"] == "healthy"]
    F = [r for r in recs if r["family"] != "healthy"]
    print(f"== healthy false alarms ({len(H)} windows)")
    kinds = Counter()
    for r in H:
        fs, un = r["rashomon_findings"], r["rashomon_unexplained"]
        if fs or un:
            kinds["finding" if fs else "unexplained-only"] += 1
            print("  ", [(f["primary"], round(f["q"], 3), round(f["lr"], 1), round(f.get("phi", 1), 2)) for f in fs],
                  f"unexplained={un}")
    print("  ", dict(kinds))
    print(f"\n== locus-inexact fault windows ({len(F)} windows)")
    tax = Counter()
    spur_q, spur_lr, spur_phi = [], [], []
    examples = {}
    for r in F:
        cls = r["classes"]
        TC = {cls.get(l, l) for l in r["truth"]}
        fs = r["rashomon_findings"]
        FC = {cls.get(f["primary"], f["primary"]) for f in fs}
        if FC == TC:
            continue
        TI = set(r["truth_instances"])
        missing, extra = TC - FC, FC - TC
        cats = []
        for c in missing:
            # did we flag something on the same instance(s) instead?
            locs = c.split("|")
            ti = set().union(*[blame_instances(TOPO, l) for l in locs])
            sub = [e for e in extra if ti and set().union(*[blame_instances(TOPO, l) for l in e.split("|")]) == ti]
            cats.append("wrong-class-same-instance" if sub else "missed")
        for e in extra:
            f = next(f for f in fs if cls.get(f["primary"], f["primary"]) == e)
            ei = blame_instances(TOPO, f["primary"])
            same_inst = any(ei == set().union(*[blame_instances(TOPO, l) for l in c.split("|")]) for c in missing)
            if not same_inst:
                cats.append("spurious-extra" + ("(same-inst-as-truth)" if ei and ei <= TI else ""))
                spur_q.append(f["q"])
                spur_lr.append(f["lr"])
                spur_phi.append(f.get("phi", 1.0))
        for c in set(cats):
            tax[c] += 1
            examples.setdefault(c, []).append(
                (r["family"], r["truth_detail"], [(f["primary"], round(f["q"], 3), round(f["lr"], 1),
                                                   round(f.get("phi", 1), 2)) for f in fs]))
    print("  taxonomy (windows can have several):", dict(tax))
    if spur_q:
        print("  spurious extra findings:", len(spur_q), "q quantiles", np.round(np.quantile(spur_q, [.1, .5, .9]), 3),
              "LR", np.round(np.quantile(spur_lr, [.1, .5, .9]), 1), "phi", np.round(np.quantile(spur_phi, [.1, .5, .9]), 2))
    for c, ex in examples.items():
        print(f"\n  -- {c}: {len(ex)}")
        for e in ex[:12]:
            print("    ", e[0], [(t[0], t[1], round(t[2], 3), t[3]) for t in e[1]], "->", e[2])
    fam = Counter(r["family"] for r in F if {r["classes"].get(f["primary"], f["primary"]) for f in r["rashomon_findings"]}
                  != {r["classes"].get(l, l) for l in r["truth"]})
    print("\n  inexact by family:", dict(fam.most_common()))


if __name__ == "__main__":
    main()
