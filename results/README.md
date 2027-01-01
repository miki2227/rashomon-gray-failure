# Results

Summaries of every run cited in [docs/SOLUTION.md](../docs/SOLUTION.md). Raw per-window records are not
tracked (about 1 GB); each can be regenerated from its seed with the commands in SOLUTION.md §9.

| Directory | What it holds | Section |
|---|---|---|
| `real_run1/` | Real cluster (Kubernetes, Istio, Online Boutique), first run: 156 fault and 30 healthy test windows. `report.md` is the one-shot test; `after_fixes_development.txt` rescoring after fixes made on these windows | 5.14 |
| `real_run2/` | Real cluster, second run with a new seed: 195 fault and 90 healthy test windows. `PLAN.md` was published before the analysis; `README.md` gives the outcome against it; `old_version_report.md` is the first run's code on the same windows | 5.14 |
| `weak_faults/` | Both real runs, both simulator benchmarks and the healthy week rescored after the search fix that followed the second run (development numbers for the real runs) | 5.15 |
| `real_run3/` | Third real-cluster run, new seed: 234 fault and 50 healthy test windows. `PLAN.md` was published before it started; `README.md` gives the outcome against it; `frozen_pods.csv` lists the pods that froze by themselves | 5.18 |
| `quiet_routes/` | Both real runs, both simulator benchmarks and the healthy week rescored after the fixes for quiet routes, double counting and abandoned calls (development numbers for the real runs). `changed_windows.txt` lists every real window whose diagnosis changed | 5.17 |
| `atlas/` | Replay of a real DNS outage from public RIPE Atlas measurements, with the plan written first | 5.16 |
| `incidents/` | 62 real Internet outages from published reports, on public RIPE Atlas pings, with the plan written first | 5.19 |
| `measured/` | One correction on four localizers, on four sources of measured data, with the plan written first | 5.20 |
| `confirm_v4/` | Main benchmark on confirmation seeds: 1,700 fault and 300 healthy test windows | 5.2, 5.3, 5.5 |
| `stress_v4/` | Same families under heavy garbage-collection bursts | 5.4 |
| `dev/` | Development seeds | 5.2 |
| `shared_dense/`, `shared/` | Shared causes with uneven impact: 4–5 pods per host, and 1–2 pods per host | 5.13 |
| `oov_v2/` | Out-of-vocabulary pair-specific faults | 5.6 |
| `bins3_0.5/`, `bins3_1/`, `bins3_2/` | Time-bin width study | 5.4 |
| `window_10/`, `window_30/`, `window_60_cal4/`, `window_120_cal4/` | Window length and calibration history | 5.7 |
| `healthy_week/` | False alarms per day | 5.12 |
| `limits/` | Bounds and the ML oracle | 5.8 |
| `planning*/`, `plan_sim_*` | Probe planning | 5.9 |
| `scale/` | Run time against graph size | 5.10 |

`summary.md` is the readable table; `summary.json` has every metric for every detector and fault family.
