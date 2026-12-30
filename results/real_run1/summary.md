# Benchmark summary

Test: 156 fault windows (0 identifiable, 0 provably non-identifiable), 30 healthy windows. Baseline thresholds set on 30 separate healthy windows (target false-alarm rate 5%).

| detector | false-alarm rate | detection | exact (instances) | inst. precision | inst. recall | exact (loci) | exact on identifiable |
|---|---|---|---|---|---|---|---|
| rashomon | 0.0% | 90.4% | 69.9% | 96.1% | 84.1% | 64.7% | – |
| rashomon_cal | 3.3% | 93.6% | 71.2% | 95.5% | 86.1% | 66.0% | – |
| rashomon_hac | 0.0% | 91.0% | 69.2% | 95.6% | 84.7% | 64.7% | – |
| rashomon_shared | 0.0% | 90.4% | 76.9% | 96.9% | 87.6% | 71.8% | – |
| rashomon_binomial | 3.3% | 96.2% | 71.8% | 93.0% | 92.1% | 60.9% | – |
| flock | 3.3% | 96.2% | 75.0% | 92.0% | 95.9% | 65.4% | – |
| deepview | 10.0% | 43.6% | 23.7% | 93.7% | 27.9% | 17.3% | – |
| vote007 | 3.3% | 79.5% | 2.6% | 27.2% | 74.5% | 0.0% | – |
| panorama | 0.0% | 11.5% | 8.3% | 97.2% | 9.7% | – | – |
| peer_outlier | 23.3% | 75.6% | 35.3% | 81.6% | 53.9% | – | – |
| envoy_outlier | 0.0% | 5.8% | 4.5% | 100.0% | 5.1% | – | – |
| server_metrics | 20.0% | 89.7% | 32.7% | 64.2% | 72.2% | – | – |
| k8s_probe | 0.0% | 9.0% | 8.3% | 100.0% | 8.7% | – | – |
| rashomon_nopairs | 0.0% | 90.4% | 62.2% | 94.9% | 77.2% | 57.1% | – |

## Exact instance-level localization by fault family

| family | rashomon | rashomon_cal | flock | deepview | vote007 | panorama | peer_outlier | envoy_outlier | server_metrics | k8s_probe |
|---|---|---|---|---|---|---|---|---|---|---|
| bad_deploy | 100.0% | 100.0% | 91.7% | 16.7% | 0.0% | 0.0% | 0.0% | 0.0% | 58.3% | 0.0% |
| client_fault | 100.0% | 100.0% | 91.7% | 0.0% | 0.0% | 8.3% | 83.3% | 25.0% | 75.0% | 0.0% |
| cpu_throttle | 41.7% | 41.7% | 33.3% | 16.7% | 0.0% | 16.7% | 50.0% | 0.0% | 0.0% | 8.3% |
| crash | 33.3% | 41.7% | 91.7% | 33.3% | 0.0% | 25.0% | 75.0% | 25.0% | 83.3% | 100.0% |
| edge_fault | 100.0% | 100.0% | 100.0% | 91.7% | 33.3% | 8.3% | 0.0% | 8.3% | 25.0% | 0.0% |
| ep_5xx | 91.7% | 100.0% | 91.7% | 41.7% | 0.0% | 0.0% | 75.0% | 0.0% | 91.7% | 0.0% |
| host_cpu | 0.0% | 0.0% | 91.7% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| multi_2 | 58.3% | 58.3% | 25.0% | 25.0% | 0.0% | 16.7% | 25.0% | 0.0% | 8.3% | 0.0% |
| nic_loss | 8.3% | 8.3% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| observer_fault | 100.0% | 100.0% | 91.7% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| pair_fault | 83.3% | 83.3% | 100.0% | 41.7% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| srv_5xx | 100.0% | 100.0% | 91.7% | 25.0% | 0.0% | 0.0% | 100.0% | 0.0% | 66.7% | 0.0% |
| srv_slow | 91.7% | 91.7% | 75.0% | 16.7% | 0.0% | 33.3% | 50.0% | 0.0% | 16.7% | 0.0% |
