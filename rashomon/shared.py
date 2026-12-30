"""Shared-resource consolidation: one cause, heterogeneous impact.

A saturated host CPU or a lossy NIC hurts every workload that uses it, but not by the same amount.  On the
real cluster, one CPU hog left one pod's requests 23% slow and another pod's on the same node 0.1% slow.
The noisy-OR model gives each locus a single intensity, so the forward search explains such a fault with
several narrower loci (the most-affected pods, endpoints or caller->callee pairs).  All of these lie
inside the shared resource's footprint, and the weakly affected rest is left behind as "unexplained".

Two hypotheses fit those findings equally well:
  H_ind:    k independent faults, one per finding (the other consumers of the resource are healthy);
  H_shared: one fault of the shared resource F with consumer-specific impact (its other consumers are
            degraded too, if only slightly).
They differ only on F's *remainder*: the tests that F can spoil and that no finding already explains.
Under H_ind the remainder is at baseline; under H_shared it is not.  The test is the one-sided Rao score
test of theta_F > 0 on the remainder, at theta = 0 (baselines only):

    U = sum_g a_gF (k_g / (1 - e^{-beta_g}) - n_g),   I = sum_g a_gF^2 n_g e^{-beta_g} / (1 - e^{-beta_g}),

with the same in-window cluster-robust dispersion as the main detector (per-time-bin scores, floor 1).
(If F is itself already a finding, the narrower findings inside its column are folded into it as
components without a test: both readings fit identically and the remedy for F covers them.)
H_ind is rejected when z = U / sqrt(phi I) exceeds the one-sided normal quantile at alpha / (number of
shared loci tested).  The members are then reported as one finding on F, with `components` listing
(member, intensity).  Under H_ind, a false merge happens with probability <= alpha (up to the accuracy
of the dispersion approximation).  Among the competing shared loci the largest z wins: a NIC fault's
remainder is the node's cross-node traffic, and the host's remainder dilutes it with healthy server
tests.
"""

from __future__ import annotations

import copy

import numpy as np
from scipy import stats

from .infer import Diagnosis, Finding
from .likelihood import dphi, fisher_w


def _rows(A_csc, j):
    lo, hi = A_csc.indptr[j], A_csc.indptr[j + 1]
    r = A_csc.indices[lo:hi]
    v = A_csc.data[lo:hi]
    return r[v > 0], v[v > 0]


def _support(A_csc, j):
    return set(_rows(A_csc, j)[0].tolist())


def _split(A_csc, loci, rest, footprint, shared, members):
    """members + [c] for the narrowest non-shared locus c with rest <= supp(c) <= footprint; [] if none."""
    if not rest:
        return list(members)
    A = A_csc.tocsr()
    g = next(iter(rest))
    cand = [j for j in A.indices[A.indptr[g]:A.indptr[g + 1]].tolist() if loci[j] not in shared]
    ok = [(len(s), j) for j in cand for s in [_support(A_csc, j)] if rest <= s <= footprint]
    return list(members) + [loci[min(ok)[1]]] if ok else []


def remainder_score(design, rows, w, min_bins: int = 5, floor: float = 1.0):
    """One-sided score statistic of a locus with weights w on groups `rows`, at baselines.
    Returns (z, U, I, phi)."""
    if len(rows) == 0:
        return 0.0, 0.0, 0.0, 1.0
    b = design.beta[rows]
    U = float(-(w * dphi(b, design.n[rows], design.k[rows])).sum())
    I = float((w * w * fisher_w(b, design.n[rows])).sum())
    if I <= 0:
        return 0.0, U, I, 1.0
    ph = floor
    if design.nb is not None:
        nb, kb = design.nb[rows], design.kb[rows]
        Ub = -(w[:, None] * dphi(b[:, None], nb, kb)).sum(0)
        Ib = (w[:, None] ** 2 * fisher_w(b[:, None], nb)).sum(0)
        T = int((Ib > 0).sum())
        if T >= min_bins:
            r = Ub - Ib * (U / I)
            ph = max(floor, float((r * r).sum() / I * T / (T - 1)))
    return U / np.sqrt(ph * I), U, I, ph


def direct_evidence(diag: Diagnosis, design, alpha: float = 0.01) -> Diagnosis:
    """Convict a locus on tests that exercise nothing else (single-locus covers, e.g. "the container stayed up").

    The main test pools a locus's whole column, and a burst elsewhere in the column inflates its dispersion.
    A crash is then hidden by its own symptoms: one outage is one burst (Proposition 6).  Tests with a
    single-locus cover have no competing explanation, so they are also tested on their own: exact binomial
    tail against the baseline, Bonferroni over the single-locus groups."""
    A = design.csc.tocsr()
    size = np.diff(A.indptr)
    rows = np.nonzero(size == 1)[0]
    if not len(rows):
        return diag
    named = {l for f in diag.findings for l in f.loci}
    out = copy.copy(diag)
    out.findings = list(diag.findings)
    for g in rows:
        l = design.loci[A.indices[A.indptr[g]]]
        n, k = int(round(design.n[g])), int(round(design.k[g]))
        if k < 1 or l in named:
            continue
        p0 = -np.expm1(-design.beta[g])
        p = float(stats.binom.sf(k - 1, n, p0)) * len(rows)
        if p < alpha:
            q = k / n
            lr = 2.0 * (stats.binom.logpmf(k, n, q) - stats.binom.logpmf(k, n, p0))
            out.findings.append(Finding(loci=[l], intensity=q, theta=float(-np.log1p(-min(q, 0.999))),
                                        deviance=float(lr), p_value=p, tests=n, bad=k))
            named.add(l)
    return out


def consolidate(diag: Diagnosis, design, shared, alpha: float = 0.01, min_members: int = 1,
                return_tests: bool = False, reach=None, cap: float = 3.0):
    """Merge narrower findings into the shared locus that explains them (module docstring).

    `reach[F]` (optional) lists groups that F can spoil *indirectly*, through operations the telemetry does not
    show: a pod's DNS lookups and untraced calls cross its NIC.  F is never convicted on them.  Once F is a
    finding on its own tests, a narrower finding m is read as its side effect when (i) m has no significant
    excess on tests F cannot reach, directly or indirectly, and (ii) m is at most `cap` times as intense as F.
    """
    A = design.csc
    idx = {l: i for i, l in enumerate(design.loci)}
    shared = [l for l in shared if l in idx]
    shared_set = set(shared)
    # two levels: a pod's server (.srv) is shared by its endpoints; hosts, NICs, racks, ... are shared by pods.
    # A finding can be folded into a shared locus of a higher level only.
    level = {l: 1 if l.endswith(".srv") else 1.5 if l.endswith(".proc") else 2 for l in shared}
    reach = {F: set(g) for F, g in (reach or {}).items() if F in shared_set}

    def side_effect(f, F_f):
        """f is explained by the already convicted F_f through F's reach."""
        F = F_f.primary
        if F not in reach or f is F_f or f.components or level.get(f.primary, 0) >= level[F]:
            return False
        s = fsup(f)
        inside = s & (sup[F] | reach[F])
        if not inside or f.theta > cap * F_f.theta:
            return False
        rest = np.array(sorted(s - inside), dtype=int)
        if not len(rest):
            return True
        r, wv = _rows(A, idx[f.primary])
        w = dict(zip(r.tolist(), wv.tolist()))
        z = remainder_score(design, rest, np.array([w[g] for g in rest.tolist()]))[0]
        return z <= stats.norm.isf(alpha)

    def below(f, F):
        return level.get(f.primary, 0) < level[F] and bool(fsup(f)) and fsup(f) <= sup[F]

    def flat(fs):
        return [c for f in fs for c in (f.components or [(f.primary, round(float(f.intensity), 4))])]

    col = {l: _rows(A, idx[l]) for l in shared}
    sup = {l: set(col[l][0].tolist()) for l in shared}
    cache = {}

    def fsup(f):
        key = f.loci[0]
        if key not in cache:
            cache[key] = set(_rows(A, idx[key])[0].tolist()) if key in idx else set()
        return cache[key]

    findings = [copy.copy(f) for f in diag.findings]  # never mutate the caller's diagnosis
    # (a) the shared locus is itself a finding: narrower findings inside its column are its most-affected
    #     consumers (heterogeneity), not separate faults -- the likelihood cannot tell these apart, the operator
    #     action (drain / fix the resource) covers them, and they are kept as components.  Most specific first.
    for F in sorted({f.primary for f in findings if f.primary in shared_set}, key=lambda l: len(sup[l])):
        host_f = next(f for f in findings if f.primary == F)
        mem = [f for f in findings if f is not host_f and (below(f, F) or side_effect(f, host_f))]
        if mem:
            host_f.components = [(F, round(float(host_f.intensity), 4))] + flat(mem)
            host_f.deviance = float(host_f.deviance + sum(f.deviance for f in mem))
            findings = [f for f in findings if all(f is not m for m in mem)]
    # (b) the shared locus is not a finding: merge only if its remainder is degraded (score test)
    tests = []
    n_tested = None
    while True:
        explained = set()
        for f in findings:
            explained |= (sup[f.primary] | reach.get(f.primary, set())) if f.primary in shared_set else fsup(f)
        cand = []
        for F in shared:
            if any(f.primary == F for f in findings):
                continue
            mem = [f for f in findings if below(f, F)]
            if len(mem) < min_members:
                continue
            r, wv = col[F]
            keep = np.array([g not in explained for g in r.tolist()], dtype=bool)
            z, U, I, ph = remainder_score(design, r[keep], wv[keep])
            cand.append((z, F, mem, int(keep.sum()), ph))
        if n_tested is None:
            n_tested = max(len(cand), 1)  # Bonferroni over the shared loci with members in the first pass
        crit = stats.norm.isf(alpha / n_tested)
        tests += [dict(locus=F, z=round(float(z), 2), members=[f.primary for f in mem], remainder=nr,
                       phi=round(float(ph), 2), crit=round(float(crit), 2)) for z, F, mem, nr, ph in cand]
        sig = [c for c in cand if c[0] > crit]
        if not sig:
            break
        z, F, mem, _, ph = max(sig, key=lambda c: c[0])
        comp = Finding(loci=[F], intensity=float(max(f.intensity for f in mem)),
                       theta=float(max(f.theta for f in mem)), deviance=float(sum(f.deviance for f in mem)),
                       p_value=float(min(min(f.p_value for f in mem), stats.norm.sf(z) * n_tested)),
                       tests=float(len(sup[F])), bad=float(design.k[list(sup[F])].sum()),
                       dispersion=float(max(f.dispersion for f in mem)))
        comp.components = flat(mem)
        findings = [f for f in findings if all(f is not m for m in mem)] + [comp]
    # A merge is ambiguous when one narrower locus covers everything F is needed for beyond its members: then
    # `members + that locus` fits exactly as well (typical of a host with two instances).  Report both readings.
    for f in findings:
        if f.components:
            F, mem = f.primary, [m for m, _ in f.components if m != f.primary]
            rest = sup[F] - set().union(*[_support(A, idx[m]) for m in mem])
            f.split = _split(A, design.loci, rest, sup[F], {l for l in shared if level[l] >= level[F]}, mem)
    findings.sort(key=lambda f: -f.deviance)
    covered = set()
    for f in findings:
        if f.components:
            covered |= sup[f.primary]
        covered |= reach.get(f.primary, set())
    unexplained = [u for u in diag.unexplained if u.get("group") not in covered]
    out = Diagnosis(findings=findings, unexplained=unexplained, blind=diag.blind, threshold=diag.threshold,
                    dispersion=diag.dispersion, n_classes=diag.n_classes, total_tests=diag.total_tests,
                    total_bad=diag.total_bad)
    return (out, tests) if return_tests else out
