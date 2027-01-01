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

**Real cluster** (Kubernetes, Istio, Online Boutique; 12 real fault mechanisms and pairs of them): 234 fault
windows and 50 healthy windows. The code and the [analysis plan](results/real_run3/PLAN.md) were published
before the run started.

| Detector | False alarms | Detected | Pods to act on, exactly right | Exact fault |
|---|---|---|---|---|
| **Rashomon** | 1 of 50 | 99.6% | **95.7%** | **92.7%** |
| Flock (on Rashomon's evidence graph) | 1 of 50 | 98.3% | 85.9% | 77.4% |
| Peer outlier detection | 4 of 50 | 76.5% | 38.9% | – |
| Server-side metrics | 1 of 50 | 85.0% | 36.3% | – |
| Kubernetes probes and restarts | 0 of 50 | 9.4% | 9.4% | – |
| Envoy outlier detection | 0 of 50 | 6.8% | 5.6% | – |

![Real cluster](docs/figures/real.png)

- **The lead over Flock is significant** for the pods (p = 1.6 × 10⁻⁶) and for the exact fault (p = 5.7 × 10⁻¹⁰), both
  planned and corrected for two tests. It comes mostly from faults that hit many pods at once: a busy host, a
  lossy node, two faults together. The [run before this one](results/real_run2/README.md) had
  91.8% against 88.2% and could not show it (p = 0.25), so the size of the lead is still uncertain.
- **Part of the lead comes from two later steps**, direct evidence and consolidation. They work on any localizer: with them, a tuned Flock reaches
  90.2% exact pods on the same windows ([study below](results/measured/README.md)).
- **Evidence and inference both matter.** The two leaders read the same evidence graph. Deepview and 007 voting
  read it too, and get 25% and 7%.
- **The latest fixes did not measurably help** in finding the right pods: the previous version gets 95.3% on the same
  windows. The big gain came earlier, from repairing how logs are turned into tests (76.9% in the first run).
- **The one false alarm was a real slowdown nobody injected.** The logs show a cart pod freezing briefly by itself. It still counts
  as a false alarm.
- [The outcome against the plan](results/real_run3/README.md) and
  [SOLUTION.md §5.18](docs/SOLUTION.md#518-third-run-the-comparison-with-flock) have the details, including every miss.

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

**Real outages.** 62 Internet outages that really happened, from August 2023 to March 2026. The answer key comes from published reports, the
evidence from volunteers' RIPE Atlas probes that disagree with each other. The [plan](results/incidents/PLAN.md) was published before the
measurements were downloaded. 39 outages were visible on the probes.

| Method | Network or country named exactly right | Quiet windows with a name |
|---|---|---|
| **Rashomon** | **22 of 39** (56%) | 5 of 123 |
| Flock (on Rashomon's evidence graph) | 20 of 39 (51%) | 1 of 123 |
| Majority of probes | 1 of 39 (3%) | 51 of 123 |

- **It carries over from injected faults to real ones**, with a clear lead over a majority vote (p = 1.9 × 10⁻⁶). The two outages it
  has over Flock are not a significant difference (p = 0.63).
- **It rarely blames the wrong place.** Most misses are silence: two or three affected probes are too little evidence. When it named
  something, the right place was among the names in 25 of 28 outages. [Details](results/incidents/README.md).

**The correction also works on other systems, on measured data only.** Localizers count every failure as fresh evidence, but real failures come in
bursts and from few observers. [`confirm`](experiments/measured/clustered.py) checks the names that any localizer gives, with error control that
holds for any search. Four sources, three of them measured by others: the outages above round by round, two applications (RCAEval), the
Flock authors' hardware testbed with their own code, and our cluster. The [plan](results/measured/PLAN.md) was published first.

| | Quiet windows with a name, of 1,037 | Exact answers, of 552 |
|---|---|---|
| Flock | 101 → **20** | **424** → 385 |
| Deepview | 312 → **23** | 216 → **219** |
| 007 | 38 → **1** | 186 → **295** |
| Rashomon's own search | 519 → **41** | 338 → **399** |

- **The tests keep their level on all four sources.** Without the correction, up to 38 times too many reject.
- **It has a price for a well-tuned Flock**: fewer exact answers on the two applications (121 → 99 of 162, p = 1.9 × 10⁻⁴), mostly because it stays silent.
- **No tuning on labelled faults is needed.** A much stricter prior can do a similar job, if someone finds it. [Details](results/measured/README.md).

## What is new, and what is not

Sparse inference over a component-to-observation graph is an established idea (Sherlock, Deepview,
Kaleidoscope, Flock, IBM Instana). The [prior-art review](docs/PRIOR_ART.md) covers them. The
contribution here is a careful integration with calibrated false alarms: burst-robust significance
estimated inside each window, caller-side and callee-side evidence in one likelihood, a test that tells
one uneven shared fault from several independent ones, and an open evaluation that includes the
negative results. It is not a new principle.

## Limits

- The real outages above are outages of networks and countries. It has not been validated on production incidents inside a service
  mesh. The cluster study is one small cluster with injected faults and synthetic load.
- Deepview, 007 and the other research methods are my reimplementations. Flock ran in its authors' code on their testbed; elsewhere it is a version
  that [gives the same answers](results/measured/flock_check.txt) in most comparisons.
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
