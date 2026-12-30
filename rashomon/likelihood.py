"""Exact binomial likelihood of the multiplicative-survival (noisy-OR) model.

Model.  Locus f has an unknown *intensity* theta_f >= 0; a test that exercises f
is spoiled by f with probability q_f = 1 - exp(-theta_f), independently across
loci.  A group g with cover weights a_g and baseline hazard beta_g therefore has

    P(test good) = exp(-s_g),        s_g = beta_g + a_g . theta.

(For fractional weights this is the standard "exposure" approximation.)

Per-group negative log-likelihood with k_g bad out of n_g:

    phi_g(s) = (n_g - k_g) * s - k_g * log(1 - exp(-s)).

phi_g is convex in s (phi'' = k e^{-s} / (1 - e^{-s})^2 >= 0) and s is affine in
theta, so the total NLL is convex in theta on the feasible orthant.  Unlike the
log-transformed least squares used by Deepview / NetScope, it is defined for
k_g = n_g and k_g = 0 and weights each group by its actual sample size; unlike
NetBouncer's product-form least squares it is convex.
"""

from __future__ import annotations

import numpy as np

S_MIN = 1e-12


def phi(s, n, k):
    s = np.maximum(s, S_MIN)
    # -k*log(1-e^{-s}) with 0*log(.) = 0 for k = 0
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(k > 0, -k * np.log(-np.expm1(-s)), 0.0)
    return (n - k) * s + t


def dphi(s, n, k):
    """d phi / d s = n - k / (1 - e^{-s})."""
    s = np.maximum(s, S_MIN)
    return n - k / (-np.expm1(-s))


def fisher_w(s, n):
    """Expected information per unit s:  n * e^{-s} / (1 - e^{-s})."""
    s = np.maximum(s, S_MIN)
    return n * np.exp(-s) / (-np.expm1(-s))


def obs_w(s, k):
    """Observed second derivative: k e^{-s} / (1 - e^{-s})^2."""
    s = np.maximum(s, S_MIN)
    p = -np.expm1(-s)
    return k * np.exp(-s) / (p * p)


def fit_active(M, b, n, k, theta0=None, max_iter=200, tol=1e-10):
    """Minimise sum_g phi_g(b_g + M_g . theta) over theta >= 0.

    M is a dense (rows x p) matrix restricted to rows touched by the p active
    columns (p is small).  Projected Newton with a Fisher/observed blended
    Hessian and Armijo backtracking.  Returns (theta, objective, s).
    The problem is convex, so the returned point is a global minimiser
    (up to tolerance).
    """
    p = M.shape[1]
    theta = np.zeros(p) if theta0 is None else np.maximum(np.asarray(theta0, float), 0.0)
    s = b + M @ theta
    f = float(phi(s, n, k).sum())
    for _ in range(max_iter):
        g = M.T @ dphi(s, n, k)
        free = (theta > 0) | (g < 0)
        if not free.any():
            break
        pg = np.abs(g[free]).max()
        if pg < 1e-9 * (1.0 + abs(f)) + 1e-12:
            break
        W = 0.5 * fisher_w(s, n) + 0.5 * obs_w(s, k)
        H = (M * W[:, None]).T @ M
        Hf = H[np.ix_(free, free)] + 1e-12 * np.eye(int(free.sum())) * (1.0 + np.trace(H) / max(p, 1))
        try:
            d_free = np.linalg.solve(Hf, g[free])
        except np.linalg.LinAlgError:
            d_free = g[free] / (np.diag(Hf) + 1e-12)
        d = np.zeros(p)
        d[free] = d_free
        if g @ d <= 0:  # not a descent direction (numerical) -> gradient step
            d = np.where(free, g / (np.diag(H) + 1e-12), 0.0)
        t = 1.0
        improved = False
        for _ls in range(60):
            th_new = np.maximum(theta - t * d, 0.0)
            s_new = b + M @ th_new
            f_new = float(phi(s_new, n, k).sum())
            if f_new <= f - 1e-4 * float(g @ (theta - th_new)):
                improved = True
                break
            t *= 0.5
        if not improved:
            break
        gain = f - f_new
        theta, s, f = th_new, s_new, f_new
        if gain < tol * (1.0 + abs(f)):
            break
    return theta, f, s


def group_deviance(n, k, p):
    """Binomial deviance contribution of each group vs. predicted bad-probability p."""
    p = np.clip(p, 1e-300, 1 - 1e-16)
    with np.errstate(divide="ignore", invalid="ignore"):
        t1 = np.where(k > 0, k * np.log(k / (n * p)), 0.0)
        t2 = np.where(n - k > 0, (n - k) * np.log((n - k) / (n * (1 - p))), 0.0)
    return 2.0 * (t1 + t2)
