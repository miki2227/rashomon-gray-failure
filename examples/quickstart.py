"""Conflicting observations in 40 lines: who is broken when the health check says "fine"?

Three clients call two replicas of `cart`. Every health check passes. Client c0 reports failures on both
replicas; c1 and c2 see none. A majority vote per replica would call both healthy (or blame them); the
evidence graph has one explanation that fits everything: c0's own client side.

    python examples/quickstart.py
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rashomon import Evidence, Rashomon  # noqa: E402

rng = np.random.default_rng(0)
clients, replicas, T = ["c0", "c1", "c2"], ["cart-0", "cart-1"], 30  # thirty 1-second bins
loci = [f"{c}.cli" for c in clients] + [f"{r}.{x}" for r in replicas for x in ("srv", "proc", "health")]
ev = Evidence(loci, n_bins=T)


def add(label, cover, per_bin, p_bad, baseline):
    """One group of tests: what it exercised (cover), how often it ran, how often it failed."""
    nb = np.full(T, float(per_bin))
    kb = rng.binomial(per_bin, p_bad, size=T).astype(float)
    ev.add(cover, nb.sum(), kb.sum(), baseline, label, nb=nb, kb=kb)


for r in replicas:
    add(f"health check of {r}", [f"{r}.health", f"{r}.proc"], 1, 0.0, 1e-4)
    for c in clients:
        # the callee's own log of the call: the server answered fine
        add(f"{r} serving {c}", [f"{r}.srv", f"{r}.proc"], 20, 0.001, 1e-3)
        # the caller's view of the same calls: c0 sees 15% of them fail
        add(f"{c} calling {r}", [f"{c}.cli"], 20, 0.15 if c == "c0" else 0.001, 1e-3)

print(Rashomon(alpha=0.001).diagnose(ev.build()).report())
