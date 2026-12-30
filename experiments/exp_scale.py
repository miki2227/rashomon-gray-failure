"""Scalability: diagnosis time and accuracy on large synthetic mesh-like evidence graphs.

m loci in 4 tiers (instances' server loci, client loci, hosts, network elements); each of
G = 5m groups is one caller->callee path covering one locus per tier plus a shared
network element; n ~ Poisson(200) trials per window split over 30 one-second bins;
k in {1, 2, 3} faults with q = 0.05 on random loci.  Reports wall time of Rashomon
(window tier) and exact-recovery rate.

    python experiments/exp_scale.py --out results/scale
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np
import scipy.sparse as sp

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT  # noqa: E402

from rashomon import Rashomon  # noqa: E402
from rashomon.evidence import Design  # noqa: E402


def make(m, rng, k_faults, q=0.05, T=30, beta=1e-3):
    tiers = np.array_split(np.arange(m), 4)
    G = 5 * m
    cols = np.stack([rng.choice(t, G) for t in tiers], 1)  # one locus per tier
    rows = np.repeat(np.arange(G), 4)
    A = sp.csr_matrix((np.ones(4 * G), (rows, cols.ravel())), shape=(G, m))
    A.data[:] = 1.0
    n = rng.poisson(200, G).astype(float)
    truth = rng.choice(m, k_faults, replace=False)
    theta = np.zeros(m)
    theta[truth] = -np.log1p(-q)
    s = beta + A @ theta
    p = -np.expm1(-s)
    nb = np.stack([rng.poisson(n / T) for _ in range(T)], 1).astype(float)
    kb = rng.binomial(nb.astype(np.int64), p[:, None]).astype(float)
    d = Design(A=A, n=nb.sum(1), k=kb.sum(1), beta=np.full(G, beta), loci=[f"l{j}" for j in range(m)],
               labels=["srv"] * G, nb=nb, kb=kb)
    return d, {f"l{j}" for j in truth}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "scale"))
    ap.add_argument("--sizes", default="1000,3000,10000,30000,100000")
    ap.add_argument("--reps", type=int, default=5)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rng = np.random.default_rng(0)
    rows = []
    for m in [int(x) for x in a.sizes.split(",")]:
        for kf in (1, 2, 3):
            ts, ok = [], 0
            for _ in range(a.reps):
                d, truth = make(m, rng, kf)
                t0 = time.time()
                diag = Rashomon(alpha=0.01).diagnose(d)
                ts.append(time.time() - t0)
                fl = {f.loci[0] for f in diag.findings} if all(len(f.loci) == 1 for f in diag.findings) else set()
                ok += fl == truth
            row = dict(m=m, G=5 * m, faults=kf, seconds_median=float(np.median(ts)), seconds_max=float(np.max(ts)),
                       exact=ok / a.reps, tests=int(d.n.sum()))
            rows.append(row)
            print(json.dumps(row), flush=True)
    with open(os.path.join(a.out, "scale.json"), "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1)


if __name__ == "__main__":
    main()
