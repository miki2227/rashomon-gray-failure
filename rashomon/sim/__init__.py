"""Discrete-event-free, vectorised simulator of a multi-AZ microservice system.

It produces the telemetry a real deployment emits -- client-side and
server-side sidecar records joined by trace id, Kubernetes kubelet probes,
load-balancer health checks and optional synthetic probes -- under injected
gray failures with *physical* effects (5xx errors, hangs, fail-slow latency,
packet loss that causes TCP retransmission delays, client-side resource
exhaustion, crashes), plus realistic noise (baseline error rates, GC pauses,
network jitter), retries, timeouts and optional dependencies.
"""

from .topology import Topology
from .faults import Fault
from .engine import Engine, Telemetry

__all__ = ["Topology", "Fault", "Engine", "Telemetry"]
