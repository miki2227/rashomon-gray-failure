"""Probe planning: which synthetic probes make the system diagnosable, and do they help?

Plans with the same budget B (each probe runs once per second, 30 trials per window):
  stat        plan_probes_stat: greedy minimisation of the ML error bound (Bhattacharyya)
  structural  plan_probes: greedy separating system (splits identical columns only)
  random      B probes drawn uniformly from the catalog
For each plan we report the analytic error bound and the simulated single-fault error of the
oracle MLE and of Rashomon on the probe-augmented evidence graph (same protocol as
exp_limits.py, lam = 1), and write the chosen probe lists for simulator runs:

    python experiments/exp_planning.py --budget 12 --out results/planning
    python experiments/run_eval.py --probes-file results/planning/plan_stat.json ...
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from multiprocessing import Pool

import numpy as np
import scipy.sparse as sp

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, TOPO  # noqa: E402
from exp_limits import base_design  # noqa: E402

from rashomon import Rashomon  # noqa: E402
from rashomon.evidence import Design  # noqa: E402
from rashomon.identify import error_bound, locus_logbc, plan_probes, plan_probes_stat  # noqa: E402
from rashomon.infer import structural_classes  # noqa: E402

N_PROBE = 30.0
BETA_PROBE = 1e-3


def augment(d: Design, probes, catalog):
    idx = {l: i for i, l in enumerate(d.loci)}
    rows, cols = [], []
    for r, p in enumerate(probes):
        for l in catalog[p]:
            if l in idx:
                rows.append(r)
                cols.append(idx[l])
    P = sp.csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(len(probes), len(d.loci)))
    return Design(A=sp.vstack([d.A, P]).tocsr(), n=np.concatenate([d.n, np.full(len(probes), N_PROBE)]),
                  k=np.concatenate([d.k, np.zeros(len(probes))]),
                  beta=np.concatenate([d.beta, np.full(len(probes), BETA_PROBE)]),
                  loci=d.loci, labels=list(d.labels) + [f"probe:{p}" for p in probes])


def trial(args):
    plan, q, seed, reps = args
    d = DESIGNS[plan]
    classes, R, _blind = structural_classes(d.csc)
    names = ["|".join(sorted(d.loci[j] for j in c)) for c in classes]
    R = sp.csc_matrix((R > 0).astype(float))
    rng = np.random.default_rng(seed)
    theta = -np.log1p(-q)
    p0 = -np.expm1(-d.beta)
    p1 = -np.expm1(-(d.beta + theta))
    l1 = np.log(p1) - np.log(p0)
    l0 = np.log1p(-p1) - np.log1p(-p0)
    Rt = R.T.tocsr()
    C = R.shape[1]
    # faults are placed uniformly over the *loci* of the base vocabulary that have evidence in
    # the base design, so every plan is scored on the same hypotheses
    out = dict(oracle=0, rashomon=0, miss=0)
    col_of = {}
    for ci, c in enumerate(classes):
        for j in c:
            col_of[int(j)] = ci
    for _ in range(reps):
        j = int(rng.choice(VISIBLE))
        c = col_of[j]
        p = np.where(R[:, c].toarray().ravel() > 0, p1, p0)
        k = rng.binomial(d.n.astype(np.int64), p).astype(float)
        ll = Rt @ (k * l1 + (d.n - k) * l0)
        out["oracle"] += int(np.argmax(ll) != c)
        diag = Rashomon(alpha=0.01).diagnose(Design(A=d.A, n=d.n, k=k, beta=d.beta, loci=d.loci, labels=d.labels))
        fl = {"|".join(sorted(f.loci)) for f in diag.findings}
        out["rashomon"] += int(fl != {names[c]})
        out["miss"] += int(not fl)
    return plan, q, out, reps


DESIGNS, VISIBLE = {}, None


def init(plans):
    global DESIGNS, VISIBLE
    d, _R, _names = base_design()
    cat = TOPO.probe_catalog()
    DESIGNS = {name: augment(d, pr, cat) for name, pr in plans.items()}
    VISIBLE = np.where(np.asarray((d.csc > 0).sum(0)).ravel() > 0)[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=12)
    ap.add_argument("--q-ref", type=float, default=0.03)
    ap.add_argument("--reps", type=int, default=400)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "planning"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    d, _R, _names = base_design()
    cat = TOPO.probe_catalog()
    t0 = time.time()
    stat, trace, u0 = plan_probes_stat(d, cat, budget=a.budget, q_ref=a.q_ref, n_per_probe=N_PROBE,
                                       beta_probe=BETA_PROBE)
    t_stat = time.time() - t0
    struct, remaining, still_blind = plan_probes(d, cat, budget=a.budget)
    rng = np.random.default_rng(0)
    rand = list(rng.choice(sorted(cat), size=a.budget, replace=False))
    plans = {"none": [], "stat": stat, "structural": struct, "random": rand}
    res = dict(budget=a.budget, q_ref=a.q_ref, catalog_size=len(cat), plan_seconds=t_stat,
               stat_trace=trace, bound_initial=u0, plans=plans, rows=[])
    for name, pr in plans.items():
        dd = augment(d, pr, cat)
        lb, lh = locus_logbc(dd, a.q_ref)
        vis = np.asarray((d.csc > 0).sum(0)).ravel() > 0
        u = np.minimum(1.0, np.exp(lb).sum(1) + np.exp(lh))
        res.setdefault("bound", {})[name] = dict(all_loci=error_bound(lb, lh), visible_loci=float(u[vis].mean()),
                                                 classes=len(structural_classes(dd.csc)[0]))
        with open(os.path.join(a.out, f"plan_{name}.json"), "w", encoding="utf-8") as fh:
            json.dump(pr, fh)
    qs = [0.01, 0.03, 0.1]
    jobs = [(p, q, 7919 * i + int(1e5 * q), 50) for p in plans for q in qs for i in range(a.reps // 50)]
    agg = {}
    with Pool(a.workers, initializer=init, initargs=(plans,)) as pool:
        for plan, q, out, reps in pool.imap_unordered(trial, jobs):
            g = agg.setdefault((plan, q), dict(oracle=0, rashomon=0, miss=0, n=0))
            for k, v in out.items():
                g[k] += v
            g["n"] += reps
    print(f"catalog {len(cat)} probes; stat plan computed in {t_stat:.1f}s; bound trace {np.round(trace, 3)}")
    for name in plans:
        b = res["bound"][name]
        line = [f"{name:<10} probes={len(plans[name]):<3} classes={b['classes']:<4} bound(visible)={b['visible_loci']:.3f}"]
        for q in qs:
            g = agg[(name, q)]
            row = dict(plan=name, q=q, oracle=g["oracle"] / g["n"], rashomon=g["rashomon"] / g["n"],
                       rashomon_miss=g["miss"] / g["n"], reps=g["n"], **b)
            res["rows"].append(row)
            line.append(f"q={q}: oracle {row['oracle']:.3f} rashomon {row['rashomon']:.3f}")
        print("  ".join(line))
    print("stat plan:", stat)
    print("structural plan:", struct)
    with open(os.path.join(a.out, "planning.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)


if __name__ == "__main__":
    main()
