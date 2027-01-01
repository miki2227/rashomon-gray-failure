# One correction for four localizers, on measured data only

The [plan](PLAN.md) and the code were published (tag `measured-frozen`) before any test window was scored with them. All
numbers below come from files in this folder. No window is simulated.

**The question.** Localizers such as Flock, Deepview and 007 count every failed request as fresh evidence. Real failures come in
bursts, from a few observers, and are judged against estimated baselines. Can one correction, attached from outside, give all of
them a false-alarm rate that means something?

**The answer.** Yes for false names, at a price in sensitivity for the best-tuned system.

## 1. The corrected tests keep their level

Share of single-component tests that reject in quiet test windows ([size.md](size.md)):

| Quiet test data | Trials as independent: 5% / 1% / 0.1% | Fine time bins only | **Corrected** |
|---|---|---|---|
| Outages (738 hours) | 1.63% / 1.26% / 1.02% | 1.43% / 1.08% / 0.82% | **0.50% / 0.15% / 0.08%** |
| Applications (162) | 12.18% / 7.21% / 3.80% | 5.81% / 1.99% / 0.60% | **3.69% / 0.82% / 0.10%** |
| Hardware (87) | 2.07% / 0.54% / 0.35% | 1.79% / 0.31% / 0.07% | **1.51% / 0.28% / 0.05%** |
| Cluster (50) | 0.46% / 0.22% / 0.16% | 0.38% / 0.14% / 0.07% | **0.33% / 0.07% / 0.03%** |

Every corrected value is at or below its nominal level. Counted as independent trials, the applications reject 38 times too often at the 0.1% level.

## 2. What it does to four localizers

Parameters tuned on development windows of the same source, separately with and without the correction. On the hardware
testbed "Flock" is the authors' own, unmodified code.

| Quiet windows with a name | outages (738) | applications (162) | hardware (87) | cluster (50) | all (1,037) |
|---|---|---|---|---|---|
| Flock | 88 → **16** | 8 → **3** | 4 → **1** | 1 → **0** | 101 → **20** |
| Deepview | 244 → **23** | 66 → **0** | 1 → **0** | 1 → **0** | 312 → **23** |
| 007 | **0** → 1 | 0 → 0 | 38 → **0** | 0 → 0 | 38 → **1** |
| Rashomon's search | 407 → **38** | 100 → **3** | 9 → **0** | 3 → **0** | 519 → **41** |

| Exact answers | outages (39) | applications (162) | hardware (117) | cluster (234) | all (552) |
|---|---|---|---|---|---|
| Flock | **22** → 16 | **121** → 99 | 83 → **85** | **198** → 185 | **424** → 385 |
| Deepview | **19** → 9 | 77 → **93** | 61 → 61 | **59** → 56 | 216 → **219** |
| 007 | 0 → 0 | 56 → **87** | 82 → **86** | 48 → **122** | 186 → **295** |
| Rashomon's search | 12 → **17** | 54 → **95** | 73 → **86** | 199 → **201** | 338 → **399** |

The planned tests (Flock, Holm's correction over all eight):

| data | quiet windows with a name | exact answers |
|---|---|---|
| outages | fewer with the correction, p = 2.2 × 10⁻¹⁷ | no significant difference (p = 0.72) |
| applications | no significant difference (p = 0.62) | **fewer with the correction, p = 1.9 × 10⁻⁴** |
| hardware | no significant difference (p = 0.75) | no significant difference (p = 1) |
| cluster | no significant difference (p = 1) | no significant difference (p = 0.25) |

- Quiet hours of one incident share probes. Counted per incident, 37 of the 62 have fewer hours with a name and 1 has more (p = 2.8 × 10⁻¹⁰, not planned).
- The loss on the applications is real. In 21 of the 25 windows it lost, the corrected Flock said nothing; it rarely said something wrong.
- The answers stop depending on the settings. Over its 15 settings, Flock alone names something in 88 to 550 of the 738 quiet
  Internet hours; with the correction, in 13 to 26.
- On the outages 2.2% of quiet hours (1.3–3.5%) still get a name, more than the 1% the theory allows. "Quiet" means that no outage
  was reported, not that nothing happened.

[report.md](report.md) has every system, tuning rule and fault family, including parameters taken from other sources.

## 3. The authors' code

The authors' inference code, unmodified, on the traces they recorded, over the whole parameter grid of their paper
([hardware_grid.csv](hardware_grid.csv), test half):

| Fault | | Exact, over all settings | Healthy traces with a name | F-score |
|---|---|---|---|---|
| Misconfigured queue (720 settings) | alone | 48–55 of 60 | 1–6 of 30 | 0.932–0.982 |
| | corrected | **55 of 60, always** | **0, always** | **0.988, always** |
| Corrupted packets (720) | alone | 1–27 of 30 | 1–4 of 29 | 0.666–0.966 |
| | corrected | 1–**29** of 30 | **1** of 29 | 0.670–**0.983** |
| Link flap (940) | alone | 0–1 of 27 | 0–22 of 28 | 0.249–0.811 |
| | corrected | 0–1 of 27 | **0** of 28 | 0.660–0.811 |

Nobody can name a link flap exactly here: it delays both directions of the link, and no system models that.

Our version of Flock allows a different baseline for every test. With equal baselines it gives the same answer as the authors'
code in 1,929 of 1,988 comparisons ([flock_check.txt](flock_check.txt)). In 57 of the other 59, ours found the set with the higher posterior.

## 4. Questions asked after the plan

[after_plan.md](after_plan.md) has the details. The correction did not change.

- **Is a stricter prior enough?** Partly. With a prior of 10⁻⁴⁵ (the planned grid ended at 10⁻¹²), Flock alone reaches the same
  trade-off on the outages. On the cluster the correction is better (218 exact answers without a false name; Flock alone has at most 192).
  On the applications the strict prior is better (126 exact answers at best against 109). Finding that prior takes labelled faults; the correction used
  α = 0.01 everywhere.
- **Do the later steps explain the lead over Flock on the cluster?** To a large part. Given the same later steps, Flock goes from 198 to 211 exact
  pod sets. Rashomon's corrected search has 222 with them (p = 0.0034 against the corrected Flock, p = 0.061 against Flock alone).
- **Can the lost answers be won back?** Borrowing variance information across components was tried on the development data. It pushed the
  rejection rate above the nominal level (1.2% at level 1%, 0.18% at 0.1%), so it was not used.

## 5. TraceRCA and MicroRank on the applications

How often the true service comes first in the 162 fault windows (measure 5 of the plan). Both methods are told the time of the injection
and always rank something; the corrected systems may also say that nothing is wrong.

| System | First | Among the first three |
|---|---|---|
| Flock alone | 140 | 153 |
| Flock with the correction | 121 | 131 |
| Rashomon's search with the correction | **127** | **135** |
| TraceRCA | 60 | 107 |
| MicroRank | 14 | 68 |

TraceRCA is better on code-level faults in Train Ticket (17 of 22 against 5). On resource and network faults in Train Ticket it gets 60%, close to the
66% that the RCAEval paper reports. MicroRank gets 2% there, far from the reported 16%; the windows differ, and the reason is not known.

## Reproducing

```bash
python experiments/measured/fetch_rca.py   # 240 cases, checksums verified
python experiments/measured/rca_extract.py --data data/revision/rca --out data/revision/rca_trials
g++ -O3 -std=c++17 -fopenmp ... experiments/measured/flock_original/bridge.cpp   # see the header of the file
python experiments/measured/study.py run --split dev --out data/revision/dev.pkl
python experiments/measured/study.py run --split test --out data/revision/test.pkl
python experiments/measured/study.py report --dev data/revision/dev.pkl --test data/revision/test.pkl --out results/measured
python experiments/measured/size.py --split test
python experiments/measured/after.py --folder data/revision --out results/measured
```

The whole study takes about 40 minutes on 16 cores. Each run on one window takes milliseconds ([timing.md](timing.md)).
