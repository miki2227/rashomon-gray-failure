"""Identifiability analysis and probe planning.

Let A be the (G x m) cover matrix of everything a system observes in a window.
Under the multiplicative-survival model, infinite data reveals exactly the
vector y = A theta (the excess hazard of every test group).  Hence:

* Theorem 1 (invisibility).  Two fault states theta, theta' are
  indistinguishable by *any* detector iff A theta = A theta'.  A fault with
  A theta = 0 on the observations a detector uses is invisible to it -- this
  is the formal content of "differential observability".
* Single faults are identifiable iff all columns of A are nonzero and pairwise
  distinct (``ambiguity_classes`` finds the violations).
* A k-sparse fault is recovered by a sparsest-explanation decoder iff it is the
  unique nonnegative solution of A theta' = A theta with |supp theta'| <= k
  (``sparsest_explanations`` checks this exactly for a given scenario).
  k-disjunctness of A is a sufficient condition (``disjunct_violations``).
* When the conditions fail, ``plan_probes`` greedily chooses synthetic probes
  (each a new row with a known cover) that refine the partition of loci into
  indistinguishable classes -- a separating-system construction with the usual
  ln(m) greedy approximation guarantee for set-cover-type objectives.
"""

from __future__ import annotations

from itertools import combinations

import numpy as np
import scipy.sparse as sp
from scipy.optimize import nnls

from .evidence import Design
from .infer import structural_classes


def _as_csc(x):
    if isinstance(x, Design):
        return x.csc, x.loci
    return sp.csc_matrix(x), None


def ambiguity_classes(design: Design):
    """Return (ambiguous_classes, blind) as lists of locus names.

    ambiguous_classes: classes with >= 2 members (identical evidence columns).
    blind: loci that no test in this design exercises (invisible).
    """
    classes, _R, blind = structural_classes(design.csc)
    amb = [[design.loci[j] for j in c] for c in classes if len(c) > 1]
    return amb, [design.loci[j] for j in blind]


def class_of(design: Design) -> dict:
    """Map locus name -> frozenset of its structurally equivalent loci (blind loci map to the blind set)."""
    classes, _R, blind = structural_classes(design.csc)
    out = {}
    for c in classes:
        fs = frozenset(design.loci[j] for j in c)
        for j in c:
            out[design.loci[j]] = fs
    bl = frozenset(design.loci[j] for j in blind)
    for j in blind:
        out[design.loci[j]] = bl
    return out


def _support_bool(A: sp.csc_matrix) -> np.ndarray:
    B = (A != 0).astype(bool).toarray()
    return B


def disjunct_violations(A, k: int = 1, max_report: int = 50):
    """Witnesses (f, T) with supp(a_f) subset of union(supp(a_t), t in T), |T| = k, f not in T.

    k-disjunct <=> no witnesses.  Only k in {1, 2} is supported (O(m^{k+1} G / 64)).
    """
    A, _ = _as_csc(A)
    B = _support_bool(A)
    G, m = B.shape
    nz = np.where(B.any(axis=0))[0]
    P = np.packbits(B[:, nz], axis=0)  # (G/8) x m'
    out = []
    if k == 1:
        for a, f in enumerate(nz):
            # f subset of g  <=>  (f & ~g) == 0
            res = (P[:, [a]] & ~P).any(axis=0)
            hits = np.where(~res)[0]
            for h in hits:
                if h != a:
                    out.append((int(f), (int(nz[h]),)))
                    if len(out) >= max_report:
                        return out
        return out
    if k == 2:
        mm = len(nz)
        for i in range(mm):
            for j in range(i + 1, mm):
                U = P[:, i] | P[:, j]
                res = (P & ~U[:, None]).any(axis=0)
                hits = np.where(~res)[0]
                for h in hits:
                    if h != i and h != j:
                        out.append((int(nz[h]), (int(nz[i]), int(nz[j]))))
                        if len(out) >= max_report:
                            return out
        return out
    raise ValueError("k must be 1 or 2")


def sparsest_explanations(design: Design, truth: dict, rel_tol: float = 1e-6, max_candidates: int = 60):
    """All nonnegative explanations of y = A theta_true using <= |truth| loci classes.

    `truth` maps locus name -> theta (> 0).  Returns a list of frozensets of
    class representatives' member-sets; the truth is identifiable (for a
    sparsest-explanation decoder) iff the list has exactly one element.
    Returns None if the search is too large.
    """
    classes, R, _blind = structural_classes(design.csc)
    name_to_class = {}
    for c, cols in enumerate(classes):
        for j in cols:
            name_to_class[design.loci[j]] = c
    th = np.zeros(R.shape[1])
    for name, v in truth.items():
        c = name_to_class.get(name)
        if c is None:  # invisible locus contributes nothing to y
            continue
        # equivalent loci in the same class add up
        th[c] += v
    y = R @ th
    if not np.any(y > 0):
        return []  # nothing observable: indistinguishable from healthy
    supp_y = y > rel_tol * y.max()
    Rb = (R != 0).toarray()
    contained = np.where(~(Rb & ~supp_y[:, None]).any(axis=0) & Rb.any(axis=0))[0]
    kmax = int((th > 0).sum())
    if len(contained) > max_candidates and kmax >= 3:
        return None
    sols = []
    Rd = R.toarray()
    ynorm = np.linalg.norm(y)
    for size in range(1, kmax + 1):
        for combo in combinations(contained, size):
            sub = Rd[:, combo]
            x, res = nnls(sub, y)
            if res <= rel_tol * ynorm and np.all(x > rel_tol * max(th.max(), 1e-12)):
                sols.append(frozenset(frozenset(design.loci[j] for j in classes[c]) for c in combo))
        if sols:  # sparsest level reached
            break
    return sols


def plan_probes(design: Design, probe_catalog: dict, budget: int | None = None):
    """Greedy separating-system construction.

    probe_catalog: {probe_name: iterable of locus names it exercises}.
    Starts from the partition of loci induced by the design's columns (blind
    loci together with the 'healthy' pseudo-locus form one class) and
    repeatedly adds the probe splitting the most indistinguishable pairs.

    Returns (chosen probe names in order, remaining ambiguous classes, blind loci).
    """
    classes, _R, blind = structural_classes(design.csc)
    parts = [set(design.loci[j] for j in c) for c in classes]
    blind_set = set(design.loci[j] for j in blind)
    HEALTHY = "__healthy__"
    parts.append(blind_set | {HEALTHY})
    catalog = {p: set(c) for p, c in probe_catalog.items()}
    chosen = []
    while budget is None or len(chosen) < budget:
        best, best_gain = None, 0
        for p, cov in catalog.items():
            if p in chosen:
                continue
            gain = 0
            for part in parts:
                if len(part) < 2:
                    continue
                inside = len(part & cov)
                gain += inside * (len(part) - inside)
            if gain > best_gain:
                best, best_gain = p, gain
        if best is None:
            break
        chosen.append(best)
        cov = catalog[best]
        new_parts = []
        for part in parts:
            a, b = part & cov, part - cov
            if a:
                new_parts.append(a)
            if b:
                new_parts.append(b)
        parts = new_parts
    remaining = [sorted(p - {HEALTHY}) for p in parts if len(p - {HEALTHY}) > 1 and HEALTHY not in p]
    still_blind = sorted(next((p - {HEALTHY} for p in parts if HEALTHY in p), set()))
    return chosen, remaining, still_blind



def _bc_bern(p, q):
    return np.sqrt(p * q) + np.sqrt((1.0 - p) * (1.0 - q))


def locus_logbc(design: Design, q_ref: float = 0.03):
    """Log Bhattacharyya coefficients between single-fault hypotheses at intensity q_ref.

    log BC(f, f') = sum_g n_g log bc_g over groups covering exactly one of f, f' (0/1 covers),
    bc_g = per-trial Bernoulli BC between the healthy and faulty bad-rates of group g, and
    log BC(f, H) = sum_{g covers f} n_g log bc_g against the no-fault hypothesis H.
    BC bounds the pairwise error of ANY test from below (1 - TV >= 1 - sqrt(1 - BC^2)) and the
    ML error from above (P(f -> f') <= BC): the currency of *statistical* identifiability.
    Structurally identical loci have BC = 1; a blind locus has BC(f, H) = 1.
    Returns (m x m log BC with -inf diagonal, length-m log BC vs H).
    """
    A = sp.csc_matrix((design.csc > 0).astype(float))
    theta = -np.log1p(-q_ref)
    p0 = -np.expm1(-design.beta)
    p1 = -np.expm1(-(design.beta + theta))
    c = design.n * np.log(np.maximum(_bc_bern(p1, p0), 1e-300))
    At = A.T.tocsr()
    Ac = np.asarray(At @ c).ravel()
    M = (At @ sp.diags(c) @ A).toarray()
    logbc = Ac[:, None] + Ac[None, :] - 2.0 * M
    np.fill_diagonal(logbc, -np.inf)
    return np.minimum(logbc, 0.0), np.minimum(Ac, 0.0)


def error_bound(logbc: np.ndarray, logbh: np.ndarray) -> float:
    """Upper bound on single-fault localization error of the ML rule (misses included):
    mean_f min(1, sum_{f'} BC(f, f') + BC(f, H))."""
    u = np.minimum(1.0, np.exp(logbc).sum(1) + np.exp(logbh))
    return float(u.mean())


def plan_probes_stat(design: Design, probe_catalog: dict, budget: int = 10, q_ref: float = 0.03,
                     n_per_probe: float = 30.0, beta_probe: float = 1e-3, exclude=()):
    """Statistical probe planning: greedily add the probe that most reduces the ML error bound.

    probe_catalog: {name: loci exercised}.  A probe adds n_per_probe trials per window with
    baseline bad-rate beta_probe, i.e. adds c_p = n_per_probe * log bc(p1, p0) < 0 to
    log BC(f, f') for every pair it separates and to log BC(f, H) for every locus it covers.
    One objective handles *structural* ambiguity (BC = 1), *statistical* weakness (BC close
    to 1, e.g. two loci separated only by three kubelet probes per window) and blindness.

    Returns (chosen probe names, bound after each addition, initial bound).
    """
    loci = list(design.loci)
    index = {l: i for i, l in enumerate(loci)}
    m = len(loci)
    logbc, logbh = locus_logbc(design, q_ref)
    theta = -np.log1p(-q_ref)
    p0 = -np.expm1(-beta_probe)
    p1 = -np.expm1(-(beta_probe + theta))
    cp = float(n_per_probe * np.log(_bc_bern(p1, p0)))
    cands = {}
    for name, cov in probe_catalog.items():
        if name in exclude:
            continue
        v = np.zeros(m, bool)
        for l in cov:
            if l in index:
                v[index[l]] = True
        if v.any():
            cands[name] = v
    u0 = error_bound(logbc, logbh)
    chosen, trace = [], []
    cur = u0
    for _ in range(budget):
        best = None
        for name, v in cands.items():
            if name in chosen:
                continue
            l2 = logbc + cp * (v[:, None] != v[None, :])
            h2 = logbh + cp * v
            u = error_bound(l2, h2)
            if best is None or u < best[0]:
                best = (u, name, l2, h2)
        if best is None or best[0] >= cur - 1e-9:
            break
        cur, name, logbc, logbh = best
        chosen.append(name)
        trace.append(cur)
    return chosen, trace, u0
