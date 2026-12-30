# Real cluster, second run, analyzed afterwards with the version used for the first run

195 fault windows (193 that had any effect by that version's own evidence), 90 healthy windows.

| detector | false alarms | detected | exact pods | exact pods, faults with an effect | exact fault |
|---|---|---|---|---|---|
| **Rashomon** (pair loci + consolidation) | 0 of 90 | 97.4% | 75.9% (69–81) | 76.7% | 65.6% |
| Rashomon without consolidation | 0 of 90 | 97.4% | 69.7% (63–76) | 70.5% | 57.9% |
| Rashomon without pair loci or consolidation | 0 of 90 | 97.4% | 64.1% (57–71) | 64.8% | 52.3% |
| Flock (same evidence graph) | 10 of 90 | 100.0% | 73.8% (67–80) | 74.6% | 62.6% |
| Deepview (same evidence graph) | 8 of 90 | 49.7% | 27.7% (22–34) | 28.0% | 19.0% |
| 007 voting (same evidence graph) | 3 of 90 | 80.5% | 5.1% (3–9) | 5.2% | 0.5% |
| Peer outlier detection | 7 of 90 | 73.8% | 42.6% (36–50) | 43.0% | – |
| Server-side metrics | 16 of 90 | 88.2% | 33.8% (28–41) | 34.2% | – |
| Panorama-style voting | 0 of 90 | 22.1% | 15.9% (11–22) | 16.1% | – |
| Kubernetes probes and restarts | 0 of 90 | 8.2% | 7.7% (5–12) | 7.8% | – |
| Envoy outlier detection | 0 of 90 | 13.3% | 10.8% (7–16) | 10.9% | – |

Paired against Flock (exact pods): Rashomon alone right in 15 windows, Flock alone in 11; exact McNemar p = 0.557.

| fault | windows | had an effect | Rashomon | Flock | peer outlier | server metrics | k8s probes |
|---|---|---|---|---|---|---|---|
| bad_deploy | 15 | 15 | 15 | 14 | 0 | 12 | 0 |
| client_fault | 15 | 15 | 15 | 14 | 14 | 7 | 0 |
| cpu_throttle | 15 | 15 | 4 | 3 | 14 | 3 | 0 |
| crash | 15 | 15 | 9 | 12 | 12 | 12 | 15 |
| edge_fault | 15 | 15 | 15 | 12 | 0 | 8 | 0 |
| ep_5xx | 15 | 15 | 13 | 13 | 11 | 10 | 0 |
| host_cpu | 15 | 15 | 13 | 13 | 0 | 0 | 0 |
| multi_2 | 15 | 14 | 8 | 7 | 3 | 0 | 0 |
| nic_loss | 15 | 15 | 1 | 2 | 0 | 0 | 0 |
| observer_fault | 15 | 15 | 15 | 14 | 0 | 0 | 0 |
| pair_fault | 15 | 14 | 12 | 14 | 0 | 0 | 0 |
| srv_5xx | 15 | 15 | 15 | 14 | 14 | 13 | 0 |
| srv_slow | 15 | 15 | 13 | 12 | 15 | 1 | 0 |
