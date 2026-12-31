# Real cluster: 156 fault windows (150 that had any effect), 30 healthy windows

| detector | false alarms | detected | exact pods | exact pods, faults with an effect | exact fault |
|---|---|---|---|---|---|
| **Rashomon** (pair loci + consolidation) | 0 of 30 | 95.5% | 94.2% (89–97) | 98.0% | 91.0% |
| Rashomon without consolidation | 0 of 30 | 95.5% | 89.7% (84–94) | 93.3% | 73.7% |
| Rashomon without pair loci or consolidation | 0 of 30 | 95.5% | 81.4% (75–87) | 84.7% | 65.4% |
| Flock (same evidence graph) | 1 of 30 | 95.5% | 84.0% (77–89) | 87.3% | 77.6% |
| Deepview (same evidence graph) | 1 of 30 | 39.7% | 21.8% (16–29) | 22.7% | 13.5% |
| 007 voting (same evidence graph) | 1 of 30 | 79.5% | 3.2% (1–7) | 3.3% | 0.0% |
| Peer outlier detection | 7 of 30 | 75.6% | 35.3% (28–43) | 36.7% | – |
| Server-side metrics | 6 of 30 | 89.7% | 32.7% (26–40) | 34.0% | – |
| Panorama-style voting | 0 of 30 | 11.5% | 8.3% (5–14) | 8.7% | – |
| Kubernetes probes and restarts | 0 of 30 | 9.0% | 8.3% (5–14) | 8.7% | – |
| Envoy outlier detection | 0 of 30 | 5.8% | 4.5% (2–9) | 4.7% | – |

Paired against Flock (exact pods): Rashomon alone right in 19 windows, Flock alone in 3; exact McNemar p = 0.000855.

| fault | windows | had an effect | Rashomon | Flock | peer outlier | server metrics | k8s probes |
|---|---|---|---|---|---|---|---|
| bad_deploy | 12 | 12 | 12 | 11 | 0 | 7 | 0 |
| client_fault | 12 | 12 | 12 | 11 | 10 | 9 | 0 |
| cpu_throttle | 12 | 6 | 6 | 5 | 6 | 0 | 1 |
| crash | 12 | 12 | 12 | 11 | 9 | 10 | 12 |
| edge_fault | 12 | 12 | 12 | 12 | 0 | 3 | 0 |
| ep_5xx | 12 | 12 | 12 | 11 | 9 | 11 | 0 |
| host_cpu | 12 | 12 | 12 | 10 | 0 | 0 | 0 |
| multi_2 | 12 | 12 | 10 | 8 | 3 | 1 | 0 |
| nic_loss | 12 | 12 | 12 | 6 | 0 | 0 | 0 |
| observer_fault | 12 | 12 | 12 | 11 | 0 | 0 | 0 |
| pair_fault | 12 | 12 | 11 | 12 | 0 | 0 | 0 |
| srv_5xx | 12 | 12 | 12 | 12 | 12 | 8 | 0 |
| srv_slow | 12 | 12 | 12 | 11 | 6 | 2 | 0 |
