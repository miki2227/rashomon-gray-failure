"""The transferable correction (experiments/measured/clustered.py) and the evidence built from public traces."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "experiments/measured")]
from clustered import Clustered, View, attribute, confirm, flock, p_values, vote007  # noqa: E402
from rashomon import Evidence, Rashomon  # noqa: E402
import rca_extract as X  # noqa: E402

B = -np.log1p(-0.01)


def world(rng, bad=None, observers=12, targets=4, T=30, n=20, burst=None):
    """Every observer calls every target; `bad` = (component, rate); burst = (observer, rate) for the whole window."""
    loci = [f"o{o}" for o in range(observers)] + [f"t{t}" for t in range(targets)]
    ev = Evidence(loci, n_bins=T)
    for o in range(observers):
        for t in range(targets):
            p = 0.01
            if bad and bad[0] in (f"o{o}", f"t{t}"):
                p = bad[1]
            if burst and burst[0] == f"o{o}>t{t}":
                p = burst[1]
            k = rng.binomial(n, p, T)
            ev.add([f"o{o}", f"t{t}"], n * T, k.sum(), B, label=(f"o{o}", f"t{t}"), nb=np.full(T, n), kb=k)
    d = ev.build()
    return d, [View.time(d.nb, d.kb, 1, min_clusters=8), View.time(d.nb, d.kb, 5, min_clusters=6)], View.groups(d, [l[0] for l in d.labels])


def test_time_view_is_the_published_dispersion():
    d, (fine, _), _ = world(np.random.default_rng(1), bad=("t1", 0.05))
    a, b = Rashomon(), Clustered([fine])
    a._setup(d), b._setup(d)
    s = d.beta * 1.5
    for c in range(a.C):
        x, y = a._tdisp(c, s), b._tdisp(c, s)
        assert x[0] == pytest.approx(y[0]) and x[1] == y[1]
    assert np.allclose(a._screen_disp(s), b._screen_disp(s))


def test_coarser_bins_are_sums():
    d, (fine, coarse), _ = world(np.random.default_rng(2))
    assert coarse.n.sum() == fine.n.sum() == d.n.sum() and coarse.k.sum() == d.k.sum()
    assert (np.diff(coarse.start) == 6).all()


def test_one_persistent_path_does_not_convict_the_target():
    """One observer's trouble with one target lasts for the whole window: time bins see it as solid evidence."""
    d, time, obs = world(np.random.default_rng(3), burst=("o3>t2", 0.4))
    eng = lambda v: p_values(d, v)[0][d.loci.index("t2")]
    assert eng(time) < 1e-4 and eng([*time, obs]) > 1e-3
    assert confirm(d, [*time, obs], ["t2"]) == []


def test_a_real_fault_survives_the_correction():
    d, time, obs = world(np.random.default_rng(4), bad=("t2", 0.1))
    assert flock(d, 0.1, 1e-6) == [["t2"]]
    assert confirm(d, [*time, obs], ["t2", "o5"]) == [["t2"]]
    assert [f.loci for f in Clustered([*time, obs]).diagnose(d).findings] == [["t2"]]
    assert vote007(d, 0.3)[0] == ["t2"]


def test_healthy_window_needs_one_failed_single_test():
    rng = np.random.default_rng(5)
    for _ in range(20):
        d, time, obs = world(rng)
        if p_values(d, [*time, obs])[0].min() * len(d.loci) > 0.01:
            assert confirm(d, [*time, obs], d.loci) == []


def test_baseline_error_adds_variance():
    d, _, _ = world(np.random.default_rng(6))
    plain, known = View.time(d.nb, d.kb, 1), View.time(d.nb, d.kb, 1, m=np.full(len(d.n), 600.0))
    r, w, s = np.arange(4), np.ones(4), d.beta[:4]
    assert known.dispersion(r, w, s)[0] == pytest.approx(2 * plain.dispersion(r, w, s)[0])  # 600 trials in the window, too


def test_attribute_picks_the_fewest_owners():
    touches = lambda x: x.split("->") if "->" in x else [x.split("/")[0]]
    seen = ["a->s", "b->s", "s/op", "s", "a", "a->x", "a->y", "x", "y", "b"]
    assert attribute([["a->s"], ["b->s"], ["s/op"]], touches, seen) == ["s"]
    assert attribute([["a->s"]], touches, [*seen, "a->z"]) == ["s"]  # a larger share of s's components is named
    assert sorted(attribute([["x"], ["a->s"], ["b->s"]], touches, seen)) == ["s", "x"]
    assert attribute([], touches, seen) == []


def test_trace_trials():
    """frontend waits 100 us on the cart call; the callee's span covers 60; a new operation and a lost span are noticed."""
    rows, t = [], 0
    for i in range(60):
        t, tr = i * 10**6, f"t{i}"
        late = i >= 40
        rows += [(tr, "a", None, "frontend", "frontend", t, 200), (tr, "b", "a", "frontend", "hipstershop.CartService/GetCart", t + 10, 100)]
        if i != 59:
            rows.append((tr, "c", "b", "cartservice", "/hipstershop.CartService/GetCart", t + 20, 60))
        if late:
            rows.append((tr, "d", "c", "cartservice", "sendError", t + 30, 5))
    df = pd.DataFrame(rows, columns=["traceID", "spanID", "parentSpanID", "serviceName", "operationName", "startTime", "duration"])
    df["statusCode"], df["op"] = np.nan, df.operationName
    names, gid, val, bad, _ = X.trials(df, 0, 40)
    at = lambda n: gid == names.index(n)
    call = "call|frontend|cartservice|CartService/GetCart"
    assert sorted(set(val[at(call)])) == [40, X.NEVER] and (val[at(call)] == X.NEVER).sum() == 1
    assert set(val[at("work|frontend||frontend")]) == {100}
    # the last new operation lost its parent span and counts as a request of its own
    assert bad[at("path|cartservice||")].sum() == 20 and bad[at("path|frontend||")].sum() == 0


def test_overlapping_children_count_once():
    df = pd.DataFrame([("t", "p", None, 0, 100), ("t", "x", "p", 10, 50), ("t", "y", "p", 30, 50), ("t", "z", "p", 90, 50)],
                      columns=["traceID", "spanID", "parentSpanID", "startTime", "duration"])
    assert X.children(df)[1][0] == 80  # 10-80 and 90-100


def test_holm():
    from study import holm

    assert np.allclose(holm([0.01, 0.04, 0.03]), [0.03, 0.06, 0.06])
