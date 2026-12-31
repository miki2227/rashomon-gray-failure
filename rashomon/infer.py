"""Rashomon inference: sparsest calibrated explanation of conflicting observations.

Algorithm (per evaluation window)
---------------------------------
0. Merge structurally indistinguishable loci (identical cover columns) into
   *classes* -- no estimator can separate them (Theorem 1).  Loci with no
   evidence are reported as *blind*.
1. Forward selection.  Starting from the healthy model (theta = 0), compute the
   Rao score of every class in one sparse mat-vec, take the most promising
   candidates, refit the convex likelihood exactly with each added, and accept
   the one with the largest likelihood-ratio (deviance) improvement if it
   exceeds the Bonferroni-calibrated boundary threshold c(alpha / C) and its
   estimated intensity q >= q_min.  A weaker class is accepted only if it covers
   a group that the residual test (step 4) reports as anomalous.  If every
   candidate on the shortlist is rejected, the search continues down the list.
   An anomalous group with repeated failures can also put a class on the
   list when the null score underestimates its fitted likelihood gain.
2. Pruning.  After each acceptance, drop any active class whose drop-one
   likelihood-ratio falls below the threshold (it became redundant).
3. Alternatives.  For every finding, swap it with each overlapping class and
   refit; classes whose likelihood is within a factor `alt_ratio` are reported
   as statistically plausible alternatives with relative weights.
4. Residual test.  Groups whose bad count is still significantly above the
   fitted model are reported as *unexplained* (fault outside the vocabulary or
   model misspecification) -- detection without localization.

The LRT for a boundary parameter (theta_f >= 0) is asymptotically
0.5*chi2_0 + 0.5*chi2_1 (Chernoff 1954; Self & Liang 1987), so
c(a) = chi2.isf(2a, 1).

Dependent (bursty) outcomes.  Real bad outcomes are not independent: a 400 ms
GC pause spoils every request that arrives during it, a retry storm hits many
calls at once.  A binomial likelihood then counts one burst as dozens of
independent pieces of evidence and the LRT is badly anti-conservative.  When
the design carries per-time-bin counts, every deviance involving class c is
divided by a *cluster-robust (sandwich) dispersion* phi_c >= 1: the empirical
variance of c's score across time bins, at the fitted model, over its
model-based (Fisher) variance -- the quasi-likelihood / GEE correction of
Wedderburn (1974) and Liang & Zeger (1986) with time bins as clusters.
Any dependence shorter than a bin is absorbed; a transient burst confined to
one bin gets phi_c ~ its own score and an LR ~ 1, while a persistent fault
keeps phi_c ~ 1 and full power.  Nothing is estimated from fault data.
A fixed dispersion factor (estimated on healthy history,
:func:`calibrate_dispersion`) remains available as a floor.

Optional second tier (OFF by default -- a documented negative result).  The
in-window sandwich is scale-free: one 2 s outage and one 0.6 s GC pause both look
like "all evidence in one bin", so a fault confined to one or two bins is hard to
tell from a healthy burst.  If `history` dispersions are supplied
(:func:`history_dispersion`, a variance ratio over many healthy bins per locus),
each candidate is also tested with its deviance scaled by the history dispersion,
each tier at alpha / 2.  On the benchmark this catches every flapping process but
raises the false-alarm rate to ~28%: a variance ratio cannot control the extreme
tail of heavy-tailed burst noise at Bonferroni levels.  Use longer windows for
short-outage faults instead (they turn one burst into several).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp
from scipy import stats

from .evidence import Design
from .likelihood import dphi, fisher_w, fit_active, group_deviance, phi


def boundary_threshold(alpha: float) -> float:
    """Critical value of 0.5*chi2_0 + 0.5*chi2_1 at level alpha."""
    alpha = float(np.clip(alpha, 1e-300, 0.49))
    return float(stats.chi2.isf(2.0 * alpha, 1))


def structural_classes(A: sp.csc_matrix):
    """Group columns with identical (support, weights).

    Returns (classes, R, blind) where classes[c] is an array of original column
    indices, R is the G x C csc matrix of representative columns and blind is
    the array of all-zero columns.
    """
    A = sp.csc_matrix(A)
    A.sort_indices()
    sig: dict[bytes, int] = {}
    classes: list[list[int]] = []
    reps: list[int] = []
    blind: list[int] = []
    for j in range(A.shape[1]):
        lo, hi = A.indptr[j], A.indptr[j + 1]
        if hi == lo:
            blind.append(j)
            continue
        key = A.indices[lo:hi].tobytes() + np.round(A.data[lo:hi], 6).tobytes()
        c = sig.get(key)
        if c is None:
            sig[key] = len(classes)
            classes.append([j])
            reps.append(j)
        else:
            classes[c].append(j)
    R = A[:, reps] if reps else sp.csc_matrix((A.shape[0], 0))
    return [np.array(c) for c in classes], sp.csc_matrix(R), np.array(blind, dtype=int)


@dataclass
class Finding:
    loci: list  # structurally equivalent members (indistinguishable)
    intensity: float  # q = 1 - exp(-theta): fraction of exercising tests spoiled
    theta: float
    deviance: float  # drop-one likelihood-ratio statistic (dispersion-scaled)
    p_value: float  # Bonferroni-adjusted boundary-LRT p-value
    tests: float  # tests whose cover includes this class
    bad: float  # bad outcomes among those tests
    alternatives: list = field(default_factory=list)  # [(members, weight)], weight relative, sums to 1 with self
    self_weight: float = 1.0
    dispersion: float = 1.0  # cluster-robust dispersion used for this finding
    components: list = field(default_factory=list)  # shared-resource finding: [(member locus, intensity)]
    split: list = field(default_factory=list)  # independent faults that explain a shared finding equally well
    weak: bool = False  # intensity below q_min: named only because it explains an otherwise unexplained anomaly

    @property
    def primary(self) -> str:
        return self.loci[0]

    def candidates(self) -> list:
        """All loci consistent with this finding: own class + plausible alternatives."""
        out = list(self.loci)
        for members, _w in self.alternatives:
            out.extend(members)
        return out


@dataclass
class Diagnosis:
    findings: list
    unexplained: list
    blind: list
    threshold: float
    dispersion: float
    n_classes: int
    total_tests: float
    total_bad: float

    @property
    def alarm(self) -> bool:
        return bool(self.findings) or bool(self.unexplained)

    def flagged(self) -> set:
        out = set()
        for f in self.findings:
            out.update(f.loci)
        return out

    def report(self, max_alt: int = 4) -> str:
        lines = [
            f"Rashomon diagnosis: {len(self.findings)} finding(s), "
            f"{len(self.unexplained)} unexplained anomaly group(s); "
            f"{int(self.total_bad)}/{int(self.total_tests)} bad tests; "
            f"threshold={self.threshold:.1f}, dispersion={self.dispersion:.2f}, classes={self.n_classes}"
        ]
        for i, f in enumerate(self.findings, 1):
            same = "" if len(f.loci) == 1 else f"  (indistinguishable from: {', '.join(f.loci[1:])})"
            lines.append(
                f"  [{i}] {f.primary}: intensity q={f.intensity:.3f}, LR={f.deviance:.1f}, "
                f"p={f.p_value:.2e}, phi={f.dispersion:.2f}, evidence {int(f.bad)}/{int(f.tests)} bad{same}"
            )
            if f.alternatives:
                tot = f.self_weight + sum(w for _, w in f.alternatives)
                alts = sorted(f.alternatives, key=lambda t: -t[1])[:max_alt]
                lines.append(
                    f"      confidence {f.self_weight / tot:.0%}; plausible alternatives: "
                    + "; ".join(f"{m[0]} ({w / tot:.0%})" for m, w in alts)
                )
            if f.weak:
                lines.append("      weak: below the minimum intensity, named because it explains a significant anomaly")
            if f.components:
                lines.append("      most affected: " + ", ".join(f"{m} (q={q:.3f})" for m, q in f.components[:6]))
            if f.split:
                lines.append("      fits equally well as independent faults at: " + ", ".join(f.split))
        for u in self.unexplained[:5]:
            lines.append(f"  [?] unexplained excess: {u['bad']}/{int(u['n'])} bad (expected {u['expected']:.1f}) on {u['cover']}")
        return "\n".join(lines)


def _hac_ss(r, lag: int = 1):
    """Newey-West (Bartlett-weighted) long-run sum of squares of r along the last (time) axis:
    sum_t r_t^2 + 2 sum_{l=1..lag} (1 - l/(lag+1)) sum_t r_t r_{t+l}; never below 0."""
    r = np.asarray(r, dtype=float)
    ss = (r * r).sum(-1)
    for l in range(1, lag + 1):
        ss = ss + 2.0 * (1.0 - l / (lag + 1.0)) * (r[..., l:] * r[..., :-l]).sum(-1)
    return np.maximum(ss, 0.0)


class Rashomon:
    def __init__(
        self,
        alpha: float = 0.01,
        q_min: float = 0.01,
        dispersion: float = 1.0,
        top_m: int = 8,
        max_faults: int = 8,
        alt_ratio: float = 20.0,
        max_alt_candidates: int = 12,
        residual_alpha: float = 0.01,
        priority=None,
        temporal: bool = True,
        min_bins: int = 8,
        history: dict | None = None,
        hac_lag: int = 0,
        name_weak: bool = True,
    ):
        self.alpha = alpha
        self.q_min = q_min
        self.dispersion = max(float(dispersion), 1.0)
        self.top_m = top_m
        self.max_faults = max_faults
        self.alt_ratio = alt_ratio
        self.max_alt_candidates = max_alt_candidates
        self.residual_alpha = residual_alpha
        self.priority = priority  # callable(locus_name) -> sort key for class representatives
        self.temporal = temporal  # use per-time-bin counts (if present) for cluster-robust dispersion
        self.min_bins = min_bins  # fewer informative bins than this -> fall back to the fixed dispersion
        self.history = history  # locus -> (phi, nu) null dispersion learned on healthy history (tier 2)
        # Newey-West (Bartlett) lags across adjacent time bins: covers bursts that straddle a bin edge
        self.hac_lag = int(hac_lag)
        # A locus with intensity below q_min may be named only if it explains an anomaly that the residual test
        # would otherwise report as unexplained.  It names an alarm the window raises anyway; it never adds one.
        self.name_weak = name_weak

    # ------------------------------------------------------------------ fitting
    def _setup(self, design: Design):
        self.d = design
        self.classes, self.R, self.blind_idx = structural_classes(design.csc)
        self.R2 = self.R.multiply(self.R).tocsc()
        self.base_phi = phi(design.beta, design.n, design.k)
        self.C = self.R.shape[1]
        # row index lists per class (for fast union)
        self.rows_of = [self.R.indices[self.R.indptr[c]: self.R.indptr[c + 1]] for c in range(self.C)]
        self.w_of = [self.R.data[self.R.indptr[c]: self.R.indptr[c + 1]] for c in range(self.C)]
        self._cache: dict[tuple, tuple] = {}
        self._pcache: dict[tuple, tuple] = {}
        self._ccache: dict[tuple, float] = {}
        self.binned = bool(self.temporal and design.nb is not None and design.n_bins >= self.min_bins)
        self.hist_of = None
        if self.history:
            hv = []
            for c in self.classes:
                vals = [self.history.get(design.loci[j]) for j in c]
                vals = [v for v in vals if v is not None]
                # a class is as bursty as its burstiest member; unknown -> tier 2 unavailable
                hv.append((max(v[0] for v in vals), min(v[1] for v in vals)) if len(vals) == len(c) else None)
            self.hist_of = hv
            self._hist_phi = np.array([np.inf if h is None else h[0] for h in hv])

    # ------------------------------------------------------------- dispersion
    def _tdisp(self, c, s, key=None):
        """Cluster-robust dispersion of class c at hazard vector s (>= the fixed floor).

        U_t = sum_g w_gc dphi_g(s_g; n_gt, k_gt) is c's score in bin t and
        I_t = sum_g w_gc^2 fisher_g(s_g; n_gt) its model variance; with
        r_t = U_t - I_t * sum(U) / sum(I) (centred: removes the part a refit of
        theta_c would absorb),  phi_c = T'/(T'-1) * sum r_t^2 / sum I_t.

        Returns (phi, nu): nu = T' - 1 degrees of freedom when the estimate is
        binding (phi > fixed floor), else None (variance treated as known).
        """
        if not self.binned:
            return self.dispersion, None
        if key is not None and (key, c) in self._pcache:
            return self._pcache[(key, c)]
        rows, w = self.rows_of[c], self.w_of[c]
        sr = np.maximum(s[rows], 1e-12)[:, None]
        U = w @ dphi(sr, self.d.nb[rows], self.d.kb[rows])
        I = (w * w) @ fisher_w(sr, self.d.nb[rows])
        It, Tn = float(I.sum()), int((I > 0).sum())
        out = (self.dispersion, None)
        if It > 0 and Tn >= self.min_bins:
            r = U - I * (U.sum() / It)
            ss = _hac_ss(r, self.hac_lag) if self.hac_lag else (r * r).sum()
            ph = float(ss) / It * Tn / (Tn - 1)
            if ph > self.dispersion:
                out = (ph, Tn - 1)
        if key is not None:
            self._pcache[(key, c)] = out
        return out

    def _screen_disp(self, s):
        """One-step (linearised) robust dispersion for every class, for screening only."""
        if not self.binned:
            return np.full(self.C, self.dispersion)
        sb = np.maximum(s, 1e-12)[:, None]
        Ub = np.asarray(self.R.T @ dphi(sb, self.d.nb, self.d.kb))
        Ib = np.asarray(self.R2.T @ fisher_w(sb, self.d.nb))
        I = Ib.sum(1)
        Tn = (Ib > 0).sum(1)
        with np.errstate(divide="ignore", invalid="ignore"):
            r = Ub - Ib * (Ub.sum(1) / np.maximum(I, 1e-300))[:, None]
            ss = _hac_ss(r, self.hac_lag) if self.hac_lag else (r * r).sum(1)
            ph = ss / np.maximum(I, 1e-300) * Tn / np.maximum(Tn - 1, 1)
        ph = np.where((Tn >= self.min_bins) & (I > 0), ph, 1.0)
        return np.maximum(self.dispersion, ph)

    def _fit(self, S, init=None):
        """Exact constrained MLE on class set S. Returns (theta, L_rel, rows, s_rows)."""
        key = tuple(sorted(S))
        if key in self._cache and init is None:
            return self._cache[key]
        if not S:
            return np.zeros(0), 0.0, np.zeros(0, dtype=int), np.zeros(0)
        rows = np.unique(np.concatenate([self.rows_of[c] for c in key]))
        M = self.R[rows][:, list(key)].toarray()
        d = self.d
        b, n, k = d.beta[rows], d.n[rows], d.k[rows]
        if init is None:
            # one Fisher-scoring step from zero per coordinate as a warm start
            w = fisher_w(b, n)
            g = M.T @ dphi(b, n, k)
            info = (M * M).T @ w
            init = np.maximum(-g / np.maximum(info, 1e-300), 0.0)
        theta, obj, s = fit_active(M, b, n, k, theta0=init)
        L_rel = obj - float(self.base_phi[rows].sum())
        out = (theta, L_rel, rows, s)
        self._cache[key] = out
        return out

    def _global_s(self, S, theta):
        s = self.d.beta.copy()
        if S:
            s += self.R[:, list(S)] @ np.asarray(theta)
        return s

    # ---------------------------------------------------------------- diagnose
    def _disp_at(self, c, theta_map):
        """(phi, nu) of class c at the fit `theta_map` (dict class -> theta)."""
        key = tuple(sorted(theta_map))
        if not self.binned:
            return self.dispersion, None
        if (key, c) in self._pcache:
            return self._pcache[(key, c)]
        s = self._global_s(list(key), [theta_map[a] for a in key])
        return self._tdisp(c, s, key=key)

    def _crit(self, nu, level):
        """Critical value of the boundary test at `level`: chi2 (known variance) or F(1, nu)
        (quasi-likelihood with dispersion estimated on nu degrees of freedom)."""
        key = (nu, level)
        if key not in self._ccache:
            lv = float(np.clip(2.0 * level, 1e-300, 0.98))
            self._ccache[key] = boundary_threshold(level) if nu is None else float(stats.f.isf(lv, 1, nu))
        return self._ccache[key]

    def _test(self, raw_dev, c, theta_map, level):
        """Dispersion-scaled statistic z and z / critical value for class c (best of the tiers)."""
        ph, nu = self._disp_at(c, theta_map)
        if self.hist_of is None:
            z = raw_dev / ph
            return z, z / self._crit(nu, level), ph, nu
        lv = 0.5 * level
        z1 = raw_dev / ph
        out = (z1, z1 / self._crit(nu, lv), ph, nu)
        h = self.hist_of[c]
        if h is not None:
            z2 = raw_dev / h[0]
            r2 = z2 / self._crit(h[1], lv)
            if r2 > out[1]:
                out = (z2, r2, h[0], h[1])
        return out

    def _pvalue(self, z, nu):
        sf = stats.chi2.sf(max(z, 0.0), 1) if nu is None else stats.f.sf(max(z, 0.0), 1, nu)
        tiers = 2.0 if self.hist_of is not None else 1.0
        return min(1.0, tiers * self.C * 0.5 * float(sf))

    def diagnose(self, design: Design) -> Diagnosis:
        self._setup(design)
        d, C = design, self.C
        level = self.alpha / max(C, 1)
        thr = boundary_threshold(level)
        active: list[int] = []
        L = 0.0
        theta_map: dict[int, float] = {}
        s = d.beta.copy()

        def fit_set(S):
            key = sorted(S)
            th, Lr, _rows, _s = self._fit(key)
            return dict(zip(key, th)), Lr

        for _step in range(self.max_faults):
            if C == 0:
                break
            dl = dphi(s, d.n, d.k)
            W = fisher_w(s, d.n)
            grad = np.asarray(self.R.T @ dl).ravel()
            info = np.asarray(self.R2.T @ W).ravel()
            score = np.where(grad < 0, grad * grad / np.maximum(info, 1e-300), 0.0)
            sd = self._screen_disp(s)
            if self.hist_of is not None:  # screen with the more favourable tier
                sd = np.minimum(sd, self._hist_phi)
            score = score / sd
            if active:
                score[active] = 0.0
            fired = self._fired(s)[0] if self.name_weak else ()
            eligible = score > 0.2 * thr
            if self.binned and len(fired):
                # At a tiny baseline the robust null score can be as small as
                # the number of bad bins, even for a large likelihood gain.
                # Reconsider only repeated excesses separated by a full bin:
                # a single burst can straddle a boundary. Still require the LRT.
                excess = d.kb[fired] > d.nb[fired] * -np.expm1(-s[fired, None])
                first = excess.argmax(axis=1)
                last = d.n_bins - 1 - excess[:, ::-1].argmax(axis=1)
                repeated = fired[excess.any(axis=1) & (last - first > 1)]
                eligible[self.R[repeated].nonzero()[1]] = True
            order = [c for c in np.argsort(-score) if eligible[c] and score[c] > 0]
            if not order:
                break
            # significance uses the dispersion-scaled statistic; the CHOICE among significant
            # candidates is by likelihood (dispersion noise must not rank near-equivalent explanations)
            best = None
            for i, c in enumerate(order):
                if i >= self.top_m and (best is not None or not self.name_weak):
                    break  # look past the shortlist only while everything on it was rejected
                th, Lnew = fit_set(active + [c])
                q = 1.0 - np.exp(-th[c])
                if q < self.q_min and not self._touches(c, fired):
                    continue
                raw = 2.0 * (L - Lnew)
                _z, ratio, _ph, _nu = self._test(raw, c, th, level)
                if ratio < 1.0:
                    continue
                if best is None or raw > best[0]:
                    best = (raw, c, th, Lnew)
            if best is None:
                break
            _raw, c, theta_map, L = best
            active.append(c)
            active, theta_map, L = self._prune(active, theta_map, L, level, fit_set)
            s = self._global_s(sorted(theta_map), [theta_map[a] for a in sorted(theta_map)])

        # final cleanup: enforce q_min after joint refit (a weaker fault stays only if it explains an anomaly)
        changed = True
        while changed and active:
            changed = False
            for a in list(active):
                if 1.0 - np.exp(-theta_map[a]) < self.q_min:
                    rest = [x for x in active if x != a]
                    th, Lr = fit_set(rest) if rest else ({}, 0.0)
                    if self.name_weak:
                        k_ = sorted(th)
                        if self._touches(a, self._fired(self._global_s(k_, [th[x] for x in k_]))[0]):
                            continue  # without it, its evidence would be an unexplained anomaly
                    active, theta_map, L = rest, th, Lr
                    changed = True
                    break
        active = sorted(active)
        s = self._global_s(active, [theta_map[a] for a in active])

        findings = []
        for a in active:
            rest = [x for x in active if x != a]
            _th, L_without = fit_set(rest) if rest else ({}, 0.0)
            dev, _ratio, ph_a, nu_a = self._test(2.0 * (L_without - L), a, theta_map, level)
            pval = self._pvalue(dev, nu_a)
            members = [d.loci[j] for j in self.classes[a]]
            if self.priority is not None:
                members = sorted(members, key=self.priority)
            rows = self.rows_of[a]
            w = self.R[rows, a].toarray().ravel()
            f = Finding(
                loci=members,
                intensity=float(1.0 - np.exp(-theta_map[a])),
                theta=float(theta_map[a]),
                deviance=float(dev),
                p_value=float(pval),
                tests=float((w * d.n[rows]).sum()),
                bad=float((w * d.k[rows]).sum()),
                dispersion=float(ph_a),
            )
            f.weak = f.intensity < self.q_min
            f.alternatives = self._alternatives(a, active, L, fit_set, ph_a, 0.0 if f.weak else self.q_min)
            findings.append(f)
        findings.sort(key=lambda f: -f.deviance)

        unexplained = self._residuals(s)
        return Diagnosis(
            findings=findings,
            unexplained=unexplained,
            blind=[d.loci[j] for j in self.blind_idx],
            threshold=thr,
            dispersion=self.dispersion,
            n_classes=C,
            total_tests=float(d.n.sum()),
            total_bad=float(d.k.sum()),
        )

    def _prune(self, active, theta_map, L, level, fit_set):
        while len(active) > 1:
            worst = None
            for a in active:
                rest = [x for x in active if x != a]
                th, Lr = fit_set(rest)
                _z, ratio, _ph, _nu = self._test(2.0 * (Lr - L), a, theta_map, level)
                if worst is None or ratio < worst[0]:
                    worst = (ratio, a, th, Lr)
            if worst[0] >= 1.0:
                break
            _dev, a, theta_map, L = worst
            active = [x for x in active if x != a]
        return active, theta_map, L

    def _group_disp(self):
        """Per-group temporal Pearson dispersion (own-rate, so excess does not inflate it).

        Returns (phi_g, nu_g) with nu_g = 0 where the variance is treated as known."""
        d = self.d
        if not self.binned:
            return np.full(len(d.n), self.dispersion), np.zeros(len(d.n), dtype=int)
        ph = np.full(len(d.n), 1.0)
        pr = np.clip(d.k / np.maximum(d.n, 1e-300), 1e-12, 1 - 1e-12)
        e = d.nb * pr[:, None]
        v = d.nb * (pr * (1 - pr))[:, None]
        with np.errstate(divide="ignore", invalid="ignore"):
            z = np.where(d.nb > 0, (d.kb - e) / np.sqrt(v), 0.0)
        x = _hac_ss(z, self.hac_lag) if self.hac_lag else (z * z).sum(1)
        Tn = (d.nb > 0).sum(1)
        ok = (Tn >= self.min_bins) & (d.k > 0)
        ph[ok] = x[ok] / (Tn[ok] - 1)
        nu = np.where(ok & (ph > self.dispersion), Tn - 1, 0)
        return np.maximum(self.dispersion, ph), nu

    def _alternatives(self, a, active, L, fit_set, disp=None, q_min=0.0):
        d = self.d
        col = self.R[:, a].toarray().ravel()
        # overlap weight with every other class: sum_g n_g * w_ga * w_gc
        ov = np.asarray(self.R.T @ (col * d.n)).ravel()
        ov[active] = 0.0
        cand = np.argsort(-ov)[: self.max_alt_candidates]
        cand = [c for c in cand if ov[c] > 0]
        lim = 2.0 * np.log(self.alt_ratio)
        out = []
        rest = [x for x in active if x != a]
        for c in cand:
            th, Lsw = fit_set(rest + [c])
            if 1.0 - np.exp(-th[c]) < q_min:
                continue
            delta = 2.0 * (Lsw - L) / (disp if disp is not None else self.dispersion)
            if delta <= lim:
                members = [d.loci[j] for j in self.classes[c]]
                if self.priority is not None:
                    members = sorted(members, key=self.priority)
                out.append((members, float(np.exp(-0.5 * max(delta, -100.0)))))
        return out

    def _touches(self, c, groups) -> bool:
        return len(groups) > 0 and bool(np.isin(self.rows_of[c], groups).any())

    def _fired(self, s):
        """Groups with a significant excess at hazard vector s (Bonferroni over groups), and their deviances."""
        d = self.d
        p = -np.expm1(-s)
        excess = d.k > d.n * p
        if not excess.any():
            return np.zeros(0, dtype=int), np.zeros(len(d.n))
        ph, nu = self._group_disp()
        dev = group_deviance(d.n, d.k, p) / ph
        G = len(d.n)
        level = self.residual_alpha / max(G, 1)
        crit = np.full(G, boundary_threshold(level))
        for v in np.unique(nu[nu > 0]):
            crit[nu == v] = self._crit(int(v), level)
        return np.where(excess & (dev > crit))[0], dev

    def _residuals(self, s):
        d = self.d
        p = -np.expm1(-s)
        idx, dev = self._fired(s)
        out = []
        for g in idx[np.argsort(-dev[idx])]:
            cols = self.d.A.indices[self.d.A.indptr[g]: self.d.A.indptr[g + 1]]
            out.append(
                dict(
                    group=int(g),
                    n=float(d.n[g]),
                    bad=int(d.k[g]),
                    expected=float(d.n[g] * p[g]),
                    deviance=float(dev[g]),
                    cover=[d.loci[j] for j in cols],
                    label=d.labels[g] if d.labels else None,
                )
            )
        return out


def max_null_statistic(design: Design, top_m: int = 5) -> tuple[float, int]:
    """Largest single-class LRT statistic (dispersion 1) and number of classes."""
    eng = Rashomon(dispersion=1.0)
    eng._setup(design)
    if eng.C == 0:
        return 0.0, 0
    s = design.beta
    grad = np.asarray(eng.R.T @ dphi(s, design.n, design.k)).ravel()
    info = np.asarray(eng.R2.T @ fisher_w(s, design.n)).ravel()
    score = np.where(grad < 0, grad * grad / np.maximum(info, 1e-300), 0.0)
    best = 0.0
    for c in np.argsort(-score)[:top_m]:
        if score[c] <= 0:
            continue
        _th, Lr, _r, _s = eng._fit([c])
        best = max(best, -2.0 * Lr)
    return best, eng.C


def history_dispersion(history: Design, min_bins: int = 30) -> dict:
    """Tier-2 null dispersion per locus from a long *healthy* binned design.

    For every locus j: the sandwich ratio of its single-column score across the history
    bins at the healthy model (s = beta), phi_j = T'/(T'-1) sum_t r_jt^2 / sum_t I_jt
    (centred, which also absorbs a small baseline mis-estimate), floored at 1, with
    nu_j = T' - 1 degrees of freedom.  Captures how bursty each locus's healthy noise is
    *including its scale*, which the in-window sandwich cannot see.
    """
    if history.nb is None:
        return {}
    A = sp.csc_matrix(history.csc)
    sb = np.maximum(history.beta, 1e-12)[:, None]
    U = np.asarray(A.T @ dphi(sb, history.nb, history.kb))
    I = np.asarray(A.multiply(A).T @ fisher_w(sb, history.nb))
    It = I.sum(1)
    Tn = (I > 0).sum(1)
    out = {}
    for j in np.where((Tn >= min_bins) & (It > 0))[0]:
        r = U[j] - I[j] * (U[j].sum() / It[j])
        ph = float((r * r).sum() / It[j] * Tn[j] / (Tn[j] - 1))
        out[history.loci[j]] = (max(1.0, ph), int(Tn[j] - 1))
    return out


def default_family(label) -> str:
    """Test family of a group, from its label prefix ('srv:...', 'net:...', 'kubelet:...')."""
    if label is None:
        return "_"
    return str(label).split(":", 1)[0]


def estimate_dispersion(healthy_designs, family_of=default_family, top_m: int = 5) -> dict:
    """Per-family dispersion factors estimated on healthy windows only.

    Different telemetry families have different noise structure (RPC outcomes
    are bursty because of GC pauses and queueing; probes are not), so one
    global factor would either under-correct the bursty family or wash out
    strong-but-sparse evidence from the quiet one.  For each family we restrict
    every healthy design to that family's groups and apply the median-of-max
    LRT calibration of :func:`calibrate_dispersion`.
    """
    fams = sorted({family_of(l) for dsg in healthy_designs for l in dsg.labels})
    out = {}
    for fam in fams:
        sub = []
        for dsg in healthy_designs:
            mask = np.array([family_of(l) == fam for l in dsg.labels], dtype=bool)
            if mask.any():
                sub.append(dsg.restrict_rows(mask))
        out[fam] = calibrate_dispersion(sub, top_m=top_m) if sub else 1.0
    return out


def apply_dispersion(design: Design, phis: dict, family_of=default_family) -> Design:
    """Quasi-likelihood: divide each group's (n, k) by its family's dispersion.

    phi_g(s; n, k) is linear in (n, k), so this is exactly the quasi-binomial
    log-likelihood with group-specific dispersion.
    """
    if not phis:
        return design
    scale = np.array([max(phis.get(family_of(l), 1.0), 1.0) for l in design.labels]) if design.labels \
        else np.ones(len(design.n))
    nb = None if design.nb is None else design.nb / scale[:, None]
    kb = None if design.kb is None else design.kb / scale[:, None]
    return Design(A=design.A, n=design.n / scale, k=design.k / scale, beta=design.beta,
                  loci=design.loci, labels=design.labels, nb=nb, kb=kb)


def calibrate_dispersion(healthy_designs, top_m: int = 5) -> float:
    """Estimate the dispersion factor from *healthy* windows only.

    Under the binomial model the maximum over C classes of the single-class LRT
    has median x_C solving (1 - 0.5*sf_chi2_1(x))^C = 1/2.  Bursty real-world
    noise inflates the statistic; we return phi = max(1, median(observed max) / x_C),
    a robust (median-based) quasi-likelihood correction that needs no fault data.
    """
    vals, Cs = [], []
    for dsg in healthy_designs:
        v, C = max_null_statistic(dsg, top_m=top_m)
        if C > 0:
            vals.append(v)
            Cs.append(C)
    if not vals:
        return 1.0
    C = int(np.median(Cs))
    x_c = float(stats.chi2.isf(2.0 * (1.0 - 0.5 ** (1.0 / C)), 1))
    return float(max(1.0, np.median(vals) / x_c))
