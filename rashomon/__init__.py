"""Rashomon: calibrated, graph-based localization of gray (partial) failures.

The Rashomon effect is the situation where several witnesses give contradictory
accounts of the same event.  Gray failures produce exactly that: a health
checker says a server is fine, some clients say it is failing, the server's own
metrics say it is fine, and an upstream service blames an intermediate hop.

This package treats every observation (an RPC seen by a client sidecar, a
server-side span, a health probe, a synthetic probe) as a Bernoulli *test*
whose outcome depends on a known *cover set* of fault loci (the sub-functions,
hosts, links and observer-side components the operation exercised).  Conflicts
between observers are not voted away; they are *explained* jointly by the
sparsest set of partially-failed loci under an exact binomial likelihood.

Public API
----------
Evidence / Design      -- containers for grouped tests (evidence graph)
Rashomon               -- the inference engine (diagnose a Design)
identify               -- identifiability analysis and probe planning
"""

from .evidence import Evidence, Design
from .infer import Rashomon, Diagnosis, Finding, calibrate_dispersion
from . import identify

__all__ = [
    "Evidence",
    "Design",
    "Rashomon",
    "Diagnosis",
    "Finding",
    "calibrate_dispersion",
    "identify",
]
