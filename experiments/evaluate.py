"""Post-process benchmark records into equal-false-alarm comparisons.

Operating points
  fixed   used as configured (production defaults / Rashomon at alpha=0.01, untuned)
  scores  threshold = 95th percentile of the per-window max score on the *cal* healthy split
  grid    most sensitive knob whose false-alarm rate on the *cal* healthy split is <= 5%
Flock's p_bad is chosen on the *train* fault split.  Everything is reported on *test*.

Metrics on fault windows
  detect        any alarm
  inst_exact    blamed instance set == ground-truth instance set (an operator acting on
                the output fixes exactly the right components); faults with no instance to
                act on (zlink/lb/ext) require an alarm that blames no instance
  locus_exact   (locus-level methods) flagged equivalence classes == truth classes
  inst_prec/rec instance-level precision / recall
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, TOPO, blame_instances  # noqa: E402

TARGET_FPR = 0.05


def load(path):
    recs = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if "error" not in r:
                recs.append(r)
    return recs


def flagged_at(out, op):
    kind, val = out["kind"], out["value"]
    if kind == "fixed":
        return set(val)
    if kind == "scores":
        return {e for e, s in val.items() if s > op}
    if kind == "grid":
        return set(val[op][1])
    raise ValueError(kind)


def operating_point(name, recs_cal):
    o0 = recs_cal[0]["outputs"][name]
    if o0["kind"] == "fixed":
        return None
    if o0["kind"] == "scores":
        mx = [max(r["outputs"][name]["value"].values(), default=0.0) for r in recs_cal]
        return float(np.quantile(mx, 1.0 - TARGET_FPR))
    n = len(o0["value"])
    best = 0
    for i in range(n):
        fpr = np.mean([score(r, name, i)["alarm"] for r in recs_cal])
        if fpr <= TARGET_FPR:
            best = i
    return best


def to_instances(name, out, flagged, rec=None):
    if out["level"] == "instance":
        return set(flagged)
    s = set()
    blame = rec.get("blame") if rec is not None else None  # real-testbed records carry their own map
    for l in flagged:
        s |= set(blame.get(l, ())) if blame is not None else blame_instances(TOPO, l)
    return s


def class_key(rec, name, l):
    vc = rec.get("variant_classes", {}).get(name)
    if vc is not None and l in vc:
        return vc[l]
    return rec["classes"].get(l, l)


UNEXPLAINED = "__unexplained__"


def score(rec, name, op):
    out = rec["outputs"][name]
    F = flagged_at(out, op)
    unexplained = UNEXPLAINED in F  # detection without localization (residual test)
    F.discard(UNEXPLAINED)
    alarm = bool(F) or unexplained or (name.startswith("rashomon") and (
        rec.get("rashomon_unexplained", 0) if name == "rashomon" else rec.get("variant_unexplained", {}).get(name, 0)) > 0)
    res = dict(alarm=alarm)
    if rec["family"] == "healthy":
        return res
    FI = to_instances(name, out, F, rec)
    TI = set(rec["truth_instances"])
    res["detect"] = alarm
    res["inst_exact"] = bool(alarm and FI == TI)
    res["inst_prec"] = len(FI & TI) / len(FI) if FI else np.nan
    res["inst_rec"] = len(FI & TI) / len(TI) if TI else np.nan
    if out["level"] == "locus":
        FC = {class_key(rec, name, l) for l in F}
        TC = {class_key(rec, name, l) for l in rec["truth"]}
        res["locus_exact"] = FC == TC
        res["locus_hit"] = bool(FC & TC)
        res["locus_prec"] = len(FC & TC) / len(FC) if FC else np.nan
        res["locus_rec"] = len(FC & TC) / len(TC)
    return res


def summarize(path, out_dir):
    recs = load(path)
    cal = [r for r in recs if r["split"] == "cal"]
    train = [r for r in recs if r["split"] == "train"]
    test_h = [r for r in recs if r["split"] == "test" and r["family"] == "healthy"]
    test_f = [r for r in recs if r["split"] == "test" and r["family"] != "healthy"]
    names = list(test_f[0]["outputs"].keys())
    ops = {n: operating_point(n, cal) for n in names}
    # Flock: choose p_bad on train (separately for each evidence scaling)
    flock_choice = {}
    for prefix, alias in (("flock_pb", "flock"), ("flockraw_pb", "flock_raw")):
        flocks = [n for n in names if n.startswith(prefix)]
        if not flocks:
            continue
        acc = {n: np.mean([score(r, n, ops[n]).get("locus_exact", 0) for r in train]) for n in flocks}
        best = max(acc, key=acc.get)
        for r in recs:
            r["outputs"][alias] = r["outputs"][best]
        ops[alias] = ops[best]
        names = [n for n in names if not n.startswith(prefix)] + [alias]
        flock_choice[alias] = (best, acc)
    table = {}
    per_family = defaultdict(dict)
    ident = {}
    for n in names:
        fpr = float(np.mean([score(r, n, ops[n])["alarm"] for r in test_h]))
        sc = [score(r, n, ops[n]) for r in test_f]
        row = dict(fpr=fpr)
        for key in ("detect", "inst_exact", "inst_prec", "inst_rec", "locus_exact", "locus_hit"):
            vals = [s[key] for s in sc if key in s and not (isinstance(s[key], float) and np.isnan(s[key]))]
            row[key] = float(np.mean(vals)) if vals else None
        table[n] = row
        fams = sorted({r["family"] for r in test_f})
        for fam in fams:
            ss = [score(r, n, ops[n]) for r in test_f if r["family"] == fam]
            per_family[fam][n] = dict(
                inst_exact=float(np.mean([s["inst_exact"] for s in ss])),
                detect=float(np.mean([s["detect"] for s in ss])),
                locus_exact=float(np.mean([s["locus_exact"] for s in ss])) if "locus_exact" in ss[0] else None,
            )
        idf = [r for r in test_f if r.get("identifiable") is True]
        nid = [r for r in test_f if r.get("identifiable") is False]
        ident[n] = dict(
            identifiable=float(np.mean([score(r, n, ops[n])["inst_exact"] for r in idf])) if idf else None,
            non_identifiable=float(np.mean([score(r, n, ops[n])["inst_exact"] for r in nid])) if nid else None,
            locus_identifiable=float(np.mean([score(r, n, ops[n]).get("locus_exact", np.nan) for r in idf])) if idf else None,
        )
    meta = dict(n_cal=len(cal), n_train=len(train), n_test_healthy=len(test_h), n_test_fault=len(test_f),
                n_identifiable=sum(r.get("identifiable") is True for r in test_f),
                n_non_identifiable=sum(r.get("identifiable") is False for r in test_f),
                flock_choice=flock_choice, operating_points={k: v for k, v in ops.items()},
                rashomon_time_ms=float(1000 * np.mean([r["timing"]["rashomon"] for r in test_f])),
                user_impact_mean=float(np.mean([r["user"]["slo_violation"] for r in test_f])),
                healthy_user_slo=float(np.mean([r["user"]["slo_violation"] for r in test_h])))
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(meta=meta, overall=table, per_family=per_family, identifiability=ident), fh, indent=1, default=str)
    return meta, table, per_family, ident


def fmt(x, pct=True):
    if x is None:
        return "–"
    return f"{100 * x:.1f}%" if pct else f"{x:.3f}"


ORDER = ["rashomon", "rashomon_cal", "rashomon_mh", "rashomon_hac", "rashomon_pairs", "rashomon_shared", "binomial_persist", "rashomon_two_tier", "rashomon_client", "rashomon_metrics", "rashomon_binomial",
         "rashomon_family_phi", "rashomon_global_dispersion",
         "rashomon_no_observer_loci", "rashomon_coarse_loci", "flock", "flock_raw", "deepview", "vote007",
         "panorama", "peer_outlier", "envoy_outlier", "server_metrics", "lb_health", "k8s_probe"]


def markdown(meta, table, per_family, ident):
    names = [n for n in ORDER if n in table] + [n for n in table if n not in ORDER]
    L = ["# Benchmark summary", "",
         f"Test: {meta['n_test_fault']} fault windows ({meta['n_identifiable']} identifiable, "
         f"{meta['n_non_identifiable']} provably non-identifiable), {meta['n_test_healthy']} healthy windows. "
         f"Baseline thresholds set on {meta['n_cal']} separate healthy windows (target false-alarm rate 5%).", "",
         "| detector | false-alarm rate | detection | exact (instances) | inst. precision | inst. recall | exact (loci) | exact on identifiable |",
         "|---|---|---|---|---|---|---|---|"]
    for n in names:
        r = table[n]
        L.append(f"| {n} | {fmt(r['fpr'])} | {fmt(r['detect'])} | {fmt(r['inst_exact'])} | {fmt(r['inst_prec'])} | "
                 f"{fmt(r['inst_rec'])} | {fmt(r['locus_exact'])} | {fmt(ident[n]['identifiable'])} |")
    L += ["", "## Exact instance-level localization by fault family", ""]
    show = [n for n in ["rashomon", "rashomon_cal", "flock", "deepview", "vote007", "panorama", "peer_outlier", "envoy_outlier",
                        "server_metrics", "k8s_probe"] if n in table]
    L.append("| family | " + " | ".join(show) + " |")
    L.append("|---|" + "---|" * len(show))
    for fam, row in sorted(per_family.items()):
        L.append(f"| {fam} | " + " | ".join(fmt(row[n]["inst_exact"]) for n in show) + " |")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", default=os.path.join(ROOT, "results", "eval_records.jsonl"))
    ap.add_argument("--out", default=os.path.join(ROOT, "results"))
    a = ap.parse_args()
    meta, table, per_family, ident = summarize(a.records, a.out)
    md = markdown(meta, table, per_family, ident)
    with open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write(md + "\n")
    print(md)
    print("\nmeta:", json.dumps({k: v for k, v in meta.items() if k != "operating_points"}, default=str))


if __name__ == "__main__":
    main()
