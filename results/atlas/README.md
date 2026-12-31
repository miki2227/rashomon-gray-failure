# A real DNS outage, replayed: outcome

On 14 July 2025 Cloudflare's public resolver 1.1.1.1 was unreachable for about an hour
([incident report](https://blog.cloudflare.com/cloudflare-1-1-1-1-incident-on-july-14-2025/)). RIPE Atlas probes
were querying it, and Quad9, once an hour. [PLAN.md](PLAN.md) fixed the method before the incident observations
were fetched. The replay gives each query two possible causes: the probe that sent it, or the path to the resolver.

| Rule | Outage hour (106 of 230 probes timed out on Cloudflare, 21 on Quad9) | The 48 hours around it |
|---|---|---|
| Majority of probes time out | Missed: 46% is not a majority | No alarms |
| Timeouts above the highest rate in the 48 calibration hours | Cloudflare, correct | One alarm, on Quad9 (32 timeouts of 234) |
| **Rashomon** | Cloudflare, correct; no probe blamed | No alarms |

[rounds.csv](rounds.csv) has every hour. The queries behind the outage hour were sent at 22:31 UTC (Cloudflare) and
22:35 UTC (Quad9), inside the reported outage.

**What this shows.** The method separates a failing resolver path from failing probes on public measurements of a
real outage, in a case where a majority vote says the resolver is fine: on any hour, 13–15% of the probes time
out on Cloudflare anyway, and the outage did not reach everyone.

**What it does not show.** This is one large outage, chosen because it was documented. A simple threshold also
found it. There is one query per probe per hour, so the correction for bursts plays no part and nothing is
learned about detection delay. The surrounding hours are not certified healthy. The replay names a path, not
the withdrawn routes that caused the outage.

**Data.** `panel.json` holds counts only. Probe numbers and addresses were removed. To rebuild it, download
the results of measurements [117030232](https://atlas.ripe.net/measurements/117030232/) and
[117031380](https://atlas.ripe.net/measurements/117031380/) from 2025-07-11 22:00 to 2025-07-15 23:00 UTC as
`data/atlas/<id>.json`, then run the two commands at the top of
[`experiments/atlas.py`](../../experiments/atlas.py). Source: RIPE Atlas, RIPE NCC.
