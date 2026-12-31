import numpy as np
import pytest
from scipy import stats

from rashomon import Evidence, Rashomon
from rashomon.identify import (
    ambiguity_classes,
    disjunct_violations,
    plan_probes,
    sparsest_explanations,
)
from rashomon.infer import boundary_threshold
from rashomon.likelihood import dphi, fit_active, phi


def test_phi_gradient_and_convexity():
    rng = np.random.default_rng(0)
    for _ in range(50):
        n = rng.integers(1, 1000)
        k = rng.integers(0, n + 1)
        s = rng.uniform(1e-4, 3.0)
        h = 1e-6 * max(s, 1e-3)
        num = (phi(s + h, n, k) - phi(s - h, n, k)) / (2 * h)
        assert np.isclose(num, dphi(s, n, k), rtol=1e-4, atol=1e-6)
        # convexity via midpoint inequality
        s2 = rng.uniform(1e-4, 3.0)
        assert phi(0.5 * (s + s2), n, k) <= 0.5 * (phi(s, n, k) + phi(s2, n, k)) + 1e-9


def test_fit_active_recovers_intensity():
    rng = np.random.default_rng(1)
    # two loci, three groups: {0}, {1}, {0,1}
    M = np.array([[1, 0], [0, 1], [1, 1]], float)
    theta_true = np.array([0.05, 0.2])
    b = np.full(3, 0.001)
    n = np.full(3, 200000.0)
    p_bad = 1 - np.exp(-(b + M @ theta_true))
    k = rng.binomial(n.astype(int), p_bad).astype(float)
    th, _f, _s = fit_active(M, b, n, k)
    assert np.allclose(th, theta_true, rtol=0.05)


def _bipartite_evidence(rng, fault=None, q=0.1, n_per=400, eps=0.002):
    """Observers u0..u4 each call targets v0..v4 over their own path; loci:
    u*.cli (observer side), v*.srv (target side), net:u*-v* (pairwise path)."""
    U, V = 5, 5
    loci = [f"u{i}.cli" for i in range(U)] + [f"v{j}.srv" for j in range(V)] + [
        f"net:u{i}-v{j}" for i in range(U) for j in range(V)
    ]
    ev = Evidence(loci)
    beta = -np.log(1 - eps)
    for i in range(U):
        for j in range(V):
            cover = [f"u{i}.cli", f"v{j}.srv", f"net:u{i}-v{j}"]
            p = 1 - (1 - eps) * (1 - (q if fault in cover else 0.0))
            k = rng.binomial(n_per, p)
            ev.add(cover, n_per, k, beta)
    return ev.build()


@pytest.mark.parametrize("fault", ["u2.cli", "v3.srv", "net:u1-v4"])
def test_observer_target_path_disambiguation(fault):
    rng = np.random.default_rng(hash(fault) % 2**32)
    hits = 0
    for t in range(10):
        dsg = _bipartite_evidence(rng, fault=fault, q=0.15)
        diag = Rashomon(alpha=0.01).diagnose(dsg)
        if [f.primary for f in diag.findings] == [fault]:
            hits += 1
    assert hits >= 9


def test_false_alarm_rate_is_calibrated():
    rng = np.random.default_rng(7)
    alarms = 0
    trials = 300
    for _ in range(trials):
        dsg = _bipartite_evidence(rng, fault=None)
        diag = Rashomon(alpha=0.05).diagnose(dsg)
        alarms += bool(diag.findings)
    # family-wise level 0.05 (Bonferroni => conservative)
    assert alarms / trials <= 0.08


def test_single_lrt_null_distribution():
    """LRT for one boundary parameter ~ 0.5 chi2_0 + 0.5 chi2_1."""
    rng = np.random.default_rng(3)
    devs = []
    for _ in range(2000):
        ev = Evidence(["a"])
        # expected count 200: asymptotic regime (small counts are conservative: more mass at 0)
        ev.add(["a"], 20000, rng.binomial(20000, 0.01), -np.log(0.99))
        dsg = ev.build()
        eng = Rashomon()
        eng._setup(dsg)
        _th, Lr, _r, _s = eng._fit([0])
        devs.append(-2 * Lr)
    devs = np.array(devs)
    assert abs((devs < 1e-6).mean() - 0.5) < 0.06  # half mass at zero (up to discreteness)
    c = boundary_threshold(0.05)
    assert abs((devs > c).mean() - 0.05) < 0.02


def test_two_simultaneous_faults():
    rng = np.random.default_rng(11)
    ok = 0
    for t in range(10):
        U, V = 6, 6
        loci = [f"u{i}.cli" for i in range(U)] + [f"v{j}.srv" for j in range(V)]
        ev = Evidence(loci)
        eps = 0.001
        faults = {"u1.cli": 0.08, "v4.srv": 0.2}
        for i in range(U):
            for j in range(V):
                cover = [f"u{i}.cli", f"v{j}.srv"]
                surv = (1 - eps) * np.prod([1 - faults.get(c, 0.0) for c in cover])
                ev.add(cover, 500, rng.binomial(500, 1 - surv), -np.log(1 - eps))
        diag = Rashomon().diagnose(ev.build())
        got = {f.primary: f.intensity for f in diag.findings}
        if set(got) == set(faults) and all(abs(got[f] - q) < 0.04 for f, q in faults.items()):
            ok += 1
    assert ok >= 9


def test_identifiability_tools():
    loci = ["a", "b", "c", "d"]
    ev = Evidence(loci)
    ev.add(["a", "b"], 10, 0, 0.001)  # a and b always together -> ambiguous
    ev.add(["c"], 10, 0, 0.001)
    ev.add(["c", "a", "b"], 10, 0, 0.001)
    dsg = ev.build()
    amb, blind = ambiguity_classes(dsg)
    assert sorted(map(sorted, amb)) == [["a", "b"]]
    assert blind == ["d"]
    # identical columns a, b violate 1-disjunctness; c is not contained in a/b nor vice versa
    viol = {(f, t[0]) for f, t in disjunct_violations(dsg, k=1)}
    assert viol == {(0, 1), (1, 0)}
    sols = sparsest_explanations(dsg, {"c": 0.1})
    assert len(sols) == 1
    # a probe exercising only a splits {a, b}; a probe on d makes d visible
    chosen, remaining, still_blind = plan_probes(dsg, {"pa": ["a"], "pd": ["d"], "useless": ["c"]})
    assert set(chosen) == {"pa", "pd"} and remaining == [] and still_blind == []


def test_sparsest_detects_union_ambiguity():
    # host column = union of two instance columns -> {i1, i2} explained by {host} (sparser)
    loci = ["i1", "i2", "host"]
    ev = Evidence(loci)
    ev.add(["i1", "host"], 10, 0, 0.001)
    ev.add(["i2", "host"], 10, 0, 0.001)
    dsg = ev.build()
    sols = sparsest_explanations(dsg, {"i1": 0.1, "i2": 0.1})
    assert sols == [frozenset({frozenset({"host"})})]


# ---------------------------------------------------------------- dependent (bursty) outcomes
def _binned_design(rng, loci, groups, T, bursts=(), faults=None, beta=0.002):
    """groups: list of (cover, n_per_bin). bursts: (group, bin, k_extra). faults: locus -> q (persistent)."""
    faults = faults or {}
    ev = Evidence(loci, n_bins=T)
    for g, (cover, npb) in enumerate(groups):
        nb = rng.poisson(npb, T).astype(float)
        q = 1.0 - np.exp(-beta) * np.prod([1.0 - faults.get(c, 0.0) for c in cover])
        kb = rng.binomial(nb.astype(int), q).astype(float)
        for gg, t, extra in bursts:
            if gg == g:
                kb[t] = min(nb[t], kb[t] + extra)
        ev.add(cover, nb.sum(), kb.sum(), beta, f"g{g}", nb=nb, kb=kb)
    return ev.build()


def _star(m=6):
    loci = [f"x{i}" for i in range(m)]
    groups = [([l], 40) for l in loci] + [([loci[i], loci[(i + 1) % m]], 40) for i in range(m)]
    return loci, groups


def test_burst_is_not_convicted_but_persistent_fault_is():
    rng = np.random.default_rng(7)
    loci, groups = _star()
    T = 30
    # 30 extra bad outcomes inside ONE bin of x0's private group (a 1 s GC pause)
    d_burst = _binned_design(rng, loci, groups, T, bursts=[(0, 11, 30)])
    assert Rashomon(temporal=False).diagnose(d_burst).alarm  # binomial model is fooled
    assert not Rashomon().diagnose(d_burst).alarm  # sandwich dispersion is not
    # the same number of extra bad outcomes spread over the whole window (persistent fault, q ~ 2.5%)
    d_pers = _binned_design(rng, loci, groups, T, faults={"x0": 0.03})
    diag = Rashomon().diagnose(d_pers)
    assert diag.flagged() == {"x0"}
    assert diag.findings[0].dispersion < 2.0


def test_robust_lrt_calibrated_under_bursty_null():
    """Healthy windows whose noise arrives in bursts: false-alarm rate must stay near alpha."""
    rng = np.random.default_rng(11)
    loci, groups = _star(8)
    T, alpha, runs = 30, 0.05, 300
    fa_robust = fa_binom = 0
    for _ in range(runs):
        bursts = [(int(g), int(rng.integers(T)), int(rng.integers(3, 25)))
                  for g in rng.choice(len(groups), size=rng.poisson(1.5), replace=True)]
        d = _binned_design(rng, loci, groups, T, bursts=bursts)
        fa_robust += Rashomon(alpha=alpha, residual_alpha=alpha).diagnose(d).alarm
        fa_binom += Rashomon(alpha=alpha, residual_alpha=alpha, temporal=False).diagnose(d).alarm
    assert fa_binom / runs > 0.5  # the independence assumption breaks badly
    assert fa_robust / runs <= 2 * alpha + 0.03


def test_bins_roundtrip_through_restrict_and_scale():
    from rashomon.infer import apply_dispersion
    rng = np.random.default_rng(3)
    loci, groups = _star(4)
    d = _binned_design(rng, loci, groups, 20)
    assert np.allclose(d.nb.sum(1), d.n) and np.allclose(d.kb.sum(1), d.k)
    sub = d.restrict_rows(np.arange(len(d.n)) % 2 == 0)
    assert sub.nb.shape == (len(sub.n), 20)
    sc = apply_dispersion(d, {"g0": 2.0}, family_of=lambda l: l)
    assert np.isclose(sc.nb[0].sum(), d.n[0] / 2) and np.isclose(sc.kb[1].sum(), d.k[1])


def _bursty_history(rng, loci, groups, T=240, rate=1.5):
    bursts = [(int(g), int(rng.integers(T)), int(rng.integers(3, 25)))
              for g in rng.choice(len(groups), size=rng.poisson(rate * T / 30), replace=True)]
    return _binned_design(rng, loci, groups, T, bursts=bursts)


def test_history_tier_catches_flapping_fault():
    from rashomon.infer import history_dispersion
    rng = np.random.default_rng(5)
    loci, groups = _star(8)
    hist = history_dispersion(_bursty_history(rng, loci, groups))
    assert set(hist) == set(loci) and all(v[0] >= 1.0 for v in hist.values())
    # x0 crash-loops: ONE one-second outage (every test touching x0 bad) in a 30 s window --
    # far larger than any healthy burst, but confined to a single bin like a GC pause
    hits = 0
    for _ in range(20):
        t = int(rng.integers(30))
        d = _binned_design(rng, loci, groups, 30, bursts=[(g, t, 10 ** 6) for g in (0, 8, 15)])
        assert Rashomon(history=hist).diagnose(d).flagged() == {"x0"}
        hits += Rashomon().diagnose(d).flagged() == {"x0"}
    assert hits < 10  # the scale-free window tier alone cannot tell it from a GC burst


def test_two_tier_calibrated_under_stationary_bursty_null():
    from rashomon.infer import history_dispersion
    rng = np.random.default_rng(13)
    loci, groups = _star(8)
    hist = history_dispersion(_bursty_history(rng, loci, groups, T=600))
    T, alpha, runs = 30, 0.05, 300
    fa = 0
    for _ in range(runs):
        bursts = [(int(g), int(rng.integers(T)), int(rng.integers(3, 25)))
                  for g in rng.choice(len(groups), size=rng.poisson(1.5), replace=True)]
        d = _binned_design(rng, loci, groups, T, bursts=bursts)
        fa += Rashomon(alpha=alpha, residual_alpha=alpha, history=hist).diagnose(d).alarm
    assert fa / runs <= 2 * alpha + 0.03


def test_pair_loci_name_a_pair_specific_fault():
    """With the optional pair vocabulary a pair:A->B fault is named exactly; without it, it is out of
    vocabulary and must not be pinned on the target B alone."""
    from rashomon.sim.faults import Fault
    from rashomon.sim.observe import Observer
    from rashomon.sim.scenario import build
    from rashomon.sim.topology import Topology

    topo = Topology(seed=1)
    pair = next(l for l in topo.pair_loci() if l.startswith("pair:frontend-0->"))
    a, b = pair[5:].split("->")
    sc = build(seed=5, faults=[Fault(pair, "error", q=0.3)], topo=topo)
    named = Rashomon(alpha=0.01).diagnose(Observer(topo, sc.cal, pairs=True).design(sc.test, "mesh"))
    assert pair in named.flagged()
    plain = Rashomon(alpha=0.01).diagnose(sc.raw_design("mesh"))
    assert not any(l.startswith(b + ".") for l in plain.flagged())


def test_newey_west_sum_of_squares():
    from rashomon.infer import _hac_ss
    r = np.array([1.0, 1.0, -1.0, -1.0, 1.0, 1.0])  # positively correlated neighbours
    assert _hac_ss(r, 0) == pytest.approx(6.0)
    assert _hac_ss(r, 1) == pytest.approx(6.0 + 2 * 0.5 * 1.0)  # lag-1 products sum to +1
    assert _hac_ss(np.array([1.0, -1.0, 1.0, -1.0]), 1) >= 0.0


def _host_evidence(rng, rates, hosts=2, per=8, n_bin=40, T=30, eps=0.002):
    loci = [f"x{h}{i}.srv" for h in range(hosts) for i in range(per)] + [f"host:h{h}.cpu" for h in range(hosts)]
    ev = Evidence(loci, n_bins=T)
    beta = -np.log(1 - eps)
    for h in range(hosts):
        for i in range(per):
            q = rates[i] if h == 0 else 0.0
            nb = np.full(T, float(n_bin))
            kb = rng.binomial(n_bin, 1 - (1 - eps) * (1 - q), size=T).astype(float)
            ev.add([f"x{h}{i}.srv", f"host:h{h}.cpu"], nb.sum(), kb.sum(), beta, f"srv:x{h}{i}", nb=nb, kb=kb)
    return ev.build()


def test_shared_consolidation_merges_heterogeneous_host_only():
    from rashomon.shared import consolidate

    het = [0.30, 0.20, 0.12, 0.03, 0.025, 0.02, 0.015, 0.01]
    ind = [0.30, 0.20, 0, 0, 0, 0, 0, 0]
    merged = false_merge = 0
    for seed in range(20):
        for rates, tag in ((het, "het"), (ind, "ind")):
            d = _host_evidence(np.random.default_rng(seed), rates)
            dg = Rashomon(alpha=0.01).diagnose(d)
            dc = consolidate(dg, d, [l for l in d.loci if l.startswith("host:")], alpha=0.01)
            fl = dc.flagged()
            if tag == "het":
                merged += "host:h0.cpu" in fl and not any(l.endswith(".srv") for l in fl)
            else:
                false_merge += "host:h0.cpu" in fl
                assert {"x00.srv", "x01.srv"} <= fl or "host:h0.cpu" in fl
    assert merged >= 18
    assert false_merge <= 1


def test_two_instance_host_merge_is_reported_as_ambiguous():
    """On a host with two instances, {host, a} and {a, b} fit identically: a merge must list both readings.
    With healthy neighbours on the host the independent faults must not be merged at all."""
    from rashomon.shared import consolidate

    for seed in range(10):
        d = _host_evidence(np.random.default_rng(seed), [0.30, 0.10], per=2)
        dc = consolidate(Rashomon(alpha=0.01).diagnose(d), d, [l for l in d.loci if l.startswith("host:")])
        if "host:h0.cpu" in dc.flagged():
            f = next(f for f in dc.findings if f.primary == "host:h0.cpu")
            assert set(f.split) == {"x00.srv", "x01.srv"}
        d = _host_evidence(np.random.default_rng(seed), [0.30, 0.10, 0, 0, 0], per=5)
        dc = consolidate(Rashomon(alpha=0.01).diagnose(d), d, [l for l in d.loci if l.startswith("host:")])
        assert dc.flagged() == {"x00.srv", "x01.srv"}


def test_consolidation_folds_uneven_endpoints_into_their_pod_only():
    """A throttled pod hurts its endpoints unevenly: one .srv finding.  A single broken endpoint stays an .ep."""
    from rashomon.shared import consolidate

    T, n_bin, eps = 30, 40, 0.002
    loci = [f"p{i}.ep:{e}" for i in range(3) for e in range(4)] + [f"p{i}.srv" for i in range(3)]
    pod = lone = 0
    for seed in range(20):
        for rates in ([0.4, 0.15, 0.03, 0.02], [0.2, 0, 0, 0]):
            rng = np.random.default_rng(seed)
            ev = Evidence(loci, n_bins=T)
            for i in range(3):
                for e in range(4):
                    q = rates[e] if i == 0 else 0.0
                    kb = rng.binomial(n_bin, 1 - (1 - eps) * (1 - q), size=T).astype(float)
                    nb = np.full(T, float(n_bin))
                    ev.add([f"p{i}.ep:{e}", f"p{i}.srv"], nb.sum(), kb.sum(), -np.log(1 - eps), None, nb=nb, kb=kb)
            d = ev.build()
            fl = consolidate(Rashomon(alpha=0.01).diagnose(d), d, [l for l in loci if l.endswith(".srv")]).flagged()
            if rates[1]:
                pod += fl == {"p0.srv"}
            else:
                lone += fl == {"p0.ep:0"}
    assert pod >= 18 and lone >= 18


def test_direct_evidence_convicts_a_crash_that_its_own_burst_hides():
    """One outage is one burst, so the pooled test cannot certify it; two container deaths can."""
    from rashomon.shared import direct_evidence

    T = 30
    ev = Evidence(["x.srv", "x.proc"], n_bins=T)
    nb, kb = np.full(T, 50.0), np.zeros(T)
    kb[4] = 45.0  # a single one-second outage
    ev.add(["x.srv", "x.proc"], nb.sum(), kb.sum(), 1e-3, "srv:x", nb=nb, kb=kb)
    up, died = np.ones(T), np.zeros(T)
    died[[4, 14]] = 1.0
    ev.add(["x.proc"], T, 2, 3e-5, "alive:x", nb=up, kb=died)
    d = ev.build()
    assert not Rashomon(alpha=0.01).diagnose(d).findings
    assert "x.proc" in direct_evidence(Rashomon(alpha=0.01).diagnose(d), d).flagged()
    # a single death in a healthy pod is not enough on its own
    ev = Evidence(["x.srv", "x.proc"], n_bins=T)
    died = np.zeros(T)
    died[4] = 1.0
    ev.add(["x.proc"], T, 1, 1e-3, "alive:x", nb=up, kb=died)
    d = ev.build()
    assert not direct_evidence(Rashomon(alpha=0.01).diagnose(d), d).findings


def test_reach_absorbs_side_effects_of_a_convicted_nic_but_not_real_faults():
    """A pod slowed by hidden calls over a lossy NIC is a side effect; a pod that also returns errors is not."""
    from rashomon.shared import consolidate

    T, n_bin = 30, 40

    def run(slow, err, seed):
        rng = np.random.default_rng(seed)
        ev = Evidence(["nic:a", "x.srv", "y.srv"], n_bins=T)

        def add(label, cover, q):
            nb, kb = np.full(T, float(n_bin)), rng.binomial(n_bin, 0.001 + q, size=T).astype(float)
            ev.add(cover, nb.sum(), kb.sum(), 1e-3, label, nb=nb, kb=kb)

        for i in range(4):
            add(f"net:{i}", ["nic:a"], 0.05)
        add("srv:x", ["x.srv"], slow)
        add("err:x", ["x.srv"], err)
        add("srv:y", ["y.srv"], 0.0)
        d = ev.build()
        reach = {"nic:a": {d.labels.index("srv:x"), d.labels.index("srv:y")}}
        return consolidate(Rashomon(alpha=0.01).diagnose(d), d, ["nic:a", "x.srv", "y.srv"], reach=reach).flagged()

    for seed in range(5):
        assert run(0.06, 0.0, seed) == {"nic:a"}  # slow through the lossy NIC
        assert run(0.06, 0.10, seed) == {"nic:a", "x.srv"}  # errors the NIC cannot cause
        assert run(0.40, 0.0, seed) == {"nic:a", "x.srv"}  # far slower than the NIC could make it


def _nic_and_client(rng, nic_q, client_q, hosts=3, per=8, T=30, n_bin=60, beta=1e-5):
    """Clients on every host call servers on every host.  A wire test crosses both hosts' NICs; `cli` tests see
    one client only and are far fewer, so every NIC, host and service locus outranks a client on the screen."""
    pods = [f"p{h}-{i}" for h in range(hosts) for i in range(per)]
    extra = [f"{x}{h}" for x in ("nic", "rack", "zone") for h in range(hosts)]
    ev = Evidence([f"{p}.cli" for p in pods] + extra + ["wire", "mesh", "dns"], n_bins=T)
    host = lambda p: int(p[1:].split("-")[0])  # noqa: E731

    def add(cover, per_bin, q):
        kb = rng.binomial(per_bin, 1 - (1 - beta) * (1 - q), size=T).astype(float)
        ev.add(cover, float(per_bin * T), kb.sum(), beta, nb=np.full(T, float(per_bin)), kb=kb)

    for a in pods:
        for h in range(hosts):
            hs = {host(a), h}
            cover = [f"nic{x}" for x in hs] + [f"rack{x}" for x in hs] + [f"zone{x}" for x in hs]
            add(cover[: len(hs)], n_bin, nic_q if 0 in hs else 0.0)
            add(cover + ["wire"], n_bin, nic_q if 0 in hs else 0.0)
            add(cover + ["wire", "mesh"], n_bin, nic_q if 0 in hs else 0.0)
            add(cover + ["wire", "mesh", "dns"], n_bin, nic_q if 0 in hs else 0.0)
        add([f"{a}.cli"], 1, client_q if a == "p1-0" else 0.0)
    return ev.build()


def test_weak_shared_fault_does_not_hide_a_strong_one():
    rng = np.random.default_rng(3)
    d = _nic_and_client(rng, nic_q=0.007, client_q=0.6)
    old = Rashomon(alpha=0.01, name_weak=False).diagnose(d)
    new = Rashomon(alpha=0.01).diagnose(d)
    assert old.unexplained and new.flagged() == {"nic0", "p1-0.cli"}  # nothing left unexplained, both named
    assert not new.unexplained
    assert {f.primary: f.weak for f in new.findings} == {"nic0": True, "p1-0.cli": False}


def test_naming_weak_faults_adds_no_alarms():
    rng = np.random.default_rng(4)
    alarms = lambda d, **kw: (lambda g: bool(g.findings or g.unexplained))(Rashomon(alpha=0.2, **kw).diagnose(d))  # noqa: E731
    for q in [0.0] * 40 + [0.0003, 0.001, 0.003] * 5:
        d = _nic_and_client(rng, nic_q=q, client_q=0.0, per=3, n_bin=30)
        assert alarms(d) == alarms(d, name_weak=False)


def _sparse_route(bins):
    # A little-used route in a large mesh. Other routes from the same caller are healthy.
    peers = [f"path{i}" for i in range(100)]
    ev = Evidence(["caller", "route"] + peers, n_bins=30)
    bad = np.zeros(30)
    bad[bins] = 1
    ev.add(["caller", "route"], 30, bad.sum(), 1e-5, "rare", nb=np.ones(30), kb=bad)
    for peer in peers:
        ev.add(["caller", peer], 3000, 0, 1e-5, peer, nb=np.full(30, 100), kb=np.zeros(30))
    return ev.build()


def test_sparse_repeated_failures_reach_the_likelihood_test():
    d = _sparse_route([4, 19])
    diag = Rashomon().diagnose(d)
    assert diag.flagged() == {"route"}
    assert diag.findings[0].p_value < 0.01
    assert not diag.unexplained


def test_sparse_rescue_preserves_burst_and_significance_gates():
    # One burst straddling a bin edge is not independent corroboration.
    assert not Rashomon().diagnose(_sparse_route([4, 5])).findings
    # Even a significant group cannot bypass a stricter class-level threshold.
    diag = Rashomon(alpha=1e-12).diagnose(_sparse_route([4, 19]))
    assert not diag.findings and diag.unexplained
    assert not Rashomon().diagnose(_sparse_route([4])).alarm
