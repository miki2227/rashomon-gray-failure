# Real cluster: 234 fault windows (232 that had any effect), 50 healthy windows

| detector | false alarms | detected | exact pods | exact pods, faults with an effect | exact fault |
|---|---|---|---|---|---|
| **Rashomon** (pair loci + consolidation) | 1 of 50 | 99.6% | 95.7% (92–98) | 95.7% | 92.7% |
| Rashomon without consolidation | 1 of 50 | 99.6% | 89.7% (85–93) | 89.7% | 70.9% |
| Rashomon without pair loci or consolidation | 1 of 50 | 99.6% | 82.9% (78–87) | 82.8% | 62.8% |
| Flock (same evidence graph) | 1 of 50 | 98.3% | 85.9% (81–90) | 85.8% | 77.4% |
| Deepview (same evidence graph) | 1 of 50 | 43.6% | 25.2% (20–31) | 25.4% | 14.5% |
| 007 voting (same evidence graph) | 2 of 50 | 76.1% | 6.8% (4–11) | 6.9% | 0.4% |
| Peer outlier detection | 4 of 50 | 76.5% | 38.9% (33–45) | 38.4% | – |
| Server-side metrics | 1 of 50 | 85.0% | 36.3% (30–43) | 36.6% | – |
| Panorama-style voting | 0 of 50 | 20.9% | 15.4% (11–21) | 15.5% | – |
| Kubernetes probes and restarts | 0 of 50 | 9.4% | 9.4% (6–14) | 9.5% | – |
| Envoy outlier detection | 0 of 50 | 6.8% | 5.6% (3–9) | 5.6% | – |

Paired against Flock (exact pods): Rashomon alone right in 24 windows, Flock alone in 1; exact McNemar p = 1.55e-06 (Holm over both comparisons: 1.55e-06).

Paired against Flock (exact fault): Rashomon alone right in 37 windows, Flock alone in 1; exact McNemar p = 2.84e-10 (Holm over both comparisons: 5.68e-10).

Paired against the older version (exact pods, 234 windows): 95.7% against 95.3%; this version alone right in 4, the older alone in 3; exact McNemar p = 1.

Paired against the older version (exact fault, 234 windows): 92.7% against 89.3%; this version alone right in 10, the older alone in 2; exact McNemar p = 0.0386.

False alarms of the older version: 1 of 50.

| fault | windows | had an effect | Rashomon | Flock | peer outlier | server metrics | k8s probes |
|---|---|---|---|---|---|---|---|
| bad_deploy | 18 | 18 | 17 | 17 | 0 | 15 | 0 |
| client_fault | 18 | 18 | 18 | 18 | 16 | 12 | 0 |
| cpu_throttle | 18 | 18 | 13 | 12 | 11 | 2 | 4 |
| crash | 18 | 18 | 17 | 17 | 13 | 15 | 18 |
| edge_fault | 18 | 18 | 18 | 18 | 0 | 4 | 0 |
| ep_5xx | 18 | 18 | 18 | 18 | 15 | 16 | 0 |
| host_cpu | 18 | 18 | 16 | 9 | 0 | 0 | 0 |
| multi_2 | 18 | 18 | 18 | 12 | 6 | 1 | 0 |
| nic_loss | 18 | 18 | 18 | 12 | 0 | 0 | 0 |
| observer_fault | 18 | 18 | 18 | 18 | 0 | 0 | 0 |
| pair_fault | 18 | 18 | 17 | 18 | 0 | 0 | 0 |
| srv_5xx | 18 | 18 | 18 | 15 | 14 | 15 | 0 |
| srv_slow | 18 | 16 | 18 | 17 | 16 | 5 | 0 |
