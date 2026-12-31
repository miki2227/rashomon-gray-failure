# Third real-cluster run: outcome

234 fault and 50 healthy test windows, collected and analyzed once by the code at tag
[`run3-frozen`](https://github.com/miki2227/rashomon-gray-failure/tree/run3-frozen), with nobody connected to
the machine. The plan, [PLAN.md](PLAN.md), was published before the run started. Full tables:
[report.md](report.md).

| What the plan asked | Outcome |
|---|---|
| Better than Flock at naming exactly the right pods? | **Yes.** 95.7% (92–98) against 85.9% (81–90). Right alone in 24 windows against 1; Holm-adjusted p = 1.6 × 10⁻⁶ |
| Better than Flock at naming the exact fault? | **Yes.** 92.7% against 77.4%. Right alone in 37 windows against 1; adjusted p = 5.7 × 10⁻¹⁰ |
| Did the fixes made after the second run help on new data, exact pods? | **Not shown.** 95.7% against 95.3% for the older version; 4 windows against 3; p = 1 |
| The same, exact fault? | **Weakly.** 92.7% against 89.3%; 10 windows against 2; p = 0.039, which would not survive a correction for the two tests |
| No more than 2 of 50 healthy windows with an alarm? | **Yes.** 1 of 50 (95% upper bound 10.5%) |

Nothing was excluded: all 347 windows were recorded without an error. In 2 fault windows (slow server) the
injected fault had no clearly measurable effect. The plan says such windows count as misses, but the scoring code counted
them like all others, and both methods had named the right pod. Counted as misses, the result is 94.9% (222 of 234)
against 85.0% (199 of 234), with the same p-values, because the same two windows change for both methods. Rashomon raised an alarm in 233 of 234 fault windows, and in one of
them it named nothing.

## Reading the numbers

- **Where the lead comes from.** Mostly faults that hit many pods at once: a CPU hog on a host (16 against 9 of
  18), packet loss on a node (18 against 12) and two faults at once (18 against 12). Without these three
  the score is 5 windows against 1, too few to show a difference (p = 0.22).
- **It does not depend on Flock's setting.** No combination of Flock's prior and threshold gets above 85.9%, even
  chosen with the test results in hand. Leaving out any one fault type keeps p below 0.0002.
- **The size of the lead is less certain than its existence.** The second run showed 91.8% against 88.2%, this one
  95.7% against 85.9%. The older version scored 95.3% here, so most of the change between the runs is
  not due to the later fixes.
- **Flock here is my reimplementation**, running on Rashomon's evidence graph. Same small cluster, same
  application, and faults I injected.

## Not in the plan

- **A pod that froze by itself.** In at least 12 of the 347 windows one of the two cart pods stopped answering
  briefly: 16–60 of its calls took between 0.1 and 1 second. No injected fault explains it, none of the other
  six back-end services did it, and I did not find the cause. (Windows with a fault on the cart, a host or a node's
  network were left out of this count.)
  Rashomon named that pod in 7 of the 12, and these are its one "false alarm" and 6 of its 10 misses. By
  the plan they count as errors, and the scores above count them so. Flock named it in all 12. If a frozen cart pod is not
  held against either method, the scores are 98.3% and 89.7%. [frozen_pods.csv](frozen_pods.csv) lists them.
- **The version from the second run was new to both runs' windows.** Over the two, 429 faults, it gets 93.7% against
  Flock's 86.9% (42 windows against 13, p = 0.0001).

## The 10 misses

| What happened | Windows |
|---|---|
| The right pod, plus the cart pod that froze by itself | 6 |
| A mild CPU hog on a host: one unnoticed, one blamed on a single pod | 2 |
| The right pod, plus one network path that was fine | 1 |
| A rare path losing 3% of its packets: alarm raised, nothing named | 1 |
