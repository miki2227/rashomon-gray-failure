# Second real-cluster run: analysis plan

Written while the run was still collecting and before any of its test windows had been analyzed. The
result goes next to this file, whatever it is.

**Why a second run.** The first run (`../real_run1/`) scored 76.9% exact pods, level with Flock. The
errors were traced to how logs were turned into tests, and the fixes were made on those same windows.
The 89.9% they reach there is therefore optimistic. This run measures the fixes on windows that had no
part in making them.

**Code.** Tag [`run2-frozen`](https://github.com/miki2227/rashomon-gray-failure/tree/run2-frozen)
(commit `816eb37`). Nothing in `rashomon/`, `testbed/analyze.py`, `testbed/report.py` or
`experiments/evaluate.py` changes between that tag and the analysis.

**Data.** Same cluster software, services, load and 13 fault families as the first run, new random seed:

```bash
python testbed/run.py --out /data/real2 --calib 20 --healthy 30 --healthy-test 90 \
    --per-family 15 --train-per-family 1 --seed 12
```

| Windows | Count | Use |
|---|---|---|
| Calibration | 20 | Healthy failure rates and latency thresholds |
| Healthy, tuning | 30 | Thresholds of the baselines (target 2% false alarms) |
| Fault, tuning | 13 | Choosing Flock's prior |
| **Healthy, test** | **90** | False alarms |
| **Fault, test** | **195** (13 families × 15) | Detection and localization |

**Analysis, run once.**

```bash
python testbed/analyze.py --data /data/real2 --out results/real_run2
python testbed/report.py --records results/real_run2/eval_records.jsonl
```

**Main measure.** The share of all 195 fault windows in which the reported pods to act on are exactly
the true ones, for Rashomon with pair loci and consolidation at α = 0.01, with a 95% Wilson interval.
Faults that turn out to have no effect still count as misses.

**Main comparison.** The same measure for Flock on the same evidence graph, by an exact McNemar test on
paired windows. Flock also benefits from the fixes, because it reads the same corrected evidence.

**Also reported.** False alarms on the 90 healthy windows; detection rate; exact fault; the same share
among faults that had an effect; every other baseline; every fault family.

**Exclusions.** Only windows in which injection itself failed, so nothing was recorded. They will be
counted and listed.

**What would count as failure.**

- The exact-pod share is not clearly above the first run's 76.9% (its interval includes that value): the
  fixes were mostly fitted to the first run.
- The McNemar p-value is above 0.05: no demonstrated advantage over Flock on a real cluster.
- More than 5 of the 90 healthy windows raise an alarm: false alarms are not controlled as claimed.
