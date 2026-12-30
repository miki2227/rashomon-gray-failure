"""Gray-failure injection with physical effects.

A Fault targets one locus and has a *mode*:
  error   - affected operations fail with probability q (5xx / local exception)
  hang    - affected requests never get a response (client times out) w.p. q
  slow    - affected processing is multiplied by `mult` w.p. q (fail-slow)
  drop    - network element loses each packet w.p. `drop` (TCP retransmit delays)
  crash   - process down: connections refused, health probes fail (fail-stop)
  health  - health endpoint fails w.p. q while the data path is fine
Intermittent faults alternate `on` seconds active / `off` seconds inactive.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from .topology import EXT_GROUPS, ZONES, Topology

ALLOWED = {
    "inst_ep": {"error", "slow"},
    "inst_srv": {"hang", "slow", "error"},
    "inst_proc": {"crash"},
    "inst_health": {"health"},
    "inst_cli": {"error"},
    "inst_shard": {"error", "slow"},
    "svc_ep": {"error", "slow"},
    "svc_cli": {"error"},
    "edge": {"error"},
    "svc_shard": {"error", "slow"},
    "host_cpu": {"slow"},
    "nic": {"drop"},
    "tor": {"drop"},
    "zlink": {"drop"},
    "lb": {"drop"},
    "zone": {"slow"},
    "ext": {"error"},
    "pair": {"error"},  # OUT-OF-VOCABULARY on purpose: one caller instance -> one callee instance
}
SERVER_KINDS = {"inst_ep", "inst_srv", "inst_proc", "inst_shard", "svc_ep", "svc_shard", "host_cpu", "zone"}
CLIENT_KINDS = {"inst_cli", "svc_cli", "edge", "ext", "pair"}
NET_KINDS = {"nic", "tor", "zlink", "lb"}


@dataclass
class Fault:
    locus: str
    mode: str
    q: float = 1.0
    mult: float = 15.0
    drop: float = 0.0
    t_on: float = 0.0
    t_off: float = float("inf")
    on: float | None = None  # intermittent: seconds on
    off: float | None = None  # intermittent: seconds off
    het: float = 0.0  # host_cpu only: consumer-specific impact, q_i = q * (1 - het * U_i), U_i ~ U(0, 1) per instance
    het_seed: int = 0
    kind: str = field(default="", init=False)
    p: dict = field(default_factory=dict, init=False)

    def bind(self, topo: Topology) -> "Fault":
        loc = self.locus
        p = {}
        if m := re.fullmatch(r"svc:([\w-]+)\.ep:(\w+)", loc):
            kind = "svc_ep"; p["svc"] = topo.svc_index[m[1]]; p["ep"] = topo.ep_gid[(m[1], m[2])]
        elif m := re.fullmatch(r"svc:([\w-]+)\.cli", loc):
            kind = "svc_cli"; p["svc"] = topo.svc_index[m[1]]
        elif m := re.fullmatch(r"svc:([\w-]+)\.shard:(\d+)", loc):
            kind = "svc_shard"; p["svc"] = topo.svc_index[m[1]]; p["shard"] = int(m[2])
        elif m := re.fullmatch(r"edge:([\w-]+)->([\w-]+)", loc):
            kind = "edge"; p["svc"] = topo.svc_index[m[1]]; p["dst"] = topo.svc_index[m[2]]
        elif m := re.fullmatch(r"host:([\w-]+)\.cpu", loc):
            kind = "host_cpu"; p["host"] = topo.hosts.index(m[1])
        elif m := re.fullmatch(r"nic:([\w-]+)", loc):
            kind = "nic"; p["host"] = topo.hosts.index(m[1])
        elif m := re.fullmatch(r"tor:([\w-]+)", loc):
            kind = "tor"; p["rack"] = topo.racks.index(m[1])
        elif m := re.fullmatch(r"zlink:(\w)-(\w)", loc):
            kind = "zlink"; p["za"] = ZONES.index(m[1]); p["zb"] = ZONES.index(m[2])
        elif m := re.fullmatch(r"zone:(\w)", loc):
            kind = "zone"; p["zone"] = ZONES.index(m[1])
        elif m := re.fullmatch(r"lb:(\w)", loc):
            kind = "lb"; p["zone"] = ZONES.index(m[1])
        elif m := re.fullmatch(r"pair:([\w]+-\d+)->([\w]+-\d+)", loc):
            kind = "pair"; p["src"] = topo.inst_index[m[1]]; p["dst"] = topo.inst_index[m[2]]
        elif m := re.fullmatch(r"ext:(\w+)", loc):
            kind = "ext"; p["g"] = EXT_GROUPS.index(m[1])
        elif m := re.fullmatch(r"([\w]+-\d+)\.(ep:(\w+)|srv|proc|health|cli|shard:(\d+))", loc):
            inst = topo.inst_index[m[1]]
            p["inst"] = inst
            tail = m[2]
            if tail.startswith("ep:"):
                kind = "inst_ep"; p["ep"] = topo.ep_gid[(topo.svc_names[topo.inst_svc[inst]], m[3])]
            elif tail.startswith("shard:"):
                kind = "inst_shard"; p["shard"] = int(m[4])
            else:
                kind = "inst_" + tail
        else:
            raise ValueError(f"cannot parse locus {loc!r}")
        if self.mode not in ALLOWED[kind]:
            raise ValueError(f"mode {self.mode} not allowed for {kind}")
        if self.het > 0:
            if kind != "host_cpu":
                raise ValueError("het is only modelled for host_cpu")
            u = np.random.default_rng(self.het_seed).random(topo.n_inst)
            p["u"] = np.clip(1.0 - self.het * u, 0.0, 1.0)
        self.kind, self.p = kind, p
        return self

    def active(self, t: np.ndarray) -> np.ndarray:
        a = (t >= self.t_on) & (t < self.t_off)
        if self.on is not None and self.off is not None:
            a &= ((t - self.t_on) % (self.on + self.off)) < self.on
        return a
