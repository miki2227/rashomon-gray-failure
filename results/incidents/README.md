# Real outages: outcome

The other experiments inject faults. Here every fault happened to real networks and was reported by somebody else.
The [plan](PLAN.md), the [answer key](incidents.csv) and the code (tag
[`incidents-frozen`](https://github.com/miki2227/rashomon-gray-failure/tree/incidents-frozen)) were published before the measurements of
the test outages were downloaded.

**The question.** RIPE Atlas probes are small devices that volunteers host all over the world. Each one pings the root DNS servers every
four minutes. In an outage they disagree: some probes in a failed network still get answers, and some probes elsewhere are down for
reasons of their own. From the probes alone, which network or country is out?

## Result

62 outages from August 2023 to March 2026. 39 of them left a visible mark on the probes of the place that was out.

| Method | Exactly right | Right one named | Quiet windows with a name |
|---|---|---|---|
| **Rashomon** | **22 of 39 = 56%** (41–71) | 25 of 39 | 5 of 123 |
| Flock, our implementation, same evidence graph | 20 of 39 = 51% (36–66) | 21 of 39 | 1 of 123 |
| Majority of probes | 1 of 39 = 3% (0–13) | 10 of 39 | 51 of 123 |

| What the plan asked | Outcome |
|---|---|
| At least half of the visible outages named exactly? | **Yes.** 56%, but the 95% interval reaches down to 41% |
| Better than the majority rule? | **Yes.** Right alone in 21 outages against 0; Holm-adjusted p = 1.9 × 10⁻⁶ |
| Better than Flock? | **Not shown.** Right alone in 3 outages against 1; p = 0.63 |
| A name in no more than 10% of the quiet windows? | **Yes.** 4.1% |

## Reading the numbers

- **Most misses are silence, not wrong blame.** In 12 of the 17 misses Rashomon named nothing. When it did name something, in
  any of the 62 outages, the right network or country was among the names in 25 of 28 cases (Flock: 21 of 22).
- **The size of the outage decides.** Where the share of probes in trouble rose by at least 30 points, Rashomon was exactly right in 20
  of 25 outages and Flock in 18. Below that, both got 2 of 14: two or three silent probes are too little evidence
  to blame a country. We made this split after seeing the results.
- **The other 5 misses.** For Verizon, Bouygues and Bell Canada it names the right network plus one more. For Rostelecom and Partner
  it names the whole country instead of the network.
- **Why the majority rule fails.** An outage of a country rarely silences 70% of its probes, and small networks reach 70% by accident. No
  other threshold rescues it: the best names 6 of 39 exactly and something on more than half of the quiet windows.
- **23 outages were not visible.** Pings to root servers do not show a broken name server, and probes at home do not show a
  mobile-only fault. Counting all 62, the scores are 22, 20 and 1.
- **With other settings the two methods stay level.** Both find more when they are allowed to name more on quiet days. With 1 quiet
  window named, both get 22 (Rashomon at α = 0.001). At their best, both get 28: Flock with 9 quiet windows named (ρ = 0.01,
  p_bad = 0.1), Rashomon with 12 (α = 0.2). These settings were picked with the results in hand, so they are not a fair score for
  either. They do show that on this kind of data the choice of alarm level matters more than the choice between these two methods.

[test.md](test.md) has the full tables and [test.csv](test.csv) what each method named in every outage. [dev.md](dev.md) and
[dev.csv](dev.csv) are the 16 older outages on which the analysis was set up.

## Left out, and two checks

- `us-starlink-2023-09-12` could not be downloaded as planned (RIPE has no probe list for the day before). With the list from one day
  earlier, all three methods name Starlink exactly, which would make it 23, 21 and 2 of 40.
- Counting a loss of exactly one third as a failure everywhere changes nothing, in any outage.

Both were announced in the plan before any result was known.

```bash
python experiments/incidents.py fetch --split test --data data/incidents     # about 2 hours
python experiments/incidents.py analyse --split test --data data/incidents
```
