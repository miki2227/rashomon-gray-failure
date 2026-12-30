"""Baseline detectors, re-implemented from their papers / documentation.

Each detector returns one of
  ("fixed",  set_of_flagged)                  -- production configuration
  ("scores", {entity: score})                 -- thresholded post hoc (equal-FPR)
  ("grid",   [(knob, set_of_flagged), ...])   -- ordered least -> most sensitive
and declares its output level: "instance" (blames instances) or "locus".

Instance-level (what operators run today)
  k8s_probe      kubelet liveness: unhealthy after failureThreshold=3 consecutive failures
  lb_health      LB health check of frontends: unhealthy after 2 consecutive failures
  server_metrics per-instance server-side error / latency alarm (LRT vs. baseline)
  envoy_outlier  Envoy outlier detection per caller sidecar: consecutive_5xx=5 and
                 success-rate ejection (mean - 1.9 sd, request_volume=100,
                 interval 10 s; minimum_hosts lowered from 5 to 3 so it can run
                 on our 3-replica clusters)
  peer_outlier   pooled client-side bad-rate of a replica vs. its peers
                 (AWS "outlier detection" / Envoy success-rate idea, tunable)
  panorama       Panorama's bounded-look-back majority decision (OSDI'18 s3.6)
                 over per-second observations from in-band observers
Locus-level (fault localization from the same evidence graph as Rashomon)
  vote007        007 (NSDI'18): every bad test votes 1/|cover| for each locus
  deepview       Deepview (NSDI'18): NN-Lasso on log survival ratios (CV lambda),
                 least-squares refit, z-score vs. grand mean, Benjamini-Hochberg
  flock          Flock: binary locus states, fixed p_bad, greedy MLE with prior rho
"""

from __future__ import annotations

import numpy as np
from scipy import stats
from scipy.optimize import nnls

from .likelihood import group_deviance
from .sim.engine import PROBE_KUBELET, PROBE_LB
from .sim.observe import _derived, _tau
from .sim.topology import ZONES

# ------------------------------------------------------------------ helpers


def max_run(x: np.ndarray) -> int:
    if not x.any():
        return 0
    d = np.diff(np.concatenate([[0], x.astype(int), [0]]))
    starts, ends = np.where(d == 1)[0], np.where(d == -1)[0]
    return int((ends - starts).max())


def one_sided_lrt(k, n, p0):
    """Binomial LRT statistic for rate > p0 (0 if k <= n p0)."""
    k, n, p0 = np.asarray(k, float), np.asarray(n, float), np.asarray(p0, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        dev = group_deviance(n, k, np.clip(p0, 1e-9, 1 - 1e-9))
    return np.where((k > n * p0) & (n > 0), dev, 0.0)


def _caller_code(T, s):
    caller = s["caller"].astype(int)
    return np.where(caller >= 0, caller, T.n_inst + s["lb_z"].astype(int))  # LB z acts as sidecar


# --------------------------------------------------------- instance level


def k8s_probe(sc, threshold: int = 3):
    T, pr = sc.topo, sc.test.probes
    flagged = set()
    m = pr["kind"] == PROBE_KUBELET
    for i in range(T.n_inst):
        mi = m & (pr["dst"] == i)
        order = np.argsort(pr["t"][mi])
        if max_run(~pr["ok"][mi][order].astype(bool)) >= threshold:
            flagged.add(T.inst_names[i])
    return "fixed", flagged


def lb_health(sc, threshold: int = 2):
    T, pr = sc.topo, sc.test.probes
    flagged = set()
    m = pr["kind"] == PROBE_LB
    for z in range(len(ZONES)):
        for i in T.svc_replicas["frontend"]:
            mi = m & (pr["dst"] == i) & (pr["src"] == z)
            order = np.argsort(pr["t"][mi])
            if max_run(~pr["ok"][mi][order].astype(bool)) >= threshold:
                flagged.add(T.inst_names[i])
    return "fixed", flagged


def _server_reported(sc, tel):
    s = tel.spans
    cache = getattr(sc, "_srv_tau", None)
    if cache is None:
        h = sc.history.window(0.0, sc.cal_s).spans
        dur = h["t_self"] + h["t_child"]
        ok = ~h["cli_fail"] & ~h["hung"] & ~h["refused"] & ~h["srv_err"] & ~h["child_fail"]
        tau = {e: _tau(dur[ok & (h["ep"] == e)]) for e in range(len(sc.topo.ep_list))}
        done = ~h["cli_fail"] & ~h["hung"]
        bad_h = (h["srv_err"] | h["refused"] | h["child_fail"] |
                 (dur > np.array([tau[e] for e in h["ep"].astype(int)]))) & done
        p0 = {e: (bad_h[done & (h["ep"] == e)].sum() + 0.5) / ((done & (h["ep"] == e)).sum() + 1.0)
              for e in range(len(sc.topo.ep_list))}
        cache = (tau, p0)
        sc._srv_tau = cache
    tau, p0 = cache
    dur = s["t_self"] + s["t_child"]
    done = ~s["cli_fail"] & ~s["hung"]
    ep = s["ep"].astype(int)
    bad = (s["srv_err"] | s["refused"] | s["child_fail"] |
           (dur > np.array([tau[e] for e in ep]) if len(ep) else np.zeros(0, bool))) & done
    return done, bad, p0


def server_metrics(sc):
    """Per-instance alarm on the server's *own* metrics (completed requests only)."""
    T, s = sc.topo, sc.test.spans
    done, bad, p0 = _server_reported(sc, sc.test)
    callee, ep = s["callee"].astype(int), s["ep"].astype(int)
    scores = {}
    for i in range(T.n_inst):
        best = 0.0
        for e in np.unique(ep[callee == i]):
            m = done & (callee == i) & (ep == e)
            best = max(best, float(one_sided_lrt(bad[m].sum(), m.sum(), p0[e])))
        scores[T.inst_names[i]] = best
    return "scores", scores


def envoy_outlier(sc, consecutive_5xx: int = 5, sr_factor: float = 1.9, request_volume: int = 100,
                  min_hosts: int = 3, interval: float = 10.0):
    T, s = sc.topo, sc.test.spans
    err = s["client_err"] & ~s["cli_fail"]  # locally-originated overflow does not count
    cc = _caller_code(T, s)
    callee = s["callee"].astype(int)
    t = s["t"]
    flagged = set()
    order = np.lexsort((t, callee, cc))
    cc_o, ca_o, er_o = cc[order], callee[order], err[order]
    keys = cc_o * T.n_inst + ca_o
    bounds = np.flatnonzero(np.diff(keys)) + 1
    for seg_e, seg_c in zip(np.split(er_o, bounds), np.split(ca_o, bounds)):
        if len(seg_e) and max_run(seg_e) >= consecutive_5xx:
            flagged.add(T.inst_names[seg_c[0]])
    svc = T.inst_svc[callee]
    for c in np.unique(cc):
        for sv in np.unique(svc[cc == c]):
            for a in np.arange(sc.test.t0, sc.test.t1, interval):
                m = (cc == c) & (svc == sv) & (t >= a) & (t < a + interval)
                if not m.any():
                    continue
                hosts, cnt = np.unique(callee[m], return_counts=True)
                ok = cnt >= request_volume
                if ok.sum() < min_hosts:
                    continue
                srs = np.array([1.0 - err[m & (callee == h)].mean() for h in hosts[ok]])
                thr = srs.mean() - sr_factor * srs.std()
                for h, sr in zip(hosts[ok], srs):
                    if sr < thr:
                        flagged.add(T.inst_names[h])
    return "fixed", flagged


def peer_outlier(sc):
    T, s = sc.topo, sc.test.spans
    d = _derived(T, s, sc.cal)
    bad = (d["m_bad"] & ~s["cli_fail"]).astype(float)
    callee = s["callee"].astype(int)
    scores = {}
    for sv, reps in T.svc_replicas.items():
        for i in reps:
            mi = callee == i
            mo = np.isin(callee, reps) & ~mi
            if mi.sum() == 0 or mo.sum() == 0:
                scores[T.inst_names[i]] = 0.0
                continue
            p_other = (bad[mo].sum() + 0.5) / (mo.sum() + 1.0)
            scores[T.inst_names[i]] = float(one_sided_lrt(bad[mi].sum(), mi.sum(), p_other))
    return "scores", scores


PANORAMA_GRID = [0.5, 0.3, 0.2, 0.1, 0.05, 0.02, 0.01]


def _panorama_verdicts(T, s, bad, t0, h, bucket=1.0, lookback_after_change=3):
    observer = np.where(s["caller"] >= 0, s["caller"], T.n_inst + s["ext_g"]).astype(int)
    subj, ctx = s["callee"].astype(int), s["ep"].astype(int)
    b = ((s["t"] - t0) // bucket).astype(int)
    key = ((subj * 64 + ctx) * 64 + observer) * 4096 + b
    uk, inv = np.unique(key, return_inverse=True)
    n = np.bincount(inv)
    k = np.bincount(inv, weights=bad.astype(float))
    unhealthy_obs = (k / n) > h
    sk = uk // 4096
    flagged = set()
    # per (subject, context): observers' summaries
    for sc_key in np.unique(sk // 64):
        rows = np.where(sk // 64 == sc_key)[0]
        votes, total = 0, 0
        for o in np.unique(sk[rows] % 64):
            r = rows[(sk[rows] % 64) == o]  # time-ordered (unique keys sort by bucket)
            st = unhealthy_obs[r][::-1]  # latest first
            inspected, changed_at = [], None
            for idx, u in enumerate(st):
                if inspected and u != inspected[-1] and changed_at is None:
                    changed_at = idx
                if changed_at is not None and idx - changed_at >= lookback_after_change:
                    break
                inspected.append(u)
            inspected = np.array(inspected)
            healthy_frac = (~inspected).mean()
            verdict_unhealthy = bool(inspected[0]) or not (healthy_frac > 0.5)
            votes += verdict_unhealthy
            total += 1
        if total and votes > total / 2:
            flagged.add(T.inst_names[int(sc_key // 64)])
    return flagged


def panorama(sc, grid=PANORAMA_GRID):
    T, s = sc.topo, sc.test.spans
    d = _derived(T, s, sc.cal)
    bad = d["m_bad"]
    return "grid", [(h, _panorama_verdicts(T, s, bad, sc.test.t0, h)) for h in grid]


# ------------------------------------------------------------ locus level


def vote007(sc, design):
    A = design.csc
    size = np.asarray(design.A.sum(axis=1)).ravel()
    w = np.where(size > 0, design.k / np.maximum(size, 1e-12), 0.0)
    votes = np.asarray(A.T @ w).ravel()
    return "scores", {design.loci[j]: float(votes[j]) for j in range(len(design.loci))}


DEEPVIEW_GRID = [1e-6, 1e-5, 1e-4, 1e-3, 1e-2, 0.05]


def deepview(sc, design, grid=DEEPVIEW_GRID, seed=0):
    from sklearn.linear_model import Lasso, LassoCV

    keep = design.n > 0
    A = design.A[keep]
    n, k, beta = design.n[keep], design.k[keep], design.beta[keep]
    # Deepview eq. (3): y_i = log((n_i - e_i)/n_i), here as excess hazard over the calibrated baseline
    y = -np.log(np.maximum(n - k, 0.5) / n) - beta
    cols = np.where(np.asarray(A.sum(axis=0)).ravel() > 0)[0]
    X = A[:, cols].toarray()
    try:
        cv = LassoCV(positive=True, fit_intercept=False, cv=5, alphas=30, random_state=seed, max_iter=5000)
        cv.fit(X, y)
        coef = cv.coef_
    except Exception:
        coef = Lasso(alpha=1e-4, positive=True, fit_intercept=False, max_iter=5000).fit(X, y).coef_
    nz = np.where(coef > 0)[0]
    est = np.zeros(len(cols))
    if len(nz):
        x, _ = nnls(X[:, nz], y)
        est[nz] = x
    mu, sd = est.mean(), est.std() + 1e-12
    z = (est - mu) / sd
    p = stats.norm.sf(z)
    out = []
    order = np.argsort(p)
    m = len(p)
    for q in grid:
        # Benjamini-Hochberg
        ranks = np.arange(1, m + 1)
        passed = p[order] <= q * ranks / m
        kmax = np.max(np.where(passed)[0]) + 1 if passed.any() else 0
        sel = order[:kmax]
        out.append((q, {design.loci[cols[j]] for j in sel if est[j] > 0}))
    return "grid", out


FLOCK_GRID = [1e-12, 1e-9, 1e-7, 1e-5, 1e-4, 1e-3, 1e-2]


def flock(sc, design, p_bad: float = 0.1, grid=FLOCK_GRID, max_faults: int = 8):
    A = design.csc
    n, k = design.n, design.k
    p0 = -np.expm1(-design.beta)
    gain_bad = k * np.log(p_bad / p0) + (n - k) * np.log((1 - p_bad) / (1 - p0))
    out = []
    for rho in grid:
        prior = np.log(rho / (1 - rho))
        covered = np.zeros(len(n), bool)
        H = []
        for _ in range(max_faults):
            g = np.where(covered, 0.0, gain_bad)
            gains = np.asarray(A.T @ g).ravel() if A.nnz else np.zeros(len(design.loci))
            # binary covers: fractional weights treated as membership
            gains[H] = -np.inf
            j = int(np.argmax(gains))
            if gains[j] + prior <= 0:
                break
            H.append(j)
            covered |= np.asarray((A[:, j] != 0).toarray()).ravel()
        out.append((rho, {design.loci[j] for j in H}))
    return "grid", out
