"""Evidence graph: grouped Bernoulli tests over a vocabulary of fault loci.

A *test* is one observed operation (an RPC attempt seen by a client sidecar,
the server-side processing of that RPC, a health probe, a synthetic probe...).
Its outcome is binary (good / bad, where bad = error or SLO-violating latency).
Each test has a *cover*: the set of fault loci whose failure could spoil it,
optionally with weights in (0, 1] meaning "probability this test exercised the
locus" (used when per-request paths are unknown, e.g. metrics without traces).

Tests with an identical cover and identical baseline hazard are exchangeable
under the model, so they are aggregated into a *group* (n trials, k bad).

The evidence graph is the bipartite graph groups <-> loci given by the cover
matrix A (G x m), A[g, f] = weight of locus f in group g's cover.

Optionally every group also keeps its counts per *time bin* (nb, kb: G x T).
The point estimates only use the totals; the bins feed the cluster-robust
(sandwich) dispersion estimate in :mod:`rashomon.infer`, which is what makes
the test statistics honest when bad outcomes arrive in bursts (GC pauses,
retry storms, queueing) instead of independently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Hashable, Iterable, Mapping, Sequence

import numpy as np
import scipy.sparse as sp

BETA_FLOOR = 1e-6  # minimum baseline hazard so that a bad outcome is never impossible


def _norm_cover(cover) -> dict:
    if isinstance(cover, Mapping):
        return {c: float(w) for c, w in cover.items() if w > 0}
    return {c: 1.0 for c in cover}


class Evidence:
    """Mutable accumulator of tests.  Call :meth:`build` to obtain a Design."""

    def __init__(self, loci: Sequence[str], n_bins: int = 0):
        self.loci = list(loci)
        self.n_bins = int(n_bins)
        self.index = {name: i for i, name in enumerate(self.loci)}
        if len(self.index) != len(self.loci):
            raise ValueError("duplicate locus names")
        self._acc: dict[tuple, list] = {}

    def add(self, cover, n: float, k: float, beta: float, label: Hashable = None, nb=None, kb=None) -> None:
        """Add n tests, k of which were bad, sharing `cover` and baseline `beta`.

        `label` is free-form metadata kept for reporting (e.g. observer name);
        groups with different labels are kept separate.  `nb`, `kb` (length
        n_bins, summing to n and k) give the same counts split by time bin.
        """
        if n <= 0:
            return
        if k < 0 or k > n:
            raise ValueError(f"need 0 <= k <= n, got k={k}, n={n}")
        cov = _norm_cover(cover)
        idx = tuple(sorted((self.index[c], round(w, 6)) for c, w in cov.items()))
        key = (idx, round(max(float(beta), BETA_FLOOR), 12), label)
        T = self.n_bins
        if T:
            if nb is None:  # no timing information: put everything in bin 0 (no dispersion evidence)
                nb, kb = np.zeros(T), np.zeros(T)
                nb[0], kb[0] = n, k
            nb, kb = np.asarray(nb, float), np.asarray(kb, float)
        acc = self._acc.get(key)
        if acc is None:
            self._acc[key] = [float(n), float(k)] + ([nb.copy(), kb.copy()] if T else [])
        else:
            acc[0] += n
            acc[1] += k
            if T:
                acc[2] += nb
                acc[3] += kb

    def add_groups(self, covers, n, k, beta, labels=None) -> None:
        labels = labels if labels is not None else [None] * len(covers)
        for c, nn, kk, bb, ll in zip(covers, n, k, beta, labels):
            self.add(c, nn, kk, bb, ll)

    def merge(self, other: "Evidence") -> "Evidence":
        if other.loci != self.loci:
            raise ValueError("vocabularies differ")
        if other.n_bins != self.n_bins:
            raise ValueError("time-bin layouts differ")
        for key, val in other._acc.items():
            acc = self._acc.get(key)
            if acc is None:
                self._acc[key] = [v.copy() if isinstance(v, np.ndarray) else v for v in val]
            else:
                for i, v in enumerate(val):
                    acc[i] = acc[i] + v
        return self

    def scaled(self, factor: float) -> "Evidence":
        """Exponentially-decayed copy (streaming use): counts multiplied by factor."""
        out = Evidence(self.loci, self.n_bins)
        out._acc = {key: [v * factor for v in val] for key, val in self._acc.items()}
        return out

    def __len__(self) -> int:
        return len(self._acc)

    def build(self) -> "Design":
        keys = list(self._acc.keys())
        G, m = len(keys), len(self.loci)
        rows, cols, vals = [], [], []
        n = np.empty(G)
        k = np.empty(G)
        beta = np.empty(G)
        labels = []
        T = self.n_bins
        nb = np.zeros((G, T)) if T else None
        kb = np.zeros((G, T)) if T else None
        for g, key in enumerate(keys):
            idx, b, label = key
            for j, w in idx:
                rows.append(g)
                cols.append(j)
                vals.append(w)
            acc = self._acc[key]
            n[g], k[g] = acc[0], acc[1]
            if T:
                nb[g], kb[g] = acc[2], acc[3]
            beta[g] = b
            labels.append(label)
        A = sp.csr_matrix((vals, (rows, cols)), shape=(G, m), dtype=float)
        return Design(A=A, n=n, k=k, beta=beta, loci=list(self.loci), labels=labels, nb=nb, kb=kb)


@dataclass
class Design:
    """Immutable evidence matrix used by the inference engine."""

    A: sp.csr_matrix  # G x m cover matrix (weights in (0, 1])
    n: np.ndarray  # trials per group
    k: np.ndarray  # bad outcomes per group
    beta: np.ndarray  # baseline hazard per group (healthy-state "leak")
    loci: list
    labels: list = field(default_factory=list)
    nb: np.ndarray | None = None  # optional G x T per-time-bin trials
    kb: np.ndarray | None = None  # optional G x T per-time-bin bad outcomes

    def __post_init__(self):
        self.A = sp.csr_matrix(self.A)
        self.n = np.asarray(self.n, dtype=float)
        self.k = np.asarray(self.k, dtype=float)
        self.beta = np.maximum(np.asarray(self.beta, dtype=float), BETA_FLOOR)
        if self.nb is not None:
            self.nb = np.asarray(self.nb, dtype=float)
            self.kb = np.asarray(self.kb, dtype=float)
            if self.nb.shape != self.kb.shape or self.nb.shape[0] != len(self.n):
                raise ValueError("nb/kb must be G x T")
        self._csc = None

    @property
    def n_bins(self) -> int:
        return 0 if self.nb is None else self.nb.shape[1]

    @property
    def csc(self) -> sp.csc_matrix:
        if self._csc is None:
            self._csc = self.A.tocsc()
        return self._csc

    @property
    def shape(self):
        return self.A.shape

    def column_tests(self) -> np.ndarray:
        """Number of tests touching each locus (weighted)."""
        return np.asarray(self.csc.T @ self.n).ravel()

    def column_bad(self) -> np.ndarray:
        return np.asarray(self.csc.T @ self.k).ravel()

    def restrict_rows(self, mask: np.ndarray) -> "Design":
        mask = np.asarray(mask, dtype=bool)
        return Design(
            A=self.A[mask],
            n=self.n[mask],
            k=self.k[mask],
            beta=self.beta[mask],
            loci=self.loci,
            labels=[l for l, keep in zip(self.labels, mask) if keep] if self.labels else [],
            nb=None if self.nb is None else self.nb[mask],
            kb=None if self.kb is None else self.kb[mask],
        )

    def summary(self) -> str:
        G, m = self.A.shape
        return (
            f"Design: {G} groups, {m} loci, {int(self.n.sum())} tests, "
            f"{int(self.k.sum())} bad ({self.k.sum() / max(self.n.sum(), 1):.4%})"
        )


def stack(designs: Iterable[Design]) -> Design:
    designs = list(designs)
    loci = designs[0].loci
    for d in designs:
        if d.loci != loci:
            raise ValueError("vocabularies differ")
    Ts = {d.n_bins for d in designs}
    binned = len(Ts) == 1 and 0 not in Ts
    return Design(
        A=sp.vstack([d.A for d in designs]).tocsr(),
        n=np.concatenate([d.n for d in designs]),
        k=np.concatenate([d.k for d in designs]),
        beta=np.concatenate([d.beta for d in designs]),
        loci=loci,
        labels=sum((list(d.labels) for d in designs), []),
        nb=np.vstack([d.nb for d in designs]) if binned else None,
        kb=np.vstack([d.kb for d in designs]) if binned else None,
    )
