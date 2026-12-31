# Plan: one correction, tested on measured data only

Written and published before any test window below was scored with this code. A reviewer asked for five things: a
reference distribution that is justified under temporal dependence, estimated baselines and adaptive search; a validated
Flock; more than one application and machine; a separation of the statistical part from the application's later steps;
and a correction that other systems can use. No simulated data is used.

## The correction

For a component c that a localizer named, the likelihood gain of c given the other named components is divided by its
dispersion phi_c. This is the variance of c's score over independent *clusters* of trials, relative to the variance of
independent trials. Several groupings are used, and the least favourable one decides:

- time: bins of the window, at a fine and one or two coarser widths;
- observers: everything one observer (probe, traffic source) reported is one cluster.

The gain is compared with F(1, clusters - 1) at alpha / C, with alpha = 0.01 and C the number of distinguishable
components. A component that fails is dropped, one at a time. If no remaining component passes the test on its own
against the healthy state, nothing is named.

- *Dependence.* The test holds if the clusters of at least one grouping are independent. The largest of several p-values
  is valid if one of them is.
- *Adaptive search.* In a healthy window, a name needs one of C fixed single tests to fail at alpha / C. This bounds the
  chance by alpha for any search, however it picks its candidates.
- *Estimated baselines.* An observer's baseline error is the same in all its bins, so time bins cannot see it, but the
  grouping by observer does. Where there are too few observers, the variance of the baseline (window trials divided by
  calibration trials) is added.

`confirm` in `experiments/measured/clustered.py` is all another system needs: it takes a list of names and the counts.

## Data

| source | who measured | development | test | groupings |
|---|---|---|---|---|
| Internet outages (RIPE Atlas) | public probes | 16 outages, 168 quiet hours | 62 outages and their quiet hours | 4 min, 12 min, probe |
| Two applications (RCAEval RE2 and RE3 traces: Online Boutique and Train Ticket) | the RCAEval authors | first repetition of each fault (78 cases) | the other repetitions (162 cases) | 5 s, 30 s, 60 s |
| Hardware testbed (10 switches, 48 hosts) | the Flock authors | their tuning half (even seeds) | their test half (odd seeds) | flow, source host |
| Kubernetes cluster, third run | us | its 30 healthy windows and 13 faults for tuning | 50 healthy and 234 fault windows | 1 s, 3 s |

Two of the test sets are not new. The 62 outages were scored before with one outcome per probe and *hour*; here each
four-minute round counts. The cluster windows were scored before with the published version (time bins of 1 s only); they
are used here to separate the correction from the later steps. The test halves of the applications and of the hardware
traces have not been scored by us in any form.

An application window is six minutes. Healthy: the second half of the period before the injection, calibrated on the first
half. Fault: from the injection on, calibrated on the whole period before it.

## Systems

- Flock: the authors' own code (hardware traces, published parameters and the best of their full parameter grid on the
  development half by their own measure, the F-score), and our version, which allows a different baseline for every test. `flock_check.py` compares the two.
- Deepview, 007, and Rashomon's own search.
- TraceRCA and MicroRank in the code of the RCAEval benchmark, on the applications.

Each system runs without a correction, with the fine time bins only, and with the full correction. Its parameters come
from the development windows of the same source, or of the other sources (as in a place without labelled faults), by one
rule: the largest share of exact answers minus the share of healthy windows with a name. One rule turns components into
services for every system (`attribute`): the fewest services that touch every named component.

## Measures

1. **Healthy windows with a name**, and **exact answers** (the true cause and nothing else) in fault windows, with and
   without the correction, per source and system: exact McNemar tests, with Holm's correction over the eight tests that
   involve Flock (four sources, two measures; parameters from the same source; on the hardware the authors' code with its
   best parameters).
2. The range of both numbers over every parameter setting.
3. The share of single-component tests with p <= 0.05, 0.01 and 0.001 in quiet data, per grouping. Valid means at most
   the nominal share.
4. On the cluster: the same later steps (direct evidence and consolidation) for every system.
5. On the applications: the true service named first, against TraceRCA and MicroRank.

Outages that at most a few probes could see are not counted as misses (same rule as in `results/incidents/PLAN.md`), and
hours before the outages of the 2022 war in Ukraine are not counted as quiet. Link flaps delay both directions of a link,
which no system here models, so an exact answer is not possible there; precision and recall are reported for them.
Everything is reported, including where the correction costs exact answers.
