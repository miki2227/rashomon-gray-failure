"""Vectorised request-level simulator.

Every external request enters through a zonal load balancer, hits a frontend
replica and fans out through the endpoint's static call tree.  For each RPC
*attempt* we record what a service mesh would record:

  client side : caller, callee, endpoint, shard, attempt, client-observed
                outcome (error/timeout) and duration
  server side : server-observed processing time (self + children) and status
  trace       : child spans (so propagated errors / slow children are visible)

Physics:
  * network round trip = base RTT(path class) x jitter + 200 ms TCP RTO per lost
    packet (4 packet traversals per RPC; each element on the path loses
    packets with its drop probability)
  * server self time = lognormal(median, sigma) + wait for an in-progress GC
    pause (Poisson pauses per instance), x `mult` under fail-slow faults
  * timeouts at the caller, one retry to a different replica for idempotent
    endpoints, required vs optional children, client-side local failures.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .faults import CLIENT_KINDS, NET_KINDS, SERVER_KINDS, Fault
from .topology import (
    EXT_GROUPS,
    PC_ELEMS,
    PC_EXT,
    PC_EXTX,
    PC_RACK,
    PC_RTT_MS,
    PC_SAMEHOST,
    PC_XZONE,
    PC_ZONE,
    Call,
    Topology,
)

SPAN_FIELDS = [
    "req", "t", "depth", "callee", "ep", "shard", "caller", "ext_g", "lb_z", "attempt", "pc",
    "cli_fail", "refused", "hung", "srv_err", "child_fail", "t_net", "t_self", "t_child",
    "lat", "client_err", "timed_out", "optional", "final", "timeout",
]

PROBE_KUBELET, PROBE_LB, PROBE_PING, PROBE_HOSTBENCH, PROBE_DEEP = range(5)


@dataclass
class Telemetry:
    spans: dict
    probes: dict
    requests: dict
    t0: float
    t1: float
    probe_names: list

    def window(self, a: float, b: float) -> "Telemetry":
        sm = (self.spans["t"] >= a) & (self.spans["t"] < b)
        pm = (self.probes["t"] >= a) & (self.probes["t"] < b)
        rm = (self.requests["t"] >= a) & (self.requests["t"] < b)
        return Telemetry(
            spans={k: v[sm] for k, v in self.spans.items()},
            probes={k: v[pm] for k, v in self.probes.items()},
            requests={k: v[rm] for k, v in self.requests.items()},
            t0=a, t1=b, probe_names=self.probe_names,
        )


class Engine:
    def __init__(
        self,
        topo: Topology,
        faults=(),
        seed: int = 0,
        gc_rate: float = 1 / 15.0,
        gc_mean_ms: float = 60.0,
        gc_max_ms: float = 600.0,
        base_loss: float = 1e-5,
        rto_ms: float = 200.0,
        jitter: float = 0.25,
    ):
        self.topo = topo
        self.faults = [f.bind(topo) for f in faults]
        self.rng = np.random.default_rng(seed)
        self.gc_rate, self.gc_mean_ms, self.gc_max_ms = gc_rate, gc_mean_ms, gc_max_ms
        self.base_loss, self.rto_ms, self.jitter = base_loss, rto_ms, jitter
        self.srv_faults = [f for f in self.faults if f.kind in SERVER_KINDS]
        self.cli_faults = [f for f in self.faults if f.kind in CLIENT_KINDS]
        self.net_faults = [f for f in self.faults if f.kind in NET_KINDS]
        self.health_faults = [f for f in self.faults if f.kind == "inst_health"]
        self.crash_faults = [f for f in self.faults if f.kind == "inst_proc"]

    # ------------------------------------------------------------ GC pauses
    def _make_pauses(self, t0: float, t1: float):
        self.pauses = []
        for _ in range(self.topo.n_inst):
            n = self.rng.poisson(self.gc_rate * (t1 - t0 + 20)) + 1
            st = np.sort(self.rng.uniform(t0 - 5, t1 + 15, n))
            du = np.minimum(self.rng.exponential(self.gc_mean_ms, n), self.gc_max_ms) / 1000.0
            self.pauses.append((st, st + du))

    def _pause_wait_ms(self, inst: np.ndarray, t: np.ndarray) -> np.ndarray:
        out = np.zeros(len(t))
        for i in np.unique(inst):
            m = inst == i
            st, en = self.pauses[i]
            j = np.searchsorted(st, t[m], side="right") - 1
            jj = np.maximum(j, 0)
            inside = (j >= 0) & (t[m] < en[jj])
            out[m] = np.where(inside, (en[jj] - t[m]) * 1000.0, 0.0)
        return out

    # ------------------------------------------------------------- network
    def _path(self, caller_host, callee_host, lb_z):
        T = self.topo
        ext = caller_host < 0
        ch = np.maximum(caller_host, 0)
        same_host = ~ext & (caller_host == callee_host)
        c_rack = np.where(ext, -1, T.host_rack[ch])
        c_zone = np.where(ext, lb_z, T.host_zone[ch])
        v_rack = T.host_rack[callee_host]
        v_zone = T.host_zone[callee_host]
        pc = np.full(len(callee_host), PC_XZONE)
        pc = np.where(~ext & (c_zone == v_zone), PC_ZONE, pc)
        pc = np.where(~ext & (c_rack == v_rack), PC_RACK, pc)
        pc = np.where(same_host, PC_SAMEHOST, pc)
        pc = np.where(ext, np.where(lb_z == v_zone, PC_EXT, PC_EXTX), pc)
        return pc, ext, same_host, c_rack, c_zone, v_rack, v_zone

    def _net(self, caller_host, callee_host, lb_z, t, internet=True):
        pc, ext, same_host, c_rack, c_zone, v_rack, v_zone = self._path(caller_host, callee_host, lb_z)
        rtt = PC_RTT_MS[pc].copy()
        if not internet:
            rtt = np.where(ext, rtt - 25.0, rtt)
        base = rtt * self.rng.lognormal(0.0, self.jitter, len(t))
        n_el = PC_ELEMS[pc]
        survive = (1.0 - self.base_loss) ** n_el
        for f in self.net_faults:
            if f.kind == "nic":
                m = ~same_host & ((caller_host == f.p["host"]) | (callee_host == f.p["host"]))
            elif f.kind == "tor":
                m = ~same_host & ((c_rack == f.p["rack"]) | (v_rack == f.p["rack"]))
            elif f.kind == "zlink":
                m = (c_zone != v_zone) & (
                    ((c_zone == f.p["za"]) & (v_zone == f.p["zb"])) | ((c_zone == f.p["zb"]) & (v_zone == f.p["za"]))
                )
            else:  # lb
                m = ext & (lb_z == f.p["zone"])
            m &= f.active(t)
            survive = np.where(m, survive * (1.0 - f.drop), survive)
        losses = self.rng.binomial(4, 1.0 - survive)
        delay = self.rto_ms * losses * (1.0 + 0.5 * np.maximum(losses - 1, 0))
        return base + delay, pc

    # -------------------------------------------------------------- server
    def _srv_mask(self, f: Fault, callee, ep, shard):
        T, p = self.topo, f.p
        k = f.kind
        if k == "inst_ep":
            return (callee == p["inst"]) & (ep == p["ep"])
        if k in ("inst_srv", "inst_proc"):
            return callee == p["inst"]
        if k == "inst_shard":
            return (callee == p["inst"]) & (shard == p["shard"])
        if k == "svc_ep":
            return ep == p["ep"]
        if k == "svc_shard":
            return (T.inst_svc[callee] == p["svc"]) & (shard == p["shard"])
        if k == "host_cpu":
            return T.inst_host[callee] == p["host"]
        if k == "zone":
            return T.inst_zone[callee] == p["zone"]
        raise AssertionError(k)

    def _server(self, callee, ep_gid, shard, t, median, sigma, base_err):
        n = len(t)
        rng = self.rng
        base = median * rng.lognormal(0.0, sigma, n)
        err = rng.random(n) < base_err
        hung = np.zeros(n, bool)
        refused = np.zeros(n, bool)
        for f in self.srv_faults:
            m = self._srv_mask(f, callee, ep_gid, shard) & f.active(t)
            if not m.any():
                continue
            if f.mode == "crash":
                refused |= m
                continue
            q = f.q * f.p["u"][callee] if "u" in f.p else f.q  # heterogeneous impact across consumers
            hit = m & (rng.random(n) < q)
            if f.mode == "slow":
                base = np.where(hit, base * f.mult, base)
            elif f.mode == "error":
                err |= hit
            elif f.mode == "hang":
                hung |= hit
        t_self = base + self._pause_wait_ms(callee, t)
        return t_self, err & ~refused, hung & ~refused, refused

    def _client(self, caller, ext_g, callee, t):
        T = self.topo
        n = len(t)
        fail = np.zeros(n, bool)
        inst = caller >= 0
        csvc = np.where(inst, T.inst_svc[np.maximum(caller, 0)], -1)
        for f in self.cli_faults:
            p = f.p
            if f.kind == "inst_cli":
                m = caller == p["inst"]
            elif f.kind == "svc_cli":
                m = csvc == p["svc"]
            elif f.kind == "edge":
                m = (csvc == p["svc"]) & (T.inst_svc[callee] == p["dst"])
            elif f.kind == "pair":
                m = (caller == p["src"]) & (callee == p["dst"])
            else:  # ext
                m = ~inst & (ext_g == p["g"])
            m &= f.active(t)
            fail |= m & (self.rng.random(n) < f.q)
        return fail

    def _choose(self, svc: str, shard, prev, primary_only: bool):
        T, rng = self.topo, self.rng
        n = len(prev)
        if svc in T.shard_replicas:
            tab = T.shard_replicas[svc]
            if primary_only:
                return tab[shard, 0]
            col = rng.integers(0, tab.shape[1], n)
            pick = tab[shard, col]
            again = pick == prev
            col = np.where(again, (col + 1) % tab.shape[1], col)
            return tab[shard, col]
        reps = T.svc_replicas[svc]
        r = len(reps)
        idx = rng.integers(0, r, n)
        if r > 1:
            again = reps[idx] == prev
            idx = np.where(again, (idx + 1 + rng.integers(0, r - 1, n)) % r, idx)
        return reps[idx]

    # ----------------------------------------------------------- execution
    def _exec(self, node: Call, t, caller, ext_g, lb_z, req, depth):
        T, rng = self.topo, self.rng
        N = len(t)
        spec = T.spec[node.service].endpoints[node.endpoint]
        egid = T.ep_gid[(node.service, node.endpoint)]
        nsh = T.spec[node.service].shards
        shard = rng.integers(0, nsh, N) if node.shard else np.full(N, -1)
        max_att = 2 if spec.retry else 1
        err = np.ones(N, bool)
        total = np.zeros(N)
        prev = np.full(N, -1)
        todo = np.arange(N)
        for att in range(max_att):
            if len(todo) == 0:
                break
            n = len(todo)
            tt = t[todo] + total[todo] / 1000.0
            cl = caller[todo]
            eg, lz = ext_g[todo], lb_z[todo]
            sh = shard[todo]
            callee = self._choose(node.service, np.maximum(sh, 0), prev[todo], primary_only=not spec.retry)
            cli_fail = self._client(cl, eg, callee, tt)
            caller_host = np.where(cl >= 0, T.inst_host[np.maximum(cl, 0)], -1)
            t_net, pc = self._net(caller_host, T.inst_host[callee], lz, tt)
            t_arr = tt + 0.5 * t_net / 1000.0
            t_self, srv_err, hung, refused = self._server(callee, egid, sh, t_arr, spec.median_ms, spec.sigma, spec.base_err)
            go = ~cli_fail & ~refused & ~hung & ~srv_err
            t_child = np.zeros(n)
            child_fail = np.zeros(n, bool)
            for ch in spec.children:
                sel = go & ~child_fail
                if ch.prob < 1.0:
                    sel &= rng.random(n) < ch.prob
                if not sel.any():
                    continue
                si = np.where(sel)[0]
                c_err, c_lat = self._exec(
                    ch, t_arr[si] + (t_self[si] + t_child[si]) / 1000.0, callee[si],
                    eg[si], lz[si], req[todo][si], depth + 1,
                )
                t_child[si] += c_lat
                if not ch.optional:
                    child_fail[si] |= c_err
            server_err = refused | srv_err | child_fail
            lat = t_net + t_self + t_child
            lat = np.where(refused, t_net + 0.1, lat)
            lat = np.where(cli_fail, 0.2, lat)
            lat = np.where(hung, np.inf, lat)
            timed_out = ~cli_fail & (lat > spec.timeout_ms)
            lat = np.minimum(lat, spec.timeout_ms)
            client_err = cli_fail | server_err | timed_out
            final = ~client_err | (att == max_att - 1)
            self._spans.append(dict(
                req=req[todo], t=tt, depth=np.full(n, depth), callee=callee, ep=np.full(n, egid), shard=sh,
                caller=cl, ext_g=eg, lb_z=lz, attempt=np.full(n, att), pc=pc,
                cli_fail=cli_fail, refused=refused, hung=hung, srv_err=srv_err, child_fail=child_fail,
                t_net=t_net, t_self=np.where(hung, np.inf, t_self), t_child=t_child, lat=lat,
                client_err=client_err, timed_out=timed_out, optional=np.full(n, node.optional),
                final=final, timeout=np.full(n, spec.timeout_ms),
            ))
            total[todo] += lat
            err[todo] = client_err
            prev[todo] = callee
            todo = todo[client_err]
        return err, total

    def run(self, t0: float, t1: float, rate: float, probes=None, probe_period: float = 1.0,
            kubelet_period: float = 10.0, lb_period: float = 5.0) -> Telemetry:
        T, rng = self.topo, self.rng
        self._make_pauses(t0, t1)
        self._spans = []
        N = rng.poisson(rate * (t1 - t0))
        t = np.sort(rng.uniform(t0, t1, N))
        ext_g = rng.integers(0, len(EXT_GROUPS), N)
        lb_z = rng.integers(0, len(T.zones), N)
        eps = list(T.fe_mix)
        which = rng.choice(len(eps), N, p=np.array([T.fe_mix[e] for e in eps]))
        req = np.arange(N)
        u_err = np.zeros(N, bool)
        u_lat = np.zeros(N)
        for i, e in enumerate(eps):
            m = which == i
            if not m.any():
                continue
            er, la = self._exec(Call("frontend", e), t[m], np.full(m.sum(), -1), ext_g[m], lb_z[m], req[m], 0)
            u_err[m], u_lat[m] = er, la + 0.0
        spans = {k: np.concatenate([s[k] for s in self._spans]) for k in SPAN_FIELDS} if self._spans else \
            {k: np.zeros(0) for k in SPAN_FIELDS}
        requests = dict(t=t, ext_g=ext_g, lb_z=lb_z, fe_ep=which, err=u_err, lat=u_lat)
        probes_out, names = self._run_probes(t0, t1, probes or [], probe_period, kubelet_period, lb_period)
        return Telemetry(spans=spans, probes=probes_out, requests=requests, t0=t0, t1=t1, probe_names=names)

    # --------------------------------------------------------------- probes
    def _health_ok(self, inst, t):
        ok = np.ones(len(t), bool)
        for f in self.crash_faults:
            ok &= ~((inst == f.p["inst"]) & f.active(t))
        for f in self.health_faults:
            ok &= ~((inst == f.p["inst"]) & f.active(t) & (self.rng.random(len(t)) < f.q))
        return ok

    def _run_probes(self, t0, t1, probe_names, period, kubelet_period, lb_period):
        T, rng = self.topo, self.rng
        rec = {k: [] for k in ("kind", "t", "src", "dst", "ep", "ok", "name")}

        def push(kind, t, src, dst, ep, ok, name):
            n = len(t)
            rec["kind"].append(np.full(n, kind)); rec["t"].append(t); rec["src"].append(np.broadcast_to(src, n).copy())
            rec["dst"].append(np.broadcast_to(dst, n).copy()); rec["ep"].append(np.broadcast_to(ep, n).copy())
            rec["ok"].append(ok); rec["name"].append(np.full(n, name))

        # kubelet liveness/readiness: local to the node -> covers only health + process
        for i in range(T.n_inst):
            ts = np.arange(t0 + rng.uniform(0, kubelet_period), t1, kubelet_period)
            push(PROBE_KUBELET, ts, -1, i, -1, self._health_ok(np.full(len(ts), i), ts), -1)
        # load balancer health checks of frontend replicas (timeout 2 s)
        for z in range(len(T.zones)):
            for i in T.svc_replicas["frontend"]:
                ts = np.arange(t0 + rng.uniform(0, lb_period), t1, lb_period)
                tn, _ = self._net(np.full(len(ts), -1), np.full(len(ts), T.inst_host[i]), np.full(len(ts), z), ts, internet=False)
                ok = self._health_ok(np.full(len(ts), i), ts) & (tn + 1.0 < 2000.0)
                push(PROBE_LB, ts, z, i, -1, ok, -1)
        # planner-selected synthetic probes
        for pi, name in enumerate(probe_names):
            ts = np.arange(t0 + rng.uniform(0, period), t1, period)
            n = len(ts)
            kind, arg = name.split(":", 1)
            if kind == "ping":
                a, b = arg.split("->")
                ha, hb = T.hosts.index(a), T.hosts.index(b)
                tn, _ = self._net(np.full(n, ha), np.full(n, hb), np.full(n, -1), ts)
                push(PROBE_PING, ts, ha, hb, -1, tn < 50.0, pi)
            elif kind == "hostbench":
                h = T.hosts.index(arg)
                ok = np.ones(n, bool)
                for f in self.srv_faults:
                    if f.kind == "host_cpu" and f.p["host"] == h:
                        ok &= ~(f.active(ts) & (rng.random(n) < f.q))
                push(PROBE_HOSTBENCH, ts, -1, h, -1, ok, pi)
            elif kind == "deepcheck":
                iname, e = arg.split("/")
                i = T.inst_index[iname]
                svc = T.svc_names[T.inst_svc[i]]
                g = T.ep_gid[(svc, e)]
                spec = T.spec[svc].endpoints[e]
                inst = np.full(n, i)
                t_self, err, hung, refused = self._server(inst, g, np.full(n, -1), ts, spec.median_ms, spec.sigma, 0.0)
                ok = ~err & ~hung & ~refused & (t_self < 8.0 * spec.median_ms)
                push(PROBE_DEEP, ts, -1, i, g, ok, pi)
            elif kind == "liveness":
                # fast node-local liveness probe (same semantics as the kubelet probe, higher rate)
                i = T.inst_index[arg]
                push(PROBE_KUBELET, ts, -1, i, -1, self._health_ok(np.full(n, i), ts), pi)
            else:
                raise ValueError(name)
        probes = {k: (np.concatenate(v) if v else np.zeros(0)) for k, v in rec.items()}
        return probes, list(probe_names)
