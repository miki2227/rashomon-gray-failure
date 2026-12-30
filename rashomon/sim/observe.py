"""Telemetry -> evidence (tests with covers), with calibration on healthy history.

Three observation modes, from richest to poorest:

mesh     client + server sidecar records joined by trace id (Istio/Linkerd +
         OpenTelemetry).  Every RPC attempt yields two tests with disjoint covers:
           server test   : bad if the callee errored *locally*, refused, hung or
                           its self time (server duration - child durations)
                           exceeded the SLO threshold; censored when the error
                           was propagated from a failed required child.
                           cover = callee-side loci
           transport test: bad if the caller failed locally or the network part
                           (client duration - server duration) exceeded the SLO
                           threshold.  cover = caller-side + network loci
client   client-side spans + trace structure only: one test per attempt,
         cover = transport U server loci, propagated failures censored.
metrics  per-edge counters only (no traces): one test per attempt, bad if
         error or total latency > threshold; cover includes the callee's
         downstream closure with exposure weights (probability exercised).

Probes (kubelet, load-balancer health checks, planner probes) are tests too.
Thresholds: tau = max(8 x median, p99) per class; baseline hazards: class
bad-rates.  Both are estimated on *healthy* calibration telemetry only.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..evidence import Evidence
from .engine import PROBE_DEEP, PROBE_HOSTBENCH, PROBE_KUBELET, PROBE_LB, PROBE_PING, Telemetry
from .topology import EXT_GROUPS, PC_NAMES, Topology

TAU_MULT = 8.0
MIN_CLASS = 200


def _tau(x):
    x = x[np.isfinite(x)]
    if len(x) == 0:
        return np.inf
    return float(max(TAU_MULT * np.median(x), np.percentile(x, 99)))


def _rate(k, n):
    return float((k + 0.5) / (n + 1.0))


@dataclass
class Calibration:
    tau_self: dict = field(default_factory=dict)  # ep -> ms
    tau_net: dict = field(default_factory=dict)  # pc -> ms
    tau_local: dict = field(default_factory=dict)  # (ep, pc) -> ms
    tau_total: dict = field(default_factory=dict)  # (ep, pc) -> ms
    p_srv: dict = field(default_factory=dict)
    p_net: dict = field(default_factory=dict)
    p_client: dict = field(default_factory=dict)
    p_metrics: dict = field(default_factory=dict)
    p_probe: dict = field(default_factory=dict)
    defaults: dict = field(default_factory=dict)

    @staticmethod
    def beta(p):
        return -np.log1p(-min(p, 0.5))


def _derived(topo: Topology, s: dict, cal: Calibration):
    """Per-span test outcomes for all modes (vectorised)."""
    n = len(s["t"])
    ep, pc = s["ep"].astype(int), s["pc"].astype(int)
    tau_self = np.array([cal.tau_self.get(e, np.inf) for e in range(len(topo.ep_list))])[ep] if n else np.zeros(0)
    tau_net = np.array([cal.tau_net.get(p, np.inf) for p in range(len(PC_NAMES))])[pc] if n else np.zeros(0)
    key = ep * len(PC_NAMES) + pc
    tl = np.array([cal.tau_local.get((e, p), cal.tau_local.get((e, -1), np.inf))
                   for e in range(len(topo.ep_list)) for p in range(len(PC_NAMES))])
    tt = np.array([cal.tau_total.get((e, p), cal.tau_total.get((e, -1), np.inf))
                   for e in range(len(topo.ep_list)) for p in range(len(PC_NAMES))])
    tau_local = tl[key] if n else np.zeros(0)
    tau_total = tt[key] if n else np.zeros(0)
    cli_fail, refused, hung = s["cli_fail"], s["refused"], s["hung"]
    srv_err, child_fail, timed_out = s["srv_err"], s["child_fail"], s["timed_out"]
    client_err = s["client_err"]
    # ---- server test
    self_slow = s["t_self"] > tau_self
    srv_bad = refused | srv_err | hung | self_slow
    srv_valid = ~cli_fail & ~(child_fail & ~self_slow & ~refused & ~srv_err & ~hung)
    # ---- transport test (network part measured as client duration - server duration)
    server_dur = np.where(hung, np.inf, s["t_self"] + s["t_child"])
    t_net_meas = np.where(timed_out, np.maximum(0.0, s["timeout"] - server_dur), s["t_net"])
    t_net_meas = np.where(refused, s["t_net"], t_net_meas)
    net_bad = cli_fail | (t_net_meas > tau_net)
    # ---- client-only test
    local = s["lat"] - s["t_child"]
    local_slow = local > tau_local
    explained = (client_err & child_fail) | (timed_out & ~local_slow)
    cl_bad = local_slow | (client_err & ~explained)
    cl_valid = ~(explained & ~local_slow)
    # ---- metrics test
    m_bad = client_err | (s["lat"] > tau_total)
    return dict(srv_bad=srv_bad, srv_valid=srv_valid, net_bad=net_bad, cl_bad=cl_bad, cl_valid=cl_valid,
                m_bad=m_bad, local=local, t_net_meas=t_net_meas)


def calibrate(topo: Topology, tel: Telemetry) -> Calibration:
    s = tel.spans
    cal = Calibration()
    ep, pc = s["ep"].astype(int), s["pc"].astype(int)
    normal = ~s["cli_fail"] & ~s["refused"] & ~s["hung"] & ~s["srv_err"]
    ok = ~s["client_err"]
    for e in range(len(topo.ep_list)):
        m = normal & (ep == e)
        cal.tau_self[e] = _tau(s["t_self"][m]) if m.sum() >= 20 else np.inf
    for p in range(len(PC_NAMES)):
        m = ok & (pc == p)
        cal.tau_net[p] = _tau(s["t_net"][m]) if m.sum() >= 20 else np.inf
    local = s["lat"] - s["t_child"]
    for e in range(len(topo.ep_list)):
        me = ok & (ep == e)
        cal.tau_local[(e, -1)] = _tau(local[me]) if me.sum() >= 20 else np.inf
        cal.tau_total[(e, -1)] = _tau(s["lat"][me]) if me.sum() >= 20 else np.inf
        for p in range(len(PC_NAMES)):
            m = me & (pc == p)
            if m.sum() >= MIN_CLASS:
                cal.tau_local[(e, p)] = _tau(local[m])
                cal.tau_total[(e, p)] = _tau(s["lat"][m])
    d = _derived(topo, s, cal)
    for e in range(len(topo.ep_list)):
        m = d["srv_valid"] & (ep == e)
        cal.p_srv[e] = _rate(d["srv_bad"][m].sum(), m.sum())
    for p in range(len(PC_NAMES)):
        m = pc == p
        cal.p_net[p] = _rate(d["net_bad"][m].sum(), m.sum())
    for e in range(len(topo.ep_list)):
        for p in range(len(PC_NAMES)):
            m = (ep == e) & (pc == p)
            mv = m & d["cl_valid"]
            cal.p_client[(e, p)] = _rate(d["cl_bad"][mv].sum(), mv.sum())
            cal.p_metrics[(e, p)] = _rate(d["m_bad"][m].sum(), m.sum())
    pr = tel.probes
    for kind in (PROBE_KUBELET, PROBE_LB, PROBE_PING, PROBE_HOSTBENCH, PROBE_DEEP):
        m = pr["kind"] == kind
        cal.p_probe[kind] = _rate((~pr["ok"][m]).sum(), m.sum()) if m.sum() > 0 else 1e-3
    cal.defaults = dict(srv=np.median(list(cal.p_srv.values())), net=np.median(list(cal.p_net.values())))
    return cal


class Observer:
    """Builds Designs from telemetry windows for a fixed topology + calibration."""

    def __init__(self, topo: Topology, cal: Calibration, vocab=None, coarsen=None, bin_s: float = 1.0,
                 pairs: bool = False):
        """vocab: restrict covers to these loci.  coarsen: map locus -> coarser locus
        (e.g. collapse every sub-function of an instance into the instance).
        bin_s: width of the time bins used for cluster-robust dispersion (0 = off).
        pairs: add one locus per caller->callee instance pair (topo.pair_loci()) to transport covers."""
        self.topo = topo
        self.cal = cal
        self.bin_s = float(bin_s)
        self.coarsen = coarsen
        self.pairs = bool(pairs)
        base = list(vocab) if vocab is not None else list(topo.loci)
        if self.pairs:
            base = base + [l for l in topo.pair_loci() if l not in set(base)]
        if coarsen is not None:
            seen, out = set(), []
            for l in base:
                c = coarsen.get(l, l)
                if c not in seen:
                    seen.add(c)
                    out.append(c)
            base = out
        self.vocab = base
        self.vset = set(self.vocab)
        self._closure_cache = {}

    def _filt(self, cover):
        cm = self.coarsen
        if isinstance(cover, dict):
            out = {}
            for c, w in cover.items():
                c = cm.get(c, c) if cm else c
                if c in self.vset:
                    out[c] = 1.0 - (1.0 - out.get(c, 0.0)) * (1.0 - w)
            return out
        if cm:
            return list(dict.fromkeys(cm.get(c, c) for c in cover if cm.get(c, c) in self.vset))
        return [c for c in cover if c in self.vset]

    def _closure(self, inst, ep):
        key = (inst, ep)
        if key not in self._closure_cache:
            self._closure_cache[key] = self.topo.closure(inst, ep)
        return self._closure_cache[key]

    def evidence(self, tel: Telemetry, mode: str = "mesh", probes: bool = True) -> Evidence:
        T, cal, s = self.topo, self.cal, tel.spans
        nbins = int(np.ceil((tel.t1 - tel.t0) / self.bin_s - 1e-9)) if self.bin_s > 0 else 0
        self._nbins, self._t0 = nbins, tel.t0
        ev = Evidence(self.vocab, n_bins=nbins)
        if len(s["t"]):
            tb = self._bins(s["t"])
            d = _derived(T, s, cal)
            callee = s["callee"].astype(int)
            caller = s["caller"].astype(int)
            ep = s["ep"].astype(int)
            shard = s["shard"].astype(int)
            pc = s["pc"].astype(int)
            eg = s["ext_g"].astype(int)
            lz = s["lb_z"].astype(int)
            # encode the caller identity (instance, or external group x lb zone)
            ccode = np.where(caller >= 0, caller, T.n_inst + eg * len(T.zones) + lz)
            NC = T.n_inst + 3 * len(T.zones) + 1
            NE, NS = len(T.ep_list), T.max_shards + 1

            def dec_caller(c):
                if c < T.n_inst:
                    return c, -1, -1
                c -= T.n_inst
                return -1, c // len(T.zones), c % len(T.zones)

            if mode == "mesh":
                m = d["srv_valid"]
                key = (callee * NE + ep) * NS + (shard + 1)
                self._add_grouped(ev, key[m], d["srv_bad"][m], lambda k: self._srv_group(k, NE, NS), tb[m])
                key = ccode * T.n_inst + callee
                self._add_grouped(ev, key, d["net_bad"], lambda k: self._net_group(k, dec_caller), tb)
            elif mode == "client":
                m = d["cl_valid"]
                key = ((ccode * T.n_inst + callee) * NE + ep) * NS + (shard + 1)
                self._add_grouped(ev, key[m], d["cl_bad"][m], lambda k: self._client_group(k, NE, NS, dec_caller),
                                  tb[m])
            elif mode == "metrics":
                key = (ccode * T.n_inst + callee) * NE + ep
                self._add_grouped(ev, key, d["m_bad"], lambda k: self._metrics_group(k, NE, dec_caller), tb)
            else:
                raise ValueError(mode)
        if probes:
            self._add_probes(ev, tel)
        return ev

    def design(self, tel: Telemetry, mode: str = "mesh", probes: bool = True):
        return self.evidence(tel, mode, probes).build()

    # ------------------------------------------------------------ grouping
    def _bins(self, t):
        if not self._nbins:
            return np.zeros(len(t), dtype=int)
        return np.clip(np.floor((np.asarray(t) - self._t0) / self.bin_s).astype(int), 0, self._nbins - 1)

    def _add_grouped(self, ev, key, bad, describe, tb=None):
        if len(key) == 0:
            return
        uk, inv = np.unique(key, return_inverse=True)
        n = np.bincount(inv)
        k = np.bincount(inv, weights=bad.astype(float))
        T = self._nbins
        if T and tb is not None:
            cell = inv * T + tb
            nb = np.bincount(cell, minlength=len(uk) * T).reshape(len(uk), T).astype(float)
            kb = np.bincount(cell, weights=bad.astype(float), minlength=len(uk) * T).reshape(len(uk), T)
        for j, kk in enumerate(uk):
            cover, beta, label = describe(int(kk))
            if T and tb is not None:
                ev.add(self._filt(cover), n[j], k[j], beta, label, nb=nb[j], kb=kb[j])
            else:
                ev.add(self._filt(cover), n[j], k[j], beta, label)

    def _srv_group(self, key, NE, NS):
        T = self.topo
        sh = key % NS - 1
        rest = key // NS
        ep, callee = rest % NE, rest // NE
        p = self.cal.p_srv.get(ep, self.cal.defaults["srv"])
        return T.server_loci(callee, ep, sh), Calibration.beta(p), f"srv:{T.inst_names[callee]}/{T.ep_list[ep][1]}" + (f"#{sh}" if sh >= 0 else "")

    def _net_group(self, key, dec):
        T = self.topo
        callee = key % T.n_inst
        c, g, z = dec(key // T.n_inst)
        ch = T.inst_host[c] if c >= 0 else -1
        pc = T.path_class(ch, T.inst_host[callee], z)
        p = self.cal.p_net.get(pc, self.cal.defaults["net"])
        who = T.inst_names[c] if c >= 0 else f"ext:{EXT_GROUPS[g]}@lb-{T.zones[z]}"
        cover = T.transport_loci(c, callee, g, z)
        if self.pairs and c >= 0:
            cover = cover + [f"pair:{who}->{T.inst_names[callee]}"]
        return cover, Calibration.beta(p), f"net:{who}->{T.inst_names[callee]}"

    def _client_group(self, key, NE, NS, dec):
        T = self.topo
        sh = key % NS - 1
        rest = key // NS
        ep = rest % NE
        rest //= NE
        callee = rest % T.n_inst
        c, g, z = dec(rest // T.n_inst)
        ch = T.inst_host[c] if c >= 0 else -1
        pc = T.path_class(ch, T.inst_host[callee], z)
        p = self.cal.p_client.get((ep, pc), 1e-3)
        cover = T.transport_loci(c, callee, g, z) + T.server_loci(callee, ep, sh)
        return cover, Calibration.beta(p), f"cli:{c}->{T.inst_names[callee]}/{T.ep_list[ep][1]}"

    def _metrics_group(self, key, NE, dec):
        T = self.topo
        ep = key % NE
        rest = key // NE
        callee = rest % T.n_inst
        c, g, z = dec(rest // T.n_inst)
        ch = T.inst_host[c] if c >= 0 else -1
        pc = T.path_class(ch, T.inst_host[callee], z)
        p = self.cal.p_metrics.get((ep, pc), 1e-3)
        cover = {x: 1.0 for x in T.transport_loci(c, callee, g, z) + T.server_loci(callee, ep, -1)}
        svc = T.svc_names[T.inst_svc[callee]]
        if svc in T.shard_replicas:
            tab = T.shard_replicas[svc]
            mine = [kk for kk in range(tab.shape[0]) if callee in tab[kk]]
            for kk in mine:
                w = 1.0 / len(mine)
                cover[f"{T.inst_names[callee]}.shard:{kk}"] = w
                cover[f"svc:{svc}.shard:{kk}"] = w
        for x, w in self._closure(callee, ep).items():
            cover[x] = 1.0 - (1.0 - cover.get(x, 0.0)) * (1.0 - w)
        return cover, Calibration.beta(p), f"met:{c}->{T.inst_names[callee]}/{T.ep_list[ep][1]}"

    def _add_probes(self, ev, tel):
        T, pr, cal = self.topo, tel.probes, self.cal
        if len(pr["t"]) == 0:
            return
        kind = pr["kind"].astype(int)
        src, dst, epa, name = pr["src"].astype(int), pr["dst"].astype(int), pr["ep"].astype(int), pr["name"].astype(int)
        bad = ~pr["ok"].astype(bool)
        key = ((kind * 64 + (src + 1)) * 1024 + dst) * 64 + (epa + 1)

        def describe(k):
            e = k % 64 - 1
            k //= 64
            dd = k % 1024
            k //= 1024
            ss = k % 64 - 1
            kd = k // 64
            beta = Calibration.beta(cal.p_probe.get(kd, 1e-3))
            if kd == PROBE_KUBELET:
                return T.kubelet_cover(dd), beta, f"kubelet:{T.inst_names[dd]}"
            if kd == PROBE_LB:
                return T.lb_probe_cover(ss, dd), beta, f"lbcheck:{T.zones[ss]}->{T.inst_names[dd]}"
            if kd == PROBE_PING:
                return T.network_loci(ss, dd), beta, f"ping:{T.hosts[ss]}->{T.hosts[dd]}"
            if kd == PROBE_HOSTBENCH:
                return [f"host:{T.hosts[dd]}.cpu"], beta, f"hostbench:{T.hosts[dd]}"
            if kd == PROBE_DEEP:
                return T.server_loci(dd, e, -1), beta, f"deep:{T.inst_names[dd]}/{T.ep_list[e][1]}"
            raise AssertionError(kd)

        self._add_grouped(ev, key, bad, describe, self._bins(pr["t"]))
