"""A dispersion correction that any localizer with a likelihood, or with a list of named components, can use.

A `View` groups the trials of a design into clusters (time bins, observers, flows).  For a candidate c the correction is

    kappa_c = max over views of  phi_c(view) * F-quantile(1, clusters - 1) / chi2-quantile(1),

where phi_c is the empirical variance of the candidate's score over the clusters divided by its model variance.  A
likelihood gain is divided by kappa_c.  The test is valid if the clusters of at least one view are independent, because
the largest correction corresponds to the largest of the views' p-values.

* `Clustered`       Rashomon with the correction over several views (the published method has one view, the time bins)
* `flock`           Flock's own search and likelihood
* `confirm`         keeps those components of any localizer's answer whose evidence passes the corrected test
"""

from __future__ import annotations

import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

import numpy as np
import scipy.sparse as sp

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from rashomon.baselines import DEEPVIEW_GRID, deepview  # noqa: E402
from rashomon.infer import Diagnosis, Finding, Rashomon  # noqa: E402
from rashomon.likelihood import dphi, fisher_w  # noqa: E402


class View:
    """Trials as (group, cluster, n, k) entries.  `m` (optional): calibration trials behind each group's baseline, for
    clusterings that cannot see a baseline error because it is the same in all of a group's clusters."""

    def __init__(self, g, c, n, k, G, min_clusters=3, m=None):
        g, c, n, k = (np.asarray(x) for x in (g, c, n, k))
        o = np.argsort(g, kind="stable")
        self.g, self.c, self.n, self.k = g[o], c[o], n[o].astype(float), k[o].astype(float)
        self.start = np.searchsorted(self.g, np.arange(G + 1))
        self.shape, self.min, self.m = (G, int(self.c.max()) + 1 if len(c) else 0), min_clusters, m

    @classmethod
    def time(cls, nb, kb, width=1, **kw):
        """Columns of nb/kb are consecutive bins; `width` of them form one cluster."""
        g, t = np.nonzero(nb)
        key, inv = np.unique(g * (nb.shape[1] + 1) + t // width, return_inverse=True)
        return cls(key // (nb.shape[1] + 1), key % (nb.shape[1] + 1), np.bincount(inv, nb[g, t]), np.bincount(inv, kb[g, t]), len(nb), **kw)

    @classmethod
    def groups(cls, design, column, **kw):
        """All trials of group g belong to cluster column[g] (for example its observer)."""
        ids = {c: i for i, c in enumerate(dict.fromkeys(column))}
        return cls(np.arange(len(design.n)), [ids[c] for c in column], design.n, design.k, len(design.n), **kw)

    def entries(self, rows):
        return np.concatenate([np.arange(self.start[r], self.start[r + 1]) for r in rows]) if len(rows) else np.zeros(0, int)

    def base_error(self, info, n, rows):
        """Variance that the estimated baselines add, relative to the variance of the window itself."""
        if self.m is None:
            return 1.0
        return 1.0 + float((info * n / np.maximum(self.m[rows], 1.0)).sum()) / max(float(info.sum()), 1e-300)

    def dispersion(self, rows, w, s):
        """(phi, clusters - 1) of the candidate with rows `rows` and weights w at the hazards s (one per row)."""
        e = self.entries(rows)
        at = np.repeat(np.arange(len(rows)), self.start[rows + 1] - self.start[rows]) if len(rows) else e
        se = np.maximum(s[at], 1e-12)
        U = np.bincount(self.c[e], w[at] * dphi(se, self.n[e], self.k[e]), self.shape[1])
        i = w[at] ** 2 * fisher_w(se, self.n[e])
        I = np.bincount(self.c[e], i, self.shape[1])
        T, tot = int((I > 0).sum()), float(I.sum())
        if tot <= 0 or T < self.min:
            return None
        r = U - I * (U.sum() / tot)
        n = np.bincount(at, self.n[e], len(rows))
        return float((r * r).sum()) / tot * T / (T - 1) * self.base_error(np.bincount(at, i, len(rows)), n, rows), T - 1

    def screen(self, R, R2, s):
        """`dispersion` for all columns of R at once (without the baseline term); clusters - 1, or 0 if there are too few."""
        se = np.maximum(s[self.g], 1e-12)
        ij = (self.g, self.c)
        U = (R.T @ sp.csr_matrix((dphi(se, self.n, self.k), ij), self.shape)).tocsr()
        I = (R2.T @ sp.csr_matrix((fisher_w(se, self.n), ij), self.shape)).tocsr()
        tot, T = np.asarray(I.sum(1)).ravel(), np.diff(I.indptr)
        a = np.asarray(U.sum(1)).ravel() / np.maximum(tot, 1e-300)
        ss = [np.asarray(x.sum(1)).ravel() for x in (U.multiply(U), U.multiply(I), I.multiply(I))]
        ph = np.maximum(ss[0] - 2 * a * ss[1] + a * a * ss[2], 0) / np.maximum(tot, 1e-300) * T / np.maximum(T - 1, 1)
        ok = (T >= self.min) & (tot > 0)
        if self.m is not None:
            n = np.bincount(self.g, self.n, self.shape[0])
            i = fisher_w(np.maximum(s, 1e-12), n)
            ph = ph * (1.0 + np.asarray(R2.T @ (i * n / np.maximum(self.m, 1.0))).ravel() / np.maximum(np.asarray(R2.T @ i).ravel(), 1e-300))
        return np.where(ok, ph, 1.0), np.where(ok, T - 1, 0)


class Clustered(Rashomon):
    """`views`: groupings of the same trials.  Without a view the outcomes count as independent."""

    def __init__(self, views=(), **kw):
        super().__init__(**kw)
        self.views = list(views)

    def _setup(self, design):
        super()._setup(design)
        self.binned = bool(self.views)
        if design.nb is None:  # the rule for weak components looks at the time bins
            self.name_weak = False

    def _tdisp(self, c, s, key=None):
        if key is not None and (key, c) in self._pcache:
            return self._pcache[(key, c)]
        rows, w = self.rows_of[c], self.w_of[c]
        level = self.alpha / max(self.C, 1)
        best, out = self.dispersion * self._crit(None, level), (self.dispersion, None)
        for v in self.views:
            got = v.dispersion(rows, w, s[rows])
            if got and got[0] > self.dispersion and got[0] * self._crit(got[1], level) > best:
                best, out = got[0] * self._crit(got[1], level), got
        if key is not None:
            self._pcache[(key, c)] = out
        return out

    def _screen_disp(self, s):
        out = np.full(self.C, self.dispersion)
        for v in self.views:
            out = np.maximum(out, v.screen(self.R, self.R2, s)[0])
        return out

    def _group_disp(self):
        """The residual test runs per group; only a view with several clusters inside a group informs it."""
        nb, kb, self.d.nb, self.d.kb = self.d.nb, self.d.kb, None, None
        G = len(self.d.n)
        ph, nu = np.full(G, self.dispersion), np.zeros(G, int)
        p = np.clip(self.d.k / np.maximum(self.d.n, 1e-300), 1e-12, 1 - 1e-12)
        for v in self.views:
            T = np.diff(v.start)
            x = np.bincount(v.g, (v.k - v.n * p[v.g]) ** 2 / (v.n * (p * (1 - p))[v.g]), G)
            new = np.where((T >= v.min) & (self.d.k > 0), x / np.maximum(T - 1, 1), 0)
            nu, ph = np.where(new > ph, T - 1, nu), np.maximum(ph, new)
        self.d.nb, self.d.kb = nb, kb
        return ph, nu


def flock(design, p_bad, rho, width=50, max_faults=30):
    """Flock with each test's own good rate: the authors' beam search (50 sets per stage, stop when a stage does not
    improve on the one before).  Returns the named components, one list per set of inseparable ones."""
    eng = Rashomon()
    eng._setup(design)
    n, k, p0, R = design.n, design.k, -np.expm1(-design.beta), eng.R
    if not eng.C:
        return []
    gain = k * np.log(p_bad / p0) + (n - k) * np.log((1 - p_bad) / (1 - p0))
    prior = np.log(rho / (1 - rho))
    stage, best = {frozenset(): (0.0, np.zeros(len(n), bool))}, (0.0, frozenset())
    for _ in range(max_faults):
        sets = list(stage)
        left = np.stack([np.where(stage[h][1], 0.0, gain) for h in sets], 1)
        val = np.asarray(R.T @ left) + prior + np.array([stage[h][0] for h in sets])
        for i, h in enumerate(sets):
            val[list(h), i] = -np.inf
        new = {}
        for x in np.argsort(-val, axis=None):
            j, i = divmod(int(x), len(sets))
            if len(new) == width or val[j, i] == -np.inf:
                break
            h = sets[i] | {j}
            if h not in new:
                cov = stage[sets[i]][1].copy()
                cov[eng.rows_of[j]] = True
                new[h] = (val[j, i], cov)
        if not new or max(v for v, _ in new.values()) <= best[0]:
            break
        h = max(new, key=lambda h: new[h][0])
        best, stage = (new[h][0], h), new
    return [[design.loci[x] for x in eng.classes[j]] for j in sorted(best[1])]


def vote007(design, threshold):
    """007: every bad outcome gives each of the h components on its path 1/h of a vote.  The component with the most
    votes is named and the outcomes it explains leave, as long as it holds more than `threshold` of all votes."""
    A, k = design.csc, design.k.copy()
    h, total, out = np.maximum(np.asarray((A != 0).sum(1)).ravel(), 1), k.sum(), []
    while k.sum() > 0:
        v = np.asarray((A != 0).T @ (k / h)).ravel()
        j = int(np.argmax(v))
        if v[j] <= threshold * total or len(out) == 30:
            break
        out.append([design.loci[j]])
        k[A.indices[A.indptr[j]:A.indptr[j + 1]]] = 0
    return out


GRID = {
    "Flock": [(p, r) for p in (0.03, 0.1, 0.3) for r in (1e-12, 1e-9, 1e-6, 1e-4, 1e-2)],
    "Deepview": [(q,) for q in DEEPVIEW_GRID],
    "007": [(t,) for t in (0.003, 0.01, 0.03, 0.1, 0.2, 0.3, 0.5)],
}


def answers(design, views, tag="corrected", grid=GRID, q_min=0.01):
    """(system, parameters, variant) -> named sets.  Every system once as it is and once with the correction `views`;
    `views` may be a dict of several corrections to compare."""
    out = {}
    sets = views if isinstance(views, dict) else {tag: views}
    base = {("Flock", g): flock(design, *g) for g in grid["Flock"]}
    if grid["Deepview"]:
        base |= {("Deepview", (q,)): [[x] for x in sorted(names)] for q, names in (deepview(None, design)[1] if len(design.n) else []) if (q,) in grid["Deepview"]}
    base |= {("007", g): vote007(design, *g) for g in grid["007"]}
    for (name, g), said in base.items():
        out[name, g, "alone"] = said
        for t, vs in sets.items():
            out[name, g, t] = confirm(design, vs, [x for f in said for x in f])
    for t, vs in {"alone": [], **sets}.items():
        out["Rashomon", (), t] = [f.loci for f in Clustered(vs, max_faults=30, q_min=q_min).diagnose(design).findings]
    return out


def confirm(design, views, names, alpha=0.01, q_min=0.0):
    """Keep the named components that pass the corrected drop-one test, given the others.  Works on any answer.

    Nothing is kept unless one of them also passes the test on its own against the healthy state.  A healthy window
    then gets a name only if one of the C single tests fails at alpha / C, however the localizer made its choice."""
    eng = Clustered(views, alpha=alpha)
    eng._setup(design)
    where = {design.loci[j]: c for c, js in enumerate(eng.classes) for j in js}
    H, level = list(dict.fromkeys(where[x] for x in names if x in where)), alpha / max(eng.C, 1)

    def fit(S):
        th, L, _, _ = eng._fit(S)
        return dict(zip(sorted(S), th)), L

    while H:
        th, L = fit(H)
        worst = None
        for c in H:
            L0 = fit([x for x in H if x != c])[1] if len(H) > 1 else 0.0
            ratio = eng._test(2 * (L0 - L), c, th, level)[1] if 1 - np.exp(-th[c]) > q_min else 0.0
            if worst is None or ratio < worst[0]:
                worst = (ratio, c)
        if worst[0] >= 1:
            break
        H.remove(worst[1])
    if H and all(eng._test(-2 * eng._fit([c])[1], c, dict(zip([c], eng._fit([c])[0])), level)[1] < 1 for c in H):
        return []
    return [[design.loci[x] for x in eng.classes[c]] for c in H]


def as_diagnosis(design, views, names):
    """Any localizer's answer as a Rashomon diagnosis (joint fit of the named components), so later steps can use it."""
    eng = Clustered(views)
    eng._setup(design)
    where = {design.loci[j]: c for c, js in enumerate(eng.classes) for j in js}
    H = list(dict.fromkeys(where[x] for x in names if x in where))
    out = []
    if H:
        th, L, _, _ = eng._fit(H)
        th = dict(zip(sorted(H), th))
        for c in H:
            L0 = eng._fit([x for x in H if x != c])[1] if len(H) > 1 else 0.0
            z, _, ph, nu = eng._test(2 * (L0 - L), c, th, eng.alpha / eng.C)
            r = eng.rows_of[c]
            out.append(Finding(loci=[design.loci[x] for x in eng.classes[c]], intensity=float(1 - np.exp(-th[c])), theta=float(th[c]), deviance=float(z),
                               p_value=eng._pvalue(z, nu), tests=float(design.n[r].sum()), bad=float(design.k[r].sum()), dispersion=float(ph)))
    out.sort(key=lambda f: -f.deviance)
    return Diagnosis(out, [], [], 0.0, 1.0, eng.C, float(design.n.sum()), float(design.k.sum()))


def attribute(named, touches, visible):
    """The fewest entities that touch every named component; among equals, those with the largest share of their visible
    components named.  `touches(component)` gives its entities (a call has two ends).  One rule for every localizer.

    `named` is a list of sets of components that no evidence separates; one member is enough."""
    named = [set(f) for f in named]
    if not named:
        return []
    size, hit = Counter(e for x in visible for e in touches(x)), Counter(e for f in named for x in f for e in touches(x))
    ends = [{e for x in f for e in touches(x)} for f in named]
    share = lambda E: sum(hit[e] / max(size[e], 1) for e in E) / len(E)
    pool = sorted(hit, key=lambda e: (-sum(e in x for x in ends), -share([e]), e))[:12]
    for r in range(1, 4):
        ok = [E for E in combinations(pool, r) if all(x & set(E) for x in ends)]
        if ok:
            return list(max(ok, key=lambda E: (round(share(E), 9), tuple(-pool.index(e) for e in E))))
    out, left = [], ends
    while left:  # more than three: greedy
        e = max(pool + sorted(set().union(*left)), key=lambda e: (sum(e in x for x in left), share([e])))
        out.append(e)
        left = [x for x in left if e not in x]
    return out


def p_values(design, views):
    """One-sided p-value of every single component against the healthy state (before Bonferroni), and its class members."""
    eng = Clustered(views)
    eng._setup(design)
    out = []
    from scipy import stats

    for c in range(eng.C):
        th, L, _, _ = eng._fit([c])
        z, ph = -2 * L, []
        s = eng._global_s([c], th)
        ph = [(1.0, None)] + [g for v in views if (g := v.dispersion(eng.rows_of[c], eng.w_of[c], s[eng.rows_of[c]]))]
        out.append(max(0.5 * (stats.chi2.sf(z / max(f, 1), 1) if nu is None else stats.f.sf(z / max(f, 1), 1, nu)) if z > 0 else 1.0 for f, nu in ph))
    return np.array(out), [[design.loci[j] for j in js] for js in eng.classes]
