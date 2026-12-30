# Rashomon: finding gray failures when observers disagree

[![tests](https://github.com/miki2227/rashomon-gray-failure/actions/workflows/tests.yml/badge.svg)](https://github.com/miki2227/rashomon-gray-failure/actions/workflows/tests.yml)

A server can pass every health check while failing real users. This is a
[gray failure](https://www.microsoft.com/en-us/research/publication/gray-failure-achilles-heel-cloud-scale-systems/):
the load balancer, the kubelet, the server's own metrics and each client see different parts of the
system, and they disagree about its health.

Rashomon does not vote on who is right. It treats every observation (an RPC as the caller saw it, the
same RPC as the callee saw it, a health probe) as a *test* that exercised a known set of components.
It then finds the smallest set of component faults that explains **all** the observations together,
with a statistical test that controls false alarms even when errors arrive in bursts.

```
Rashomon diagnosis: 1 finding(s), 0 unexplained anomaly group(s); 184/7260 bad tests; …
  [1] c0.cli: intensity q=0.144, LR=1412.7, p=1.66e-308, phi=1.00, evidence 174/1200 bad
```

That is [`examples/quickstart.py`](examples/quickstart.py): one client reports two healthy servers as
failing. The evidence has one consistent explanation, and it is the client.

## Results

**Real cluster** (Kubernetes, Istio, Online Boutique; 12 real fault mechanisms and pairs of them; first
test, analyzed once): 156 fault windows and 30 healthy windows.

| Detector | False alarms | Detected | Pods to act on, exactly right |
|---|---|---|---|
| **Rashomon** | 0 of 30 | 90.4% | **76.9%** |
| Flock (on Rashomon's evidence graph) | 1 of 30 | 96.2% | 75.0% |
| Peer outlier detection | 7 of 30 | 75.6% | 35.3% |
| Server-side metrics | 6 of 30 | 89.7% | 32.7% |
| Kubernetes probes and restarts | 0 of 30 | 9.0% | 8.3% |

This is well below the simulator result, and level with Flock. The errors came from how logs were turned
into tests: DNS lookups and Redis calls that no log shows, requests the caller had already abandoned,
and container deaths missing from the evidence. [SOLUTION.md §5.14](docs/SOLUTION.md#514-a-real-cluster)
explains each one and its fix. The fixed version scores 89.9% on the same windows, which is optimistic
because the fixes were made on them. A second run with a new seed is the real test of the fixes; its
[analysis plan](results/real_run2/PLAN.md) was published before any test window was analyzed.

**Simulator.** 1,700 fault windows across 17 fault families and 300 healthy windows, on seeds never used
during development. All detectors see identical telemetry.

| Detector | False alarms | Detected | Pods to act on, exactly right |
|---|---|---|---|
| **Rashomon** | 1.7% | 99.8% | **98.9%** |
| Flock (on Rashomon's evidence graph) | 0.7% | 96.7% | 93.7% |
| Deepview (on Rashomon's evidence graph) | 53.7% | 70.1% | 58.8% |
| Peer outlier detection | 1.7% | 61.1% | 40.3% |
| Server-side metrics | 3.0% | 71.7% | 25.9% |
| Kubernetes probes | 0.0% | 13.6% | 11.9% |
| Envoy outlier detection | 0.0% | 14.2% | 9.1% |
| Panorama-style voting | 3.3% | 34.7% | 9.1% |

![Main benchmark](docs/figures/main_benchmark.png)

- **The false-alarm control is what matters most.** Treating errors as independent gives 82% false
  alarms; estimating burstiness inside the window gives 1.7%, and it stays at 1.7% under heavy
  garbage-collection noise.
- **At the paging threshold** (α = 10⁻³) it raised 23 false alarms in a simulated week of 20,160
  healthy windows, about three a day.
- **Uneven shared faults.** When one overloaded host hurts its pods by different amounts, the exact host
  is named in 84.7% of windows, up from 10.0% without this step.

## What is new, and what is not

Sparse inference over a component-to-observation graph is an established idea (Sherlock, Deepview,
Kaleidoscope, Flock, IBM Instana). The [prior-art review](docs/PRIOR_ART.md) covers them. The
contribution here is a careful integration with calibrated false alarms: burst-robust significance
estimated inside each window, caller-side and callee-side evidence in one likelihood, a test that tells
one uneven shared fault from several independent ones, and an open evaluation that includes the
negative results. It is not a new principle.

## Limits

- It has not been validated on production incidents. The cluster study is one small cluster with
  injected faults and synthetic load.
- Some faults cannot be told apart by any method on the same evidence: for example, a client lying
  about one server and a broken link between the two. The report lists the alternatives.
- Components with a few dozen calls per window cannot be judged, and wrong answers returned with
  HTTP 200 stay invisible unless something checks the content.

The full list is in [SOLUTION.md §7](docs/SOLUTION.md#7-limitations-what-this-does-not-solve).

## Try it

```bash
pip install -r requirements.txt
python examples/quickstart.py
python -m pytest -q tests
```

To use your own telemetry, build an `Evidence` object (what each test exercised, how often it ran and
failed per second, and its healthy failure rate) and call `Rashomon().diagnose(evidence.build())`.
[SOLUTION.md §6](docs/SOLUTION.md#6-deploying-it) maps this to Istio, OpenTelemetry, AWS and Azure
signals. [§9](docs/SOLUTION.md#9-reproducing) has the commands that reproduce every number.

## Layout

| Path | Contents |
|---|---|
| [`rashomon/`](rashomon) | Library: evidence graph, inference, consolidation, identifiability and probe planning, baselines, simulator |
| [`testbed/`](testbed) | Real cluster: kind, Istio, Online Boutique, fault injection, log collection, analysis |
| [`experiments/`](experiments) | Benchmark, studies and figures |
| [`results/`](results) | Summary tables of every reported run |
| [`docs/SOLUTION.md`](docs/SOLUTION.md) | Full write-up: model, theorems, algorithm, evaluation, limits |

## Licence

No licence is granted; all rights are reserved.
