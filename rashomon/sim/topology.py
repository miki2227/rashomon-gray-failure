"""Physical + logical topology and the fault-locus vocabulary.

Physical: 3 availability zones x 2 racks x 3 hosts; one load-balancer node per
zone; three external client populations.

Logical: an e-commerce style service graph (frontend, auth, catalog,
recommend, cart, order, payment, inventory, cache, db) whose endpoints have
static call trees (with optional calls, cache misses and sharded storage
reads/writes on a replicated database).

Fault loci (the vocabulary inference reasons over):
  instance level   {inst}.ep:{e} {inst}.srv {inst}.proc {inst}.health {inst}.cli {inst}.shard:{k}
  service level    svc:{s}.ep:{e} svc:{s}.cli edge:{s}->{d} svc:{s}.shard:{k}
  infrastructure   host:{h}.cpu nic:{h} tor:{r} zlink:{za}-{zb} zone:{z} lb:{z} ext:{g} prober:{z}
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

ZONES = ["a", "b", "c"]
RACKS_PER_ZONE = 2
HOSTS_PER_RACK = 3
EXT_GROUPS = ["isp1", "isp2", "isp3"]

# path classes
PC_SAMEHOST, PC_RACK, PC_ZONE, PC_XZONE, PC_EXT, PC_EXTX = range(6)
PC_NAMES = ["same-host", "same-rack", "same-zone", "cross-zone", "ext", "ext-xzone"]
PC_RTT_MS = np.array([0.05, 0.15, 0.35, 1.4, 25.3, 26.4])
PC_ELEMS = np.array([0, 3, 4, 5, 3, 4])  # network elements traversed


@dataclass(frozen=True)
class Call:
    service: str
    endpoint: str
    optional: bool = False
    prob: float = 1.0
    shard: bool = False


@dataclass(frozen=True)
class Endpoint:
    name: str
    median_ms: float
    sigma: float = 0.35
    base_err: float = 2e-4
    retry: bool = True
    timeout_ms: float = 1000.0
    children: tuple = ()


@dataclass
class ServiceSpec:
    name: str
    replicas: int
    endpoints: dict
    shards: int = 0
    rf: int = 0


def default_services() -> list:
    E, C = Endpoint, Call
    return [
        ServiceSpec("frontend", 3, {
            "home": E("home", 1.0, retry=False, timeout_ms=3000, children=(
                C("auth", "verify"), C("catalog", "search"), C("recommend", "recs", optional=True))),
            "product": E("product", 1.0, retry=False, timeout_ms=3000, children=(
                C("auth", "verify"), C("catalog", "get"), C("inventory", "check"),
                C("recommend", "recs", optional=True))),
            "cart": E("cart", 1.0, retry=False, timeout_ms=3000, children=(
                C("auth", "verify"), C("cart", "get"), C("cart", "add", prob=0.4))),
            "checkout": E("checkout", 1.5, retry=False, timeout_ms=3000, children=(
                C("auth", "verify"), C("cart", "get"), C("order", "create"))),
        }),
        ServiceSpec("auth", 3, {"verify": E("verify", 2.0, base_err=3e-4, timeout_ms=500)}),
        ServiceSpec("catalog", 3, {
            "get": E("get", 2.0, timeout_ms=800, children=(C("cache", "get"),)),
            "search": E("search", 6.0, sigma=0.45, timeout_ms=800),
        }),
        ServiceSpec("recommend", 2, {
            "recs": E("recs", 8.0, sigma=0.5, timeout_ms=800, children=(C("catalog", "search"),)),
        }),
        ServiceSpec("cart", 3, {
            "get": E("get", 2.0, timeout_ms=800, children=(C("db", "read", shard=True),)),
            "add": E("add", 3.0, retry=False, timeout_ms=1000, children=(C("db", "write", shard=True),)),
        }),
        ServiceSpec("order", 3, {
            "create": E("create", 4.0, retry=False, timeout_ms=2500, children=(
                C("inventory", "reserve"), C("payment", "charge"), C("db", "write", shard=True))),
        }),
        ServiceSpec("payment", 2, {"charge": E("charge", 12.0, sigma=0.4, base_err=2e-3, retry=False, timeout_ms=1500)}),
        ServiceSpec("inventory", 3, {
            "check": E("check", 2.0, timeout_ms=800, children=(C("db", "read", shard=True),)),
            "reserve": E("reserve", 3.0, retry=False, timeout_ms=1000, children=(C("db", "write", shard=True),)),
        }),
        ServiceSpec("cache", 3, {"get": E("get", 0.5, timeout_ms=300, children=(C("db", "read", shard=True, prob=0.3),))}),
        ServiceSpec("db", 4, {
            "read": E("read", 3.0, sigma=0.5, base_err=1e-4, timeout_ms=400),
            "write": E("write", 6.0, sigma=0.5, base_err=2e-4, retry=False, timeout_ms=800),
        }, shards=8, rf=2),
    ]


FE_MIX = {"home": 0.30, "product": 0.35, "cart": 0.20, "checkout": 0.15}


class Topology:
    def __init__(self, seed: int = 0, services=None, fe_mix=None, hosts_per_rack: int = HOSTS_PER_RACK):
        rng = np.random.default_rng(seed)
        self.services = services or default_services()
        self.fe_mix = fe_mix or FE_MIX
        # ---- physical
        self.zones = ZONES
        self.racks, self.rack_zone = [], []
        self.hosts, self.host_rack, self.host_zone = [], [], []
        for zi, z in enumerate(ZONES):
            for r in range(RACKS_PER_ZONE):
                rname = f"r-{z}{r}"
                self.racks.append(rname)
                self.rack_zone.append(zi)
                for h in range(hosts_per_rack):
                    self.hosts.append(f"h-{z}{r}{h}")
                    self.host_rack.append(len(self.racks) - 1)
                    self.host_zone.append(zi)
        self.host_rack = np.array(self.host_rack)
        self.host_zone = np.array(self.host_zone)
        self.rack_zone = np.array(self.rack_zone)
        # ---- logical
        self.svc_names = [s.name for s in self.services]
        self.svc_index = {s.name: i for i, s in enumerate(self.services)}
        self.spec = {s.name: s for s in self.services}
        self.ep_list = []  # global endpoint id -> (svc, ep)
        self.ep_gid = {}
        for s in self.services:
            for e in s.endpoints:
                self.ep_gid[(s.name, e)] = len(self.ep_list)
                self.ep_list.append((s.name, e))
        self.ep_svc = np.array([self.svc_index[s] for s, _ in self.ep_list])
        # ---- placement: spread replicas over zones, least-loaded host in zone (seeded tie-break)
        load = np.zeros(len(self.hosts), int)
        self.inst_names, self.inst_svc, self.inst_host = [], [], []
        self.svc_replicas = {}
        offset = 0
        for s in self.services:
            ids = []
            for r in range(s.replicas):
                zi = (r + offset) % len(ZONES)
                cand = np.where(self.host_zone == zi)[0]
                tie = rng.random(len(cand))
                h = cand[np.lexsort((tie, load[cand]))[0]]
                load[h] += 1
                ids.append(len(self.inst_names))
                self.inst_names.append(f"{s.name}-{r}")
                self.inst_svc.append(self.svc_index[s.name])
                self.inst_host.append(h)
            self.svc_replicas[s.name] = np.array(ids)
            offset += 1
        self.inst_svc = np.array(self.inst_svc)
        self.inst_host = np.array(self.inst_host)
        self.inst_rack = self.host_rack[self.inst_host]
        self.inst_zone = self.host_zone[self.inst_host]
        self.n_inst = len(self.inst_names)
        self.inst_index = {n: i for i, n in enumerate(self.inst_names)}
        # ---- shards on replicated storage
        self.shard_replicas = {}
        for s in self.services:
            if s.shards:
                reps = self.svc_replicas[s.name]
                tab = np.array([[reps[(k + j) % len(reps)] for j in range(s.rf)] for k in range(s.shards)])
                self.shard_replicas[s.name] = tab
        self.max_shards = max([s.shards for s in self.services] + [1])
        # ---- dependency edges & callers
        self.edges = set()
        for s in self.services:
            for ep in s.endpoints.values():
                for c in ep.children:
                    self.edges.add((s.name, c.service))
        self.callers = sorted({a for a, _ in self.edges})
        self.lb_zones = list(range(len(ZONES)))
        self._build_loci()

    # ------------------------------------------------------------------ loci
    def _build_loci(self):
        L = []
        for i, name in enumerate(self.inst_names):
            s = self.services[self.inst_svc[i]]
            for e in s.endpoints:
                L.append(f"{name}.ep:{e}")
            L += [f"{name}.srv", f"{name}.proc", f"{name}.health"]
            if s.name in self.callers:
                L.append(f"{name}.cli")
            if s.shards:
                for k in range(s.shards):
                    if i in self.shard_replicas[s.name][k]:
                        L.append(f"{name}.shard:{k}")
        for s in self.services:
            for e in s.endpoints:
                L.append(f"svc:{s.name}.ep:{e}")
            if s.name in self.callers:
                L.append(f"svc:{s.name}.cli")
            for k in range(s.shards):
                L.append(f"svc:{s.name}.shard:{k}")
        for a, b in sorted(self.edges):
            L.append(f"edge:{a}->{b}")
        for h in self.hosts:
            L += [f"host:{h}.cpu", f"nic:{h}"]
        for r in self.racks:
            L.append(f"tor:{r}")
        for i in range(len(ZONES)):
            for j in range(i + 1, len(ZONES)):
                L.append(f"zlink:{ZONES[i]}-{ZONES[j]}")
        for z in ZONES:
            L += [f"zone:{z}", f"lb:{z}", f"prober:{z}"]
        for g in EXT_GROUPS:
            L.append(f"ext:{g}")
        self.loci = L
        self.locus_index = {n: i for i, n in enumerate(L)}

    def pair_loci(self) -> list:
        """Optional finer vocabulary: one locus per (caller instance, callee instance) pair that can talk
        (per-peer pool/TLS/firewall state).  Observationally the same as caller A misreporting about B."""
        out = []
        for a, b in sorted(self.edges):
            ia = [i for i, x in enumerate(self.inst_svc) if self.svc_names[x] == a]
            ib = [i for i, x in enumerate(self.inst_svc) if self.svc_names[x] == b]
            out += [f"pair:{self.inst_names[i]}->{self.inst_names[j]}" for i in ia for j in ib]
        return out

    @staticmethod
    def zlink(za: int, zb: int) -> str:
        a, b = sorted((za, zb))
        return f"zlink:{ZONES[a]}-{ZONES[b]}"

    # ------------------------------------------------------------- covers
    def server_loci(self, inst: int, ep_gid: int, shard: int) -> list:
        name = self.inst_names[inst]
        svc, e = self.ep_list[ep_gid]
        h = self.inst_host[inst]
        out = [f"{name}.ep:{e}", f"{name}.srv", f"{name}.proc", f"svc:{svc}.ep:{e}",
               f"host:{self.hosts[h]}.cpu", f"zone:{ZONES[self.inst_zone[inst]]}"]
        if shard >= 0:
            out += [f"{name}.shard:{shard}", f"svc:{svc}.shard:{shard}"]
        return out

    def path_class(self, caller_host: int, callee_host: int, lb_zone: int = -1) -> int:
        if caller_host < 0:  # external via LB in lb_zone
            return PC_EXT if lb_zone == self.host_zone[callee_host] else PC_EXTX
        if caller_host == callee_host:
            return PC_SAMEHOST
        if self.host_rack[caller_host] == self.host_rack[callee_host]:
            return PC_RACK
        if self.host_zone[caller_host] == self.host_zone[callee_host]:
            return PC_ZONE
        return PC_XZONE

    def network_loci(self, caller_host: int, callee_host: int, lb_zone: int = -1) -> list:
        hv = callee_host
        if caller_host < 0:
            out = [f"lb:{ZONES[lb_zone]}"]
            if lb_zone != self.host_zone[hv]:
                out.append(self.zlink(lb_zone, self.host_zone[hv]))
            return out + [f"tor:{self.racks[self.host_rack[hv]]}", f"nic:{self.hosts[hv]}"]
        hu = caller_host
        if hu == hv:
            return []
        out = [f"nic:{self.hosts[hu]}", f"tor:{self.racks[self.host_rack[hu]]}"]
        if self.host_rack[hu] != self.host_rack[hv]:
            if self.host_zone[hu] != self.host_zone[hv]:
                out.append(self.zlink(self.host_zone[hu], self.host_zone[hv]))
            out.append(f"tor:{self.racks[self.host_rack[hv]]}")
        out.append(f"nic:{self.hosts[hv]}")
        return out

    def transport_loci(self, caller: int, callee: int, ext_g: int = -1, lb_zone: int = -1) -> list:
        hv = self.inst_host[callee]
        if caller < 0:
            return [f"ext:{EXT_GROUPS[ext_g]}"] + self.network_loci(-1, hv, lb_zone)
        cname = self.inst_names[caller]
        csvc = self.svc_names[self.inst_svc[caller]]
        dsvc = self.svc_names[self.inst_svc[callee]]
        out = [f"{cname}.cli", f"svc:{csvc}.cli", f"edge:{csvc}->{dsvc}"]
        return out + self.network_loci(self.inst_host[caller], hv)

    def kubelet_cover(self, inst: int) -> list:
        n = self.inst_names[inst]
        return [f"{n}.health", f"{n}.proc"]

    def lb_probe_cover(self, lb_zone: int, inst: int) -> list:
        n = self.inst_names[inst]
        return self.network_loci(-1, self.inst_host[inst], lb_zone) + [f"{n}.health", f"{n}.proc"]

    # synthetic probes usable by the planner
    def probe_catalog(self) -> dict:
        cat = {}
        for a in range(len(self.hosts)):
            for b in range(len(self.hosts)):
                if a != b:
                    cat[f"ping:{self.hosts[a]}->{self.hosts[b]}"] = self.network_loci(a, b)
            cat[f"hostbench:{self.hosts[a]}"] = [f"host:{self.hosts[a]}.cpu"]
        for i, name in enumerate(self.inst_names):
            # node-local liveness probe at 1/s (the kubelet's default is every 10 s)
            cat[f"liveness:{name}"] = self.kubelet_cover(i)
            s = self.services[self.inst_svc[i]]
            for e in s.endpoints:
                g = self.ep_gid[(s.name, e)]
                # local deep health check: exercises the handler without dependencies
                cat[f"deepcheck:{name}/{e}"] = [x for x in self.server_loci(i, g, -1)]
        return cat

    # --------------------------------------------------------- closure (no traces)
    def closure(self, inst: int, ep_gid: int, _depth: int = 0) -> dict:
        """Expected probability that a request to (inst, endpoint) exercises each downstream locus."""
        svc, e = self.ep_list[ep_gid]
        spec = self.spec[svc].endpoints[e]
        acc: dict[str, float] = {}

        def add(name, p):
            acc[name] = 1.0 - (1.0 - acc.get(name, 0.0)) * (1.0 - p)

        for c in spec.children:
            cg = self.ep_gid[(c.service, c.endpoint)]
            if c.shard:
                tab = self.shard_replicas[c.service]
                nsh = tab.shape[0]
                choices = []
                for k in range(nsh):
                    reps = tab[k] if self.spec[c.service].endpoints[c.endpoint].retry else tab[k][:1]
                    for r in reps:
                        choices.append((r, k, c.prob / nsh / len(reps)))
            else:
                reps = self.svc_replicas[c.service]
                choices = [(r, -1, c.prob / len(reps)) for r in reps]
            for r, k, p in choices:
                for name in self.transport_loci(inst, r) + self.server_loci(r, cg, k):
                    add(name, p)
                if _depth < 6:
                    for name, w in self.closure(r, cg, _depth + 1).items():
                        add(name, p * w)
        return acc
