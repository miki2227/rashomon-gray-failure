# Third real-cluster run: analysis plan

Written and published before the run started. The result goes next to this file, whatever it is.

**Why a third run.** The second run (`../real_run2/`) scored 91.8% exact pods and showed no demonstrated
advantage over Flock (88.2%, p = 0.25). Its misses led to more fixes. On the same windows the fixed version
scores 95.9%, but it was fixed on them, so that number is optimistic. This run measures the fixed version on windows
that had no part in making it.

**Code.** Tag [`run3-frozen`](https://github.com/miki2227/rashomon-gray-failure/tree/run3-frozen). Nothing
in the repository changes between that tag and the analysis: the machine clones the tag, collects, analyzes
once and prints the report by itself ([`testbed/unattended.sh`](../../testbed/unattended.sh)).

**Data.** Same cluster software, services, load, window length and 13 fault families as the second run, new seed:

```bash
bash testbed/unattended.sh run3 run2-frozen --calib 20 --healthy 30 --healthy-test 50 \
    --per-family 18 --train-per-family 1 --seed 13
```

| Windows | Count | Use |
|---|---|---|
| Calibration | 20 | Healthy failure rates and latency thresholds |
| Healthy, tuning | 30 | Thresholds of the baselines |
| Fault, tuning | 13 | Choosing Flock's prior |
| **Healthy, test** | **50** | False alarms |
| **Fault, test** | **234** (13 families × 18) | Detection and localization |

Two differences from the second run: more fault windows and fewer healthy ones, because the open question is
about faults; and each window draws its fault from its own random generator, so a restart of the driver does
not repeat earlier draws. Eleven rehearsal windows (seed 99) check the machinery first and are discarded.

**Main measure.** The share of all 234 fault windows in which the reported pods to act on are exactly the
true ones, for Rashomon with pair loci and consolidation at α = 0.01, with a 95% Wilson interval. Faults
that turn out to have no effect still count as misses.

**Main comparisons, against Flock on the same evidence graph.** Exact McNemar tests on paired windows, for

1. exact pods, and
2. exact fault (the component and the way it fails, with loci the evidence cannot separate counted as one,
   by the same rule for both methods).

In the second run the exact-fault comparison was unplanned. Here both are planned, and Holm's correction
over the two keeps the chance of any false claim at 5%.

**Second question: did the fixes carry over?** The version tagged `run2-frozen` is run on the same windows
and compared with this one by exact McNemar tests on both measures.

**Also reported.** False alarms on the 50 healthy windows; detection rate; the share among faults that had
an effect; every other baseline; every fault family.

**Exclusions.** Only windows in which injection itself failed, so nothing was recorded. They will be
counted and listed. If the run stops early, the windows collected so far are analyzed as planned and the
shortfall is reported. No windows are added after the result is known.

**What would count as failure.**

- Holm-adjusted p above 0.05 for exact pods, or for exact fault: no demonstrated advantage over Flock on that
  measure.
- Flock ahead with an adjusted p below 0.05 on either: Flock is better there.
- p above 0.05 against `run2-frozen`: the later fixes are not shown to help on new data.
- More than 2 of the 50 healthy windows raise an alarm: false alarms are not controlled as claimed.

**What this run can and cannot settle.** If the gap to Flock in exact pods is half to two thirds of what the old
windows show, 234 faults give a clear answer only about 40–65% of the time. A result above 0.05 there would
mean "not shown", not "equal". For the exact fault the expected gap is large enough that the run should
decide it.
