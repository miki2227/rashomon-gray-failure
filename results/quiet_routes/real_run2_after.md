# Real cluster: 195 fault windows (191 that had any effect), 90 healthy windows

| detector | false alarms | detected | exact pods | exact pods, faults with an effect | exact fault |
|---|---|---|---|---|---|
| **Rashomon** (pair loci + consolidation) | 0 of 90 | 99.0% | 95.9% (92–98) | 96.9% | 92.8% |
| Rashomon without consolidation | 0 of 90 | 99.0% | 91.8% (87–95) | 92.7% | 71.8% |
| Rashomon without pair loci or consolidation | 0 of 90 | 99.0% | 83.1% (77–88) | 83.8% | 63.1% |
| Flock (same evidence graph) | 6 of 90 | 99.0% | 88.7% (84–92) | 89.5% | 80.5% |
| Deepview (same evidence graph) | 6 of 90 | 42.1% | 26.7% (21–33) | 26.7% | 11.8% |
| 007 voting (same evidence graph) | 2 of 90 | 79.5% | 5.1% (3–9) | 5.2% | 0.5% |
| Peer outlier detection | 7 of 90 | 73.8% | 42.6% (36–50) | 42.9% | – |
| Server-side metrics | 16 of 90 | 88.2% | 33.8% (28–41) | 34.6% | – |
| Panorama-style voting | 0 of 90 | 22.1% | 15.9% (11–22) | 16.2% | – |
| Kubernetes probes and restarts | 0 of 90 | 8.2% | 7.7% (5–12) | 7.9% | – |
| Envoy outlier detection | 0 of 90 | 13.3% | 10.8% (7–16) | 11.0% | – |

Paired against Flock (exact pods): Rashomon alone right in 17 windows, Flock alone in 3; exact McNemar p = 0.00258.

| fault | windows | had an effect | Rashomon | Flock | peer outlier | server metrics | k8s probes |
|---|---|---|---|---|---|---|---|
| bad_deploy | 15 | 15 | 15 | 14 | 0 | 12 | 0 |
| client_fault | 15 | 15 | 15 | 15 | 14 | 7 | 0 |
| cpu_throttle | 15 | 15 | 14 | 14 | 14 | 3 | 0 |
| crash | 15 | 15 | 15 | 15 | 12 | 12 | 15 |
| edge_fault | 15 | 15 | 15 | 13 | 0 | 8 | 0 |
| ep_5xx | 15 | 15 | 13 | 13 | 11 | 10 | 0 |
| host_cpu | 15 | 15 | 13 | 13 | 0 | 0 | 0 |
| multi_2 | 15 | 12 | 13 | 9 | 3 | 0 | 0 |
| nic_loss | 15 | 15 | 15 | 10 | 0 | 0 | 0 |
| observer_fault | 15 | 15 | 15 | 14 | 0 | 0 | 0 |
| pair_fault | 15 | 14 | 14 | 14 | 0 | 0 | 0 |
| srv_5xx | 15 | 15 | 15 | 15 | 14 | 13 | 0 |
| srv_slow | 15 | 15 | 15 | 14 | 15 | 1 | 0 |
