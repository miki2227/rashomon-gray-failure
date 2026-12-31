# Second real-cluster run: outcome

195 fault and 90 healthy test windows, analyzed once with the code at tag
[`run2-frozen`](https://github.com/miki2227/rashomon-gray-failure/tree/run2-frozen). The plan,
[PLAN.md](PLAN.md), was published before any test window was analyzed. Full tables: [report.md](report.md).

| What the plan said would count as failure | Outcome |
|---|---|
| Exact pods not clearly above the first run's 76.9% | **Passed.** 91.8%, 95% interval 87–95% |
| No demonstrated advantage over Flock (McNemar p > 0.05) | **Failed.** 91.8% against 88.2%; right alone in 17 windows against 10; p = 0.25 |
| More than 5 of 90 healthy windows raise an alarm | **Passed.** 0 of 90 (95% upper bound 4.0%) |

No window was excluded: injection worked in all 195, and the analysis finished on all 328 non-calibration
windows. In 4 fault windows the injected fault had no measurable effect on any call. The scoring code counted
them like all others, although the plan says they count as misses. Counted that way, the result is 91.3% (178 of 195)
against 87.2% (170 of 195) for Flock. The plan also gives a 2% false-alarm target for setting the baselines' thresholds; the
analysis used 5%.

## Reading the numbers

- **"Detected" includes alarms that name nothing.** Rashomon raised an alarm in 193 of 195 fault windows. In
  186 it named a component; in 7 it reported an anomaly it could not explain. The healthy windows are
  counted the same way and had neither.
- **Differences from the first run that the plan did not spell out.** CPU limits were drawn at 40–80% of what
  the pod was using, because 6 of 12 limits in the first run had no effect. The kubelet logged container
  deaths and the mesh logged retry counts, which the fixed analysis needs. All three were in the published
  collection code. Leaving the CPU-limit faults out gives 91.7% (165 of 180), so they do not drive the result.

A [third run](../real_run3/README.md) with more faults later showed the advantage over Flock.

## Not in the plan

- **The old version on the same windows** gets 75.9% ([old_version_report.md](old_version_report.md)), close
  to its 76.9% on the first run, so the two runs are about equally hard and the gain comes from the fixes:
  34 windows only the new version gets right, 3 only the old one (p = 1.2 × 10⁻⁷).
- **The fixes helped Flock almost as much**, from 73.8% to 88.2%, because it reads the same evidence.
- **Naming the exact fault**, not only the pods, favours Rashomon: 85.6% against 76.9% (26 windows against
  9, p = 0.006). So do false alarms: 0 against 6 of 90 (p = 0.03). Neither test was planned, so they are
  supporting evidence only.

## The 16 misses

| What happened | Windows |
|---|---|
| Too little evidence to name anyone: 3–10% loss on a rarely used path or endpoint, or a mild CPU hog | 7 |
| A flaw in the search: components below the minimum intensity filled the shortlist | 2 |
| The right component, plus one extra | 4 |
| Only one of two simultaneous faults found | 3 |
