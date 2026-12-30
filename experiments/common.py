"""Shared experiment machinery: fault families, detectors, scoring."""

from __future__ import annotations

import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from rashomon import Rashomon  # noqa: E402
from rashomon import baselines as B  # noqa: E402
from rashomon.identify import class_of, sparsest_explanations  # noqa: E402
from rashomon.sim import Fault, Topology  # noqa: E402
from rashomon.sim.observe import Observer  # noqa: E402
from rashomon.sim.scenario import build, truth_theta  # noqa: E402
from rashomon.sim.topology import EXT_GROUPS, ZONES  # noqa: E402
from rashomon.shared import consolidate  # noqa: E402

# RASHOMON_HOSTS_PER_RACK=1 packs the same instances on 6 hosts (4-5 each) instead of 18 (1-2 each)
TOPO = Topology(seed=1, hosts_per_rack=int(os.environ.get("RASHOMON_HOSTS_PER_RACK", "3")))


def loguniform(rng, lo, hi):
    return float(np.exp(rng.uniform(np.log(lo), np.log(hi))))


def _hosts_in_use(T):
    return sorted({T.hosts[h] for h in T.inst_host})


def _eligible(T):
    inst_ep = [f"{T.inst_names[i]}.ep:{e}" for i in range(T.n_inst) for e in T.services[T.inst_svc[i]].endpoints]
    callers = [T.inst_names[i] for i in range(T.n_inst) if T.svc_names[T.inst_svc[i]] in T.callers]
    shards = [l for l in T.loci if ".shard:" in l and not l.startswith("svc:")]
    return dict(
        inst_ep=inst_ep,
        inst=list(T.inst_names),
        shard=shards,
        hosts=_hosts_in_use(T),
        racks=list(T.racks),
        zlinks=[l for l in T.loci if l.startswith("zlink:")],
        callers=callers,
        svc_cli=[f"svc:{s}.cli" for s in T.callers] + [f"edge:{a}->{b}" for a, b in sorted(T.edges)],
        svc_ep=[f"svc:{s}.ep:{e}" for s, e in T.ep_list],
        ext=[f"ext:{g}" for g in EXT_GROUPS],
    )


ELIG = _eligible(TOPO)


def _pick(rng, xs):
    return xs[int(rng.integers(len(xs)))]


FAMILIES = {
    "endpoint_5xx": lambda r: [Fault(_pick(r, ELIG["inst_ep"]), "error", q=loguniform(r, 0.03, 0.3))],
    "handler_hang": lambda r: [Fault(f"{_pick(r, ELIG['inst'])}.srv", "hang", q=loguniform(r, 0.03, 0.3))],
    "fail_slow": lambda r: [Fault(f"{_pick(r, ELIG['inst'])}.srv", "slow", q=loguniform(r, 0.05, 0.5))],
    "shard_fault": lambda r: [Fault(_pick(r, ELIG["shard"]), "error", q=loguniform(r, 0.05, 0.5))],
    "nic_loss": lambda r: [Fault(f"nic:{_pick(r, ELIG['hosts'])}", "drop", drop=loguniform(r, 0.005, 0.05))],
    "tor_loss": lambda r: [Fault(f"tor:{_pick(r, ELIG['racks'])}", "drop", drop=loguniform(r, 0.003, 0.03))],
    "zlink_loss": lambda r: [Fault(_pick(r, ELIG["zlinks"]), "drop", drop=loguniform(r, 0.003, 0.03))],
    "host_contention": lambda r: [Fault(f"host:{_pick(r, ELIG['hosts'])}.cpu", "slow", q=loguniform(r, 0.1, 0.6))],
    "observer_fault": lambda r: [Fault(f"{_pick(r, ELIG['callers'])}.cli", "error", q=loguniform(r, 0.05, 0.4))],
    "client_misconfig": lambda r: [Fault(_pick(r, ELIG["svc_cli"]), "error", q=loguniform(r, 0.05, 0.4))],
    "bad_deploy": lambda r: [Fault(_pick(r, ELIG["svc_ep"]), "error", q=loguniform(r, 0.02, 0.2))],
    "health_broken": lambda r: [Fault(f"{_pick(r, ELIG['inst'])}.health", "health", q=1.0)],
    "crash": lambda r: [Fault(f"{_pick(r, ELIG['inst'])}.proc", "crash")],
    "ext_isp": lambda r: [Fault(_pick(r, ELIG["ext"]), "error", q=loguniform(r, 0.05, 0.3))],
    "intermittent": lambda r: [Fault(_pick(r, ELIG["inst_ep"]), "error", q=loguniform(r, 0.3, 0.8), on=3.0, off=7.0)],
}
SINGLE = [f for f in FAMILIES if f != "crash"]


def _multi(r, k):
    fams = list(r.choice(SINGLE, size=k, replace=False))
    out, used = [], set()
    for fam in fams:
        for _ in range(20):
            f = FAMILIES[fam](r)[0]
            if f.locus not in used:
                used.add(f.locus)
                out.append(f)
                break
    return out


FAMILIES["multi_2"] = lambda r: _multi(r, 2)
FAMILIES["multi_3"] = lambda r: _multi(r, 3)


def _pair(r):
    """A single caller instance's calls to a single callee instance fail.  No locus in the
    vocabulary has exactly this footprint; in the mesh it is also observationally identical to
    observer A lying about target B (Byzantine slander)."""
    T = TOPO
    while True:
        a = _pick(r, ELIG["callers"])
        sa = T.svc_names[T.inst_svc[T.inst_index[a]]]
        dsts = sorted(d for (s, d) in T.edges if s == sa)
        if dsts:
            d = _pick(r, dsts)
            b = T.inst_names[_pick(r, list(T.svc_replicas[d]))]
            return [Fault(f"pair:{a}->{b}", "error", q=loguniform(r, 0.1, 0.5))]


OOV_FAMILIES = {"pair_fault": _pair}


def _flap(r):
    """In-vocabulary but outside the main benchmark: a crash-looping / flapping process,
    down 5-30% of the time in 1-3 s outages (a *partial* .proc fault)."""
    on = float(r.uniform(1.0, 3.0))
    down = loguniform(r, 0.05, 0.3)
    return [Fault(f"{_pick(r, ELIG['inst'])}.proc", "crash", on=on, off=on * (1.0 - down) / down)]


def _host_het(r):
    """A host-level slowdown whose impact differs by consumer (cache/NUMA/CPU-share differences): instance i on
    the host is slowed w.p. q * U_i, U_i ~ U(0, 1).  The real-cluster CPU hog behaved like this (0-23% per pod)."""
    return [Fault(f"host:{_pick(r, ELIG['hosts'])}.cpu", "slow", q=loguniform(r, 0.15, 0.6), het=1.0,
                  het_seed=int(r.integers(2 ** 31)))]


def _same_host_2(r):
    """Control for shared-resource consolidation: two independent instance faults on one host."""
    T = TOPO
    hosts = [h for h in ELIG["hosts"] if (T.inst_host == T.hosts.index(h)).sum() >= 2]
    h = T.hosts.index(_pick(r, hosts))
    a, b = r.choice(np.where(T.inst_host == h)[0], size=2, replace=False)
    out = []
    for i in (a, b):
        x = T.inst_names[int(i)]
        kind = int(r.integers(3))
        if kind == 0:
            e = _pick(r, sorted(T.services[T.inst_svc[int(i)]].endpoints))
            out.append(Fault(f"{x}.ep:{e}", "error", q=loguniform(r, 0.03, 0.3)))
        elif kind == 1:
            out.append(Fault(f"{x}.srv", "slow", q=loguniform(r, 0.05, 0.5)))
        else:
            out.append(Fault(f"{x}.srv", "hang", q=loguniform(r, 0.03, 0.3)))
    return out


EXTRA_FAMILIES = {"proc_flap": _flap, "host_het": _host_het, "same_host_2": _same_host_2}
SHARED_PREFIXES = ("host:", "nic:", "tor:", "zone:", "zlink:", "lb:")


def is_shared(l):
    """Loci used by several finer ones: a pod's server (its endpoints) and the infrastructure (its pods)."""
    return l.startswith(SHARED_PREFIXES) or l.endswith(".srv")


ALL_FAMILIES = {**FAMILIES, **OOV_FAMILIES, **EXTRA_FAMILIES}


def blame_instances(T, locus: str) -> set:
    """Instances an operator would act on (drain/restart/roll back) for a locus."""
    if locus in T.inst_index:
        return {locus}
    head = locus.split(".")[0]
    if head in T.inst_index and not locus.startswith(("svc:", "host:", "nic:", "tor:", "zone:")):
        return {head}
    if locus.startswith("svc:"):
        s = locus[4:].split(".")[0]
        return {T.inst_names[i] for i in T.svc_replicas[s]}
    if locus.startswith("pair:"):
        return set(locus[5:].split("->"))
    if locus.startswith("edge:"):
        s = locus[5:].split("->")[0]
        return {T.inst_names[i] for i in T.svc_replicas[s]}
    if locus.startswith("host:") or locus.startswith("nic:"):
        h = locus.split(":")[1].split(".")[0]
        hi = T.hosts.index(h)
        return {T.inst_names[i] for i in range(T.n_inst) if T.inst_host[i] == hi}
    if locus.startswith("tor:"):
        r = T.racks.index(locus[4:])
        return {T.inst_names[i] for i in range(T.n_inst) if T.inst_rack[i] == r}
    if locus.startswith("zone:"):
        z = ZONES.index(locus[5:])
        return {T.inst_names[i] for i in range(T.n_inst) if T.inst_zone[i] == z}
    return set()  # zlink, lb, ext, prober: no instance to act on


def coarse_map(T):
    m = {}
    for l in T.loci:
        head = l.split(".")[0]
        if head in T.inst_index and not l.endswith(".cli"):
            m[l] = head
    return m


NO_OBS_VOCAB = [l for l in TOPO.loci if not (l.endswith(".cli") or l.startswith("edge:"))]
COARSE = coarse_map(TOPO)


def _diag_record(diag):
    return [dict(primary=f.primary, members=f.loci, q=f.intensity, lr=f.deviance, phi=f.dispersion,
                 alts=[(m[0], w) for m, w in f.alternatives], self_w=f.self_weight) for f in diag.findings]


# conservative -> sensitive (evaluate.py takes the most sensitive level that meets the cal false-alarm target)
ALPHA_GRID = (1e-8, 1e-6, 1e-4, 1e-3, 1e-2, 5e-2)
UNEXPLAINED = "__unexplained__"


MH_SHORT = 30.0


def multi_horizon(sc, alpha=0.01, short=MH_SHORT):
    """Diagnose the trailing `short` s and the full window, Bonferroni alpha/2 each.

    Findings of the longer horizon win; a shorter horizon adds findings only on instances the longer one
    does not already explain.  Unexplained residuals count only if no finding explains anything.
    """
    W = sc.window
    hs = [W, short] if W > short else [W]
    a = alpha / len(hs)
    T = sc.topo
    flagged, covered, record, unexplained = set(), set(), [], 0
    for h in hs:
        tel = sc.test if h >= W else sc.test.window(W - h, W)
        dg = Rashomon(alpha=a, residual_alpha=a).diagnose(sc.raw_design("mesh", tel=tel))
        for f in dg.findings:
            inst = {x for l in f.loci for x in blame_instances(T, l)}
            if inst & covered:
                continue
            flagged.update(f.loci)
            covered |= inst
            record.append(dict(h=h, primary=f.primary, q=round(float(f.intensity), 4)))
        unexplained += len(dg.unexplained)
    if unexplained and not flagged:
        flagged.add(UNEXPLAINED)
    return dict(flagged=flagged, record=record, unexplained=unexplained)


def persist_filter(sc, alpha=0.01, parts=3, need=2):
    """Independence (binomial) test on `parts` equal sub-windows; keep loci flagged in >= `need` of them.
    Unexplained residuals count when >= `need` sub-windows report some."""
    W = sc.window
    cnt, une = {}, 0
    for i in range(parts):
        tel = sc.test.window(i * W / parts, (i + 1) * W / parts)
        dg = Rashomon(alpha=alpha, temporal=False).diagnose(sc.raw_design("mesh", tel=tel))
        for l in dg.flagged():
            cnt[l] = cnt.get(l, 0) + 1
        une += bool(dg.unexplained)
    out = {l for l, c in cnt.items() if c >= need}
    if not out and une >= need:
        out.add(UNEXPLAINED)
    return out


def _flag_set(diag):
    return set(diag.flagged()) | ({UNEXPLAINED} if diag.unexplained else set())


def run_scenario(job: dict) -> dict:
    """Worker: simulate one scenario and run every detector on it."""
    seed, family = job["seed"], job["family"]
    rng = np.random.default_rng(seed)
    faults = ALL_FAMILIES[family](rng) if family != "healthy" else []
    t0 = time.time()
    W = job.get("window", 30.0)
    # baseline-rate calibration history: job["cal_s"] seconds, default 120 s (or cal_mult x window)
    cal_s = job.get("cal_s") or max(120.0, job.get("cal_mult", 0.0) * W)
    sc = build(seed=seed, faults=faults, rate=job.get("rate", 200.0), window=W, topo=TOPO, cal_s=cal_s,
               engine_kw=job.get("engine_kw"), probes=job.get("probes"), bin_s=job.get("bin_s", 1.0))
    T = sc.topo
    rec = dict(id=job["id"], seed=seed, family=family, split=job.get("split", "test"),
               truth=[f.locus for f in faults], truth_detail=[(f.locus, f.mode, f.q, f.drop) for f in faults],
               user=sc.user_impact(), outputs={}, timing={})
    rec["truth_instances"] = sorted(set().union(*[blame_instances(T, f.locus) for f in faults])) if faults else []
    design = sc.design("mesh")
    cmap = class_of(design)
    rec["classes"] = {l: "|".join(sorted(c)) for l, c in cmap.items()}
    rec["oov"] = any(f.locus not in set(design.loci) for f in faults)
    if faults and not rec["oov"]:
        sols = sparsest_explanations(design, sc.truth)
        rec["identifiable"] = None if sols is None else (len(sols) == 1)
        rec["n_explanations"] = None if sols is None else len(sols)
        rec["visible"] = sols is None or len(sols) > 0
    out = rec["outputs"]

    def put(name, level, res):
        kind, val = res
        if kind == "fixed":
            val = sorted(val)
        elif kind == "grid":
            val = [(kn, sorted(v)) for kn, v in val]
        out[name] = dict(kind=kind, level=level, value=val)

    # --- Rashomon (main): raw counts + cluster-robust (time-bin sandwich) dispersion, alpha = 0.01 untuned
    raw = sc.raw_design("mesh")
    t = time.time()
    diag = Rashomon(alpha=0.01).diagnose(raw)
    rec["timing"]["rashomon"] = time.time() - t
    put("rashomon", "locus", ("fixed", diag.flagged()))
    rec["rashomon_unexplained"] = len(diag.unexplained)
    rec["rashomon_findings"] = _diag_record(diag)
    # shared-resource consolidation (one cause, heterogeneous impact): remainder score test on host/nic/tor/...
    t = time.time()
    dsh, sh_tests = consolidate(diag, raw, [l for l in raw.loci if is_shared(l)], alpha=0.01,
                                return_tests=True)
    rec["timing"]["rashomon_shared"] = time.time() - t
    put("rashomon_shared", "locus", ("fixed", dsh.flagged()))
    rec.setdefault("variant_unexplained", {})["rashomon_shared"] = len(dsh.unexplained)
    rec["shared_merges"] = [dict(locus=f.primary, members=[c[0] for c in f.components], split=f.split)
                            for f in dsh.findings
                            if f.components]
    # same engine, alpha chosen on the cal healthy split like every tuned baseline (equal-false-alarm comparison)
    put("rashomon_cal", "locus", ("grid", [(a, _flag_set(Rashomon(alpha=a, residual_alpha=a).diagnose(raw)))
                                           for a in ALPHA_GRID]))

    # multi-horizon streaming variant: the last `short` seconds and the whole window, each at alpha/2
    if W > MH_SHORT:
        t = time.time()
        mh = multi_horizon(sc, alpha=0.01)
        rec["timing"]["rashomon_mh"] = time.time() - t
        put("rashomon_mh", "locus", ("fixed", mh["flagged"]))
        rec["rashomon_mh"] = mh["record"]

    def variant(name, dsg, level="locus", **kw):
        dg = Rashomon(alpha=0.01, **kw).diagnose(dsg)
        fl = dg.flagged()
        if level == "instance":
            fl = {x for l in fl for x in blame_instances(T, l)}
        put(name, level, ("fixed", fl))
        rec.setdefault("variant_unexplained", {})[name] = len(dg.unexplained)
        return dg

    # observation-mode ablations (poorer telemetry)
    for name, mode in (("rashomon_client", "client"), ("rashomon_metrics", "metrics")):
        dsg = sc.raw_design(mode)
        d2 = variant(name, dsg)
        cm2 = class_of(dsg)
        rec.setdefault("variant_classes", {})[name] = {l: "|".join(sorted(cm2.get(l, {l}))) for l in
                                                       set(d2.flagged()) | set(rec["truth"])}
    # Newey-West lag-1 dispersion (bursts straddling bin edges)
    variant("rashomon_hac", raw, hac_lag=1)
    # vocabulary extension: per caller->callee instance pair loci (names pair-specific faults)
    dsg = Observer(T, sc.cal, pairs=True, bin_s=sc.observer.bin_s).design(sc.test, "mesh")
    d2 = variant("rashomon_pairs", dsg)
    cm2 = class_of(dsg)
    rec.setdefault("variant_classes", {})["rashomon_pairs"] = {l: "|".join(sorted(cm2.get(l, {l}))) for l in
                                                               set(d2.flagged()) | set(rec["truth"])}
    # simpler alternative to in-window dispersion: binomial test + persistence (>= 2 of 3 sub-windows)
    put("binomial_persist", "locus", ("fixed", persist_filter(sc)))
    # vocabulary ablations
    variant("rashomon_no_observer_loci", Observer(T, sc.cal, vocab=NO_OBS_VOCAB).design(sc.test, "mesh"))
    variant("rashomon_coarse_loci", Observer(T, sc.cal, coarsen=COARSE).design(sc.test, "mesh"), level="instance")
    # negative result kept for the record: second tier with per-locus dispersion learned on healthy
    # history (variance ratio) -- NOT calibrated under heavy-tailed bursts
    variant("rashomon_two_tier", raw, history=sc.history_dispersion("mesh"))
    # noise-model ablations
    variant("rashomon_binomial", raw, temporal=False)  # independent-Bernoulli likelihood, no correction
    variant("rashomon_family_phi", design, temporal=False)  # fixed per-family dispersion from healthy history
    variant("rashomon_global_dispersion", sc.design_with(Observer(T, sc.cal), "mesh", global_phi=True),
            temporal=False)

    # --- instance-level baselines
    put("k8s_probe", "instance", B.k8s_probe(sc))
    put("lb_health", "instance", B.lb_health(sc))
    put("server_metrics", "instance", B.server_metrics(sc))
    put("envoy_outlier", "instance", B.envoy_outlier(sc))
    put("peer_outlier", "instance", B.peer_outlier(sc))
    put("panorama", "instance", B.panorama(sc))
    # --- locus-level baselines on the *same* evidence graph
    t = time.time()
    put("vote007", "locus", B.vote007(sc, design))
    put("deepview", "locus", B.deepview(sc, design))
    rec["timing"]["deepview"] = time.time() - t
    for pb in (0.03, 0.1, 0.3):
        put(f"flock_pb{pb}", "locus", B.flock(sc, design, p_bad=pb))  # family-dispersion-scaled counts
        put(f"flockraw_pb{pb}", "locus", B.flock(sc, raw, p_bad=pb))  # raw counts
    rec["timing"]["total"] = time.time() - t0
    return rec
