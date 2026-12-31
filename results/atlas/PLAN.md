# Replaying a public DNS incident

This is a retrospective case study. We know the event and the affected service from
[Cloudflare's incident report](https://blog.cloudflare.com/cloudflare-1-1-1-1-incident-on-july-14-2025/).
We checked the measurement metadata and two hours of July 13 for overlap, timing and format.
We fixed the following choices before fetching the incident observations.

* Use the archived RIPE Atlas UDP DNS measurements [117030232](https://atlas.ripe.net/measurements/117030232/)
  (Cloudflare, version.server) and [117031380](https://atlas.ripe.net/measurements/117031380/)
  (Quad9, version.bind). These are hourly CHAOS TXT queries, roughly four minutes apart.
  Measure whether a response arrived. A timeout counts as a failure, any DNS response as
  success. Drop missing results, other errors and ambiguous duplicates. Pair by probe and UTC hour.
* Score the hour starting **2025-07-14 22:00 UTC** and the 24 hours on each side, separately.
  Cloudflare reports a traffic drop at 21:52 and recovery by 22:54. Check the actual timestamps of
  the samples. The surrounding rounds are comparisons, not certified healthy windows.
* Use the 48 preceding hours (from July 11 at 22:00 UTC) for calibration only. Require at least
  36 paired rounds per probe in that period. Estimate the two baseline timeout probabilities for
  each probe as `(timeouts + 0.5) / (pairs + 1)`. Freeze the panel and baselines for all 49 rounds.
* Give each observation two possible causes, its probe and its resolver path. Use unbinned
  `Rashomon()` at commit `3817012`. There is one attempt per path per round, so the time-bin
  correction cannot operate here. Dependencies between probes can invalidate nominal p-values.
* Check whether the detector names the affected resolver path without naming the comparison
  path. Report probe findings, unexplained groups and all out-of-event alarms as well. Compare
  with a majority of timeouts and a per-resolver timeout fraction above its calibration maximum.
  Keep the outcome even if a simpler rule does better.

The observations can locate disruption on a resolver path. They cannot identify an internal
server or the routing change, establish correctness of DNS answers, or measure detection latency.
This replay does not test the changes for binned data or Envoy traces.
