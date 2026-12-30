"""End-to-end scenario: healthy history -> calibration -> faulty window -> evidence."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..infer import apply_dispersion, calibrate_dispersion, estimate_dispersion, history_dispersion
from .engine import Engine, Telemetry
from .faults import Fault
from .observe import Calibration, Observer, calibrate
from .topology import Topology


def truth_theta(f: Fault) -> float:
    if f.mode == "drop":
        return float(-4.0 * np.log1p(-f.drop))
    return float(-np.log1p(-min(f.q, 0.999)))


@dataclass
class Scenario:
    topo: Topology
    cal: Calibration
    observer: Observer
    history: Telemetry
    test: Telemetry
    faults: list
    window: float
    cal_s: float = 120.0
    n_phi: int = 4
    phis: dict = field(default_factory=dict)
    _healthy: dict = field(default_factory=dict)

    @property
    def phi(self) -> dict:
        return self.phis.get("mesh", {})

    @property
    def truth(self) -> dict:
        out = {}
        for f in self.faults:
            out[f.locus] = out.get(f.locus, 0.0) + truth_theta(f)
        return out

    def raw_design(self, mode="mesh", probes=True, tel=None):
        return self.observer.design(tel or self.test, mode, probes)

    def design(self, mode="mesh", probes=True, tel=None):
        """Evidence for the faulty window with per-family quasi-likelihood dispersion applied."""
        if mode not in self.phis:
            self.phis[mode] = estimate_dispersion(self.healthy(mode))
        return apply_dispersion(self.raw_design(mode, probes, tel), self.phis[mode])

    def healthy(self, mode="mesh"):
        if mode not in self._healthy:
            W, c0 = self.window, self.cal_s
            self._healthy[mode] = [self.observer.design(self.history.window(c0 + i * W, c0 + (i + 1) * W), mode)
                                   for i in range(self.n_phi)]
        return self._healthy[mode]

    def design_with(self, observer: Observer, mode="mesh", probes=True, tel=None, global_phi=False):
        """Evidence through an alternative observer (vocabulary / coarsening ablations)."""
        key = (id(observer), mode, global_phi)
        if key not in self._healthy:
            W, c0 = self.window, self.cal_s
            hd = [observer.design(self.history.window(c0 + i * W, c0 + (i + 1) * W), mode, probes)
                  for i in range(self.n_phi)]
            if global_phi:
                phis = {"*": calibrate_dispersion(hd)}
            else:
                phis = estimate_dispersion(hd)
            self._healthy[key] = phis
        phis = self._healthy[key]
        raw = observer.design(tel or self.test, mode, probes)
        if global_phi:
            fam = phis["*"]
            return apply_dispersion(raw, {"*": fam}, family_of=lambda _l: "*")
        return apply_dispersion(raw, phis)

    def history_dispersion(self, mode="mesh", observer: Observer | None = None) -> dict:
        """Tier-2 per-locus null dispersion from the whole healthy history (1 s bins)."""
        obs = observer or self.observer
        key = ("hist", id(obs), mode)
        if key not in self._healthy:
            self._healthy[key] = history_dispersion(obs.design(self.history, mode))
        return self._healthy[key]

    def user_impact(self) -> dict:
        r = self.test.requests
        bad = r["err"] | (r["lat"] > 1000.0)
        return dict(error_rate=float(r["err"].mean()), slo_violation=float(bad.mean()),
                    p99_ms=float(np.percentile(r["lat"], 99)) if len(r["lat"]) else 0.0)


def build(seed: int, faults=(), rate: float = 200.0, window: float = 30.0, cal_s: float = 120.0,
          n_phi: int = 4, mode: str = "mesh", probes=None, topo: Topology | None = None,
          vocab=None, engine_kw=None, bin_s: float = 1.0) -> Scenario:
    topo = topo or Topology(seed=1)
    engine_kw = engine_kw or {}
    hist = Engine(topo, [], seed=seed, **engine_kw).run(0.0, cal_s + n_phi * window, rate, probes=probes)
    cal = calibrate(topo, hist.window(0.0, cal_s))
    obs = Observer(topo, cal, vocab=vocab, bin_s=bin_s)
    test = Engine(topo, list(faults), seed=seed + 7919, **engine_kw).run(0.0, window, rate, probes=probes)
    sc = Scenario(topo=topo, cal=cal, observer=obs, history=hist, test=test, faults=list(faults),
                  window=window, cal_s=cal_s, n_phi=n_phi)
    sc.phis[mode] = estimate_dispersion(sc.healthy(mode))
    return sc
