# Real outages: test plan

Written and published before any measurement from the test period was downloaded. The result goes next to this
file, whatever it is.

**Why.** All earlier accuracy numbers come from faults we injected ourselves. This test asks whether the same
method names the right culprit in outages that really happened, using evidence from people who did not know
there would be a test.

**Answer key.** [`incidents.csv`](incidents.csv), from the 19 quarterly Internet disruption reports that
Cloudflare published for Q1 2022 to Q3 2026. An outage is on the list if

- the report names one network (or one operator's networks) or one country, as a whole. Outages of a region,
  or of several unrelated networks, are left out;
- it gives the date and time, and the outage lasted at least 30 minutes;
- at least 4 connected RIPE Atlas probes were in that network, or 8 in that country;
- it is not a repeat of another listed outage of the same network or country within 8 days.

Dates and times were compared with other published accounts where we found any. The `note` column lists every
correction: for example, one report prints October 23 for an outage that the press dates to October 13.
Nobody looked at probe data to make the list.

**Two halves.** The 16 outages before July 2023 were used to build and adjust the analysis. The 63 later ones
are the test. Their measurements are downloaded only after this plan, the list and the code are public.

**Evidence.** Pings to three root DNS servers (K, I and L), which every probe sends every 240 seconds.

- *Panel:* probes in the affected country and in 4 other countries drawn at random. Same rule for each
  country: up to 10 probes in each of its 40 largest networks, and 30 others.
- *Time:* up to one hour, starting 30 minutes into the reported outage (15 or 5 minutes if it was short).
- *Normal behavior:* the same hour on the 10 nearest undisturbed days before. Probes that are off most of that time
  are dropped.
- *Quiet windows:* the same hour one day and seven days before. Nothing should be named there.

**Method.** Each probe gives one observation: was it cut off, meaning that in at least a third of its rounds no server
answered? A probe that was not cut off gives one more observation per root server: did it miss that server in at least a
third of the rounds in which others answered? Possible causes are the probe's network, its country, the RIPE Atlas platform,
each root server, and the path from each network or country to each root server. The paths are needed because outages are often
partial: on 4 April 2023 every Virgin Media probe still reached one root server and none reached the other two. Naming a
network's path to a server counts as naming the network. Each probe's normal failure rates come from its own quiet days, and
are never set below 0.5%, because ten days cannot show less. Then the same Rashomon code as everywhere else runs, with
α = 0.01.

**Rivals, on the same probes.**

- *Flock*, our implementation, on the same graph. Its two settings are the best of 42 on the older half: ρ = 10⁻⁶ and
  p_bad = 0.3.
- *Majority of probes*: a network or country is named when at least a given share of its probes is in trouble. The best share
  on the older half is 70%.

For all methods alike, a network is not listed separately when its whole country is named.

**Which outages count.** Pings cannot see every outage: a broken name server or a mobile-only fault leaves home probes
online. An outage counts as *visible* if one kind of trouble (cut off, or no answer from one of the three servers) stands
out in the network or country from the answer key: at least 2 of its probes have it, their share is at least 10 points above
normal, and it is higher than on every normal day. This rule looks at the right answer and at no method's output, so it favors
nobody. Outages that are not visible are listed and counted too.

**Main measure.** The share of visible outages for which a method names exactly the network or country in the answer key,
and nothing else, with a 95% Wilson interval.

**Main comparison.** Rashomon against Flock and against the majority rule, with exact McNemar tests on the visible
outages and Holm's correction over the two.

**Also reported.**

- How often the right one is among those named. Exact naming can be too strict: when Rogers failed in 2022, two smaller
  providers that depend on Rogers were cut off as well, and the answer key lists only Rogers.
- Names outside the affected country, over all 63 outages.
- Quiet windows with a name. These are not certified healthy: small outages that nobody reported do happen.
- Results by kind, severity and cause, over all 63 outages as well as the visible ones, and for every setting of Flock.

**What would count as failure.**

- Fewer than half of the visible outages named exactly: the method does not carry over to outages like these.
- Holm-adjusted p above 0.05: no demonstrated advantage over that rival here. We expect this outcome against Flock: on the
  older half, the best setting of Flock was one outage ahead.
- A name in more than 10% of the quiet windows: false alarms are not under control on this kind of data.

**The older half, for comparison.** 13 of 16 outages were visible. Named exactly: Rashomon 10, Flock 11, majority rule 6.
These numbers flatter all three, because the settings were chosen on the same outages. Among 168 quiet days, Rashomon named
something on 8, Flock on 4 and the majority rule on 51. Most of Rashomon's 8 look like small real outages: for example, 10 of
the 20 probes of one network went silent at the same time.

**Exclusions.** An outage with fewer than 3 usable probes in the affected network cannot be named by any method. It stays in
the list and is marked as not testable. The only outage left out is one whose measurements cannot be downloaded after six attempts. It will be listed too.

**Limits known in advance.** Each probe counts once per outage, so the correction for bursts in time plays no part here. The outages
are large ones, because small ones do not make the news. The panel always contains the affected country, together with
four others, so this measures naming the culprit among about 20 to 90 networks and countries, not searching the whole Internet.
Volunteers' probes are not a random sample of users.

## Added while the test measurements were downloading, before any result

- **One outage will be left out:** `us-starlink-2023-09-12`. RIPE has no list of connected probes for the day before it (the file for
  11 September 2023 does not exist), so the download fails every time. That leaves 62. The frozen code would have stopped at the missing file, so
  it now leaves such an outage out and names it in the report. As an extra, not part of the main result, the outage will also be
  analyzed with the list from two days before.
- **"At least a third" is not exact in the code.** Because of rounding, a probe that lost exactly a third of its rounds counts as
  failed for some numbers of rounds and not for others (5 of 15 does not). The main result uses the code as frozen. A second
  table will count exactly a third as failed everywhere.
