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

**Real cluster** (Kubernetes, Istio, Online Boutique; 12 real fault mechanisms and pairs of them): 195 fault
windows and 90 healthy windows. The code and the [analysis plan](results/real_run2/PLAN.md) were published
before any test window was analyzed.

| Detector | False alarms | Detected | Pods to act on, exactly right |
|---|---|---|---|
| **Rashomon** | 0 of 90 | 99.0% | **91.8%** |
| Flock (on Rashomon's evidence graph) | 6 of 90 | 99.0% | 88.2% |
| Peer outlier detection | 7 of 90 | 73.8% | 42.6% |
| Server-side metrics | 16 of 90 | 88.2% | 33.8% |
| Envoy outlier detection | 0 of 90 | 13.3% | 10.8% |
| Kubernetes probes and restarts | 0 of 90 | 8.2% | 7.7% |

![Real cluster](docs/figures/real.png)

- **The lead over Flock in finding the right pods is not statistically significant** (p = 0.25). Both read the
  same evidence graph, and the graph is what separates them from the rest.
- **An earlier run scored only 76.9%.** The errors came from how logs were turned into tests: DNS lookups and
  Redis calls that no log shows, requests the caller had already abandoned, container deaths missing from
  the evidence. The old version scores 75.9% on the new windows, so the gain comes from the fixes.
- **The current code is newer than the tested version** (tag `run2-frozen`). The misses of both runs led to more fixes
  ([§5.15](docs/SOLUTION.md#515-a-flaw-found-in-the-second-run-weak-faults-hiding-strong-ones),
  [§5.17](docs/SOLUTION.md#517-quiet-routes-double-counting-and-abandoned-calls)). On the same windows it now
  scores 95.9%, and 94.2% on the first run. Those numbers are optimistic, because the fixes were made on these
  windows. False alarms did not rise on the real cluster, and rose by 1 in 20,160 simulated healthy windows.
- [The outcome against the plan](results/real_run2/README.md) and
  [SOLUTION.md §5.14](docs/SOLUTION.md#514-a-real-cluster) have the details, including every miss.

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

- It has been tried on one real outage, a [replay of the July 2025 Cloudflare DNS incident](results/atlas/README.md):
  it named the failing path, and so did a simple threshold. It has not been validated on production incidents
  inside a service mesh. The cluster study is one small cluster with injected faults and synthetic load.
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
