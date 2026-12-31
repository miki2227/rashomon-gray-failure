# Real outages

The other experiments inject faults. This one does not: every fault here happened to real networks and was
reported by somebody else.

**The answer key.** [`incidents.csv`](incidents.csv) lists 79 outages from 2022 to 2026, taken from
Cloudflare's quarterly Internet disruption reports. Each row gives the network or country that was cut off, the
times in UTC, the cause, and notes on every correction.

**The evidence.** RIPE Atlas probes are small devices that volunteers host all over the world. Each one pings the
root DNS servers every four minutes. In an outage they disagree: some probes in a failed network still get
answers, and some probes elsewhere are down for reasons of their own.

**The question.** From the probes alone, which network or country is out? See [PLAN.md](PLAN.md).
