"""Fundamental limits on the real evidence graph: how much traffic does localization need?

For the mesh evidence graph of the benchmark topology (structural classes merged) and a
single fault of intensity q placed uniformly at random on one of the C classes, we compare

  fano      information-theoretic LOWER bound on the error of ANY localizer
            P_e >= 1 - (I + log 2) / log C,  I <= (1/C^2) sum_{f,f'} KL(P_f || P_f')
  union     UPPER bound on the error of the oracle maximum-likelihood localizer
            P_e <= (1/C) sum_f sum_{f' != f} BC(P_f, P_f')   (Bhattacharyya coefficient)
  oracle    simulated error of the MLE that knows q (choose the class maximising likelihood)
  rashomon  simulated error of Rashomon (q unknown, alpha = 0.01, may also abstain = miss)

as a function of a traffic multiplier lam (lam = 1 is 200 req/s for 30 s).  All quantities
are computed exactly from the design matrix A, the per-group trial counts n and baselines beta.
The KL / BC sums over all C^2 pairs are evaluated in closed form with sparse products:
  KL(f||f') = a.A_f - (A_f*A_f').a + b.A_f' - (A_f*A_f').b,   a_g = n_g KL(p1g||p0g), b_g = n_g KL(p0g||p1g)
  log BC(f,f') = c.A_f + c.A_f' - 2 (A_f*A_f').c,               c_g = n_g log(sqrt(p1 p0) + sqrt((1-p1)(1-p0)))

    python experiments/exp_limits.py --out results/limits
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

from rashomon import Rashomon  # noqa: E402
from rashomon.evidence import Design  # noqa: E402
from rashomon.infer import structural_classes  # noqa: E402
from rashomon.sim.scenario import build  # noqa: E402


def kl_bern(p, q):
    p = np.clip(p, 1e-15, 1 - 1e-15)
    q = np.clip(q, 1e-15, 1 - 1e-15)
    return p * np.log(p / q) + (1 - p) * np.log((1 - p) / (1 - q))


def base_design(seed=4242):
    sc = build(seed=seed, faults=[], topo=TOPO)
    d = sc.raw_design("mesh")
    classes, R, blind = structural_classes(d.csc)
    R = sp.csc_matrix((R > 0).astype(float))  # mesh covers are 0/1
    names = ["|".join(sorted(d.loci[j] for j in c)) for c in classes]
    return d, R, names


def bounds(R, n, beta, theta):
    p0 = -np.expm1(-beta)
    p1 = -np.expm1(-(beta + theta))
    a = n * kl_bern(p1, p0)
    b = n * kl_bern(p0, p1)
    c = n * np.log(np.sqrt(p1 * p0) + np.sqrt((1 - p1) * (1 - p0)))
    Rt = R.T.tocsr()
    Aa, Ab, Ac = Rt @ a, Rt @ b, Rt @ c
    Ma = (Rt @ sp.diags(a) @ R).toarray()
    Mb = (Rt @ sp.diags(b) @ R).toarray()
    Mc = (Rt @ sp.diags(c) @ R).toarray()
    KL = Aa[:, None] - Ma + Ab[None, :] - Mb
    logBC = Ac[:, None] + Ac[None, :] - 2 * Mc
    C = R.shape[1]
    np.fill_diagonal(KL, 0.0)
    I_ub = KL.sum() / C ** 2
    fano = max(0.0, 1.0 - (I_ub + np.log(2)) / np.log(C))
    BC = np.exp(np.minimum(logBC, 0.0))
    np.fill_diagonal(BC, 0.0)
    # upper bound on the oracle MLE: each conditional error <= min(1, sum of pairwise BC)
    union = float(np.minimum(1.0, BC.sum(1)).mean())
    # lower bound for ANY localizer: for disjoint pairs M, P_e >= (1/C) sum_M (1 - TV), TV <= sqrt(1 - BC^2)
    iu = np.triu_indices(C, 1)
    order = np.argsort(-BC[iu])
    used = np.zeros(C, bool)
    lb = 0.0
    for t in order:
        i, j = iu[0][t], iu[1][t]
        if used[i] or used[j]:
            continue
        b = BC[i, j]
        if b <= 1e-12:
            break
        used[i] = used[j] = True
        lb += 1.0 - np.sqrt(max(0.0, 1.0 - b * b))
    pair_lb = lb / C
    return max(fano, pair_lb), union, I_ub, KL, BC, fano, pair_lb


def trial(args):
    lam, q, seed, reps = args
    d, R, names = BASE
    rng = np.random.default_rng(seed)
    n = np.maximum(np.round(d.n * lam), 0)
    beta = d.beta
    theta = -np.log1p(-q)
    C = R.shape[1]
    p0 = -np.expm1(-beta)
    p1 = -np.expm1(-(beta + theta))
    l1 = np.log(p1) - np.log(p0)
    l0 = np.log1p(-p1) - np.log1p(-p0)
    Rt = R.T.tocsr()
    res = dict(oracle=0, rashomon=0, rashomon_miss=0, rashomon_wrong=0)
    for _ in range(reps):
        c = int(rng.integers(C))
        p = np.where(R[:, c].toarray().ravel() > 0, p1, p0)
        k = rng.binomial(n.astype(np.int64), p).astype(float)
        # oracle MLE over the C classes (known q)
        ll = Rt @ (k * l1 + (n - k) * l0)
        res["oracle"] += int(np.argmax(ll) != c)
        # Rashomon on the same counts (unknown q, false-alarm control)
        # keep zero-traffic groups so the class structure is the same one the bounds use
        dsg = Design(A=d.A, n=n, k=k, beta=beta, loci=d.loci, labels=d.labels)
        diag = Rashomon(alpha=0.01).diagnose(dsg)
        fl = {"|".join(sorted(f.loci)) for f in diag.findings}
        ok = fl == {names[c]}
        res["rashomon"] += int(not ok)
        res["rashomon_miss"] += int(not fl)
        res["rashomon_wrong"] += int(bool(fl) and not ok)
    return lam, q, res, reps


BASE = None


def init():
    global BASE
    BASE = base_design()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "limits"))
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--reps", type=int, default=400)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    init()
    d, R, names = BASE
    lams = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0]
    qs = [0.01, 0.03, 0.1]
    out = dict(C=R.shape[1], G=R.shape[0], total_tests=float(d.n.sum()), rows=[])
    t0 = time.time()
    bnd = {}
    for q in qs:
        for lam in lams:
            lower, union, I, _KL, BC, fano, pair_lb = bounds(R, np.round(d.n * lam), d.beta, -np.log1p(-q))
            bnd[(lam, q)] = (lower, union, I, fano, pair_lb)
            if lam == 1.0:
                iu = np.triu_indices(BC.shape[0], 1)
                top = np.argsort(-BC[iu])[:12]
                out.setdefault("confusable", {})[str(q)] = [
                    (names[iu[0][t]], names[iu[1][t]], float(BC[iu][t])) for t in top]
                out.setdefault("n_confusable_pairs", {})[str(q)] = int((BC[iu] > 0.5).sum())
    chunk = 50
    jobs = [(lam, q, 1000 * i + int(1e4 * lam) + int(1e6 * q), chunk) for q in qs for lam in lams
            for i in range(a.reps // chunk)]
    agg = {}
    with Pool(a.workers, initializer=init) as pool:
        for lam, q, res, reps in pool.imap_unordered(trial, jobs):
            g = agg.setdefault((lam, q), dict(oracle=0, rashomon=0, rashomon_miss=0, rashomon_wrong=0, n=0))
            for kk, v in res.items():
                g[kk] += v
            g["n"] += reps
    for (lam, q), g in sorted(agg.items(), key=lambda t: (t[0][1], t[0][0])):
        lower, union, I, fano, pair_lb = bnd[(lam, q)]
        row = dict(lam=lam, q=q, lower=lower, fano_lower=fano, pair_lower=pair_lb, union_upper=union,
                   mutual_info_ub=I,
                   oracle=g["oracle"] / g["n"], rashomon=g["rashomon"] / g["n"],
                   rashomon_miss=g["rashomon_miss"] / g["n"], rashomon_wrong=g["rashomon_wrong"] / g["n"], reps=g["n"])
        out["rows"].append(row)
        print(f"q={q:<5} lam={lam:<5} lower>={lower:.3f} (fano {fano:.3f}, pairs {pair_lb:.3f})  "
              f"oracle={row['oracle']:.3f}  upper<={union:.3f}  "
              f"rashomon={row['rashomon']:.3f} (miss {row['rashomon_miss']:.3f}, wrong {row['rashomon_wrong']:.3f})",
              flush=True)
    out["seconds"] = time.time() - t0
    with open(os.path.join(a.out, "limits.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    print(f"C={out['C']} classes, G={out['G']} groups; {out['seconds']:.0f}s")
    for q, pairs in out.get("confusable", {}).items():
        print(f"most confusable class pairs at lam=1, q={q} ({out['n_confusable_pairs'][q]} pairs with BC > 0.5):")
        for x, y, b in pairs[:8]:
            print(f"   BC={b:.3f}  {x}  <->  {y}")


if __name__ == "__main__":
    main()
