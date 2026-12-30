# Benchmark summary

Test: 750 fault windows (652 identifiable, 98 provably non-identifiable), 200 healthy windows. Baseline thresholds set on 200 separate healthy windows (target false-alarm rate 5%).

| detector | false-alarm rate | detection | exact (instances) | inst. precision | inst. recall | exact (loci) | exact on identifiable |
|---|---|---|---|---|---|---|---|
| rashomon | 1.5% | 99.7% | 98.0% | 99.7% | 99.1% | 77.7% | 97.7% |
| rashomon_cal | 4.0% | 99.9% | 96.7% | 99.1% | 99.2% | 76.9% | 96.2% |
| rashomon_hac | 1.5% | 99.7% | 97.7% | 99.7% | 99.1% | 77.3% | 97.4% |
| rashomon_pairs | 1.5% | 99.6% | 97.9% | 99.7% | 99.0% | 78.0% | 97.5% |
| rashomon_shared | 1.5% | 99.7% | 98.0% | 99.7% | 99.1% | 83.3% | 97.7% |
| binomial_persist | 14.5% | 99.1% | 81.6% | 94.6% | 96.6% | 65.3% | 81.6% |
| rashomon_two_tier | 28.0% | 99.9% | 77.3% | 90.9% | 99.1% | 61.2% | 77.8% |
| rashomon_client | 6.5% | 99.1% | 83.6% | 97.8% | 93.0% | 69.7% | 83.7% |
| rashomon_metrics | 6.5% | 89.5% | 61.3% | 98.2% | 73.8% | 36.3% | 60.6% |
| rashomon_binomial | 81.0% | 100.0% | 34.4% | 69.4% | 99.4% | 26.9% | 34.8% |
| rashomon_family_phi | 18.5% | 98.9% | 83.7% | 95.2% | 97.0% | 67.5% | 83.0% |
| rashomon_global_dispersion | 24.5% | 99.3% | 78.1% | 92.6% | 97.1% | 62.4% | 77.5% |
| rashomon_no_observer_loci | 1.5% | 99.7% | 93.2% | 97.7% | 97.6% | 71.6% | 92.2% |
| rashomon_coarse_loci | 1.5% | 99.5% | 89.5% | 96.6% | 98.1% | – | 87.9% |
| flock | 5.5% | 97.5% | 88.1% | 97.8% | 95.4% | 68.7% | 87.1% |
| flock_raw | 14.0% | 99.3% | 83.3% | 94.5% | 97.5% | 65.5% | 82.5% |
| deepview | 56.5% | 79.2% | 62.0% | 97.0% | 72.1% | 45.1% | 62.6% |
| vote007 | 8.5% | 89.6% | 0.0% | 14.6% | 88.0% | 0.0% | 0.0% |
| panorama | 4.5% | 36.5% | 9.2% | 74.9% | 20.6% | – | 10.1% |
| peer_outlier | 4.5% | 74.0% | 39.3% | 96.9% | 55.5% | – | 38.5% |
| envoy_outlier | 0.0% | 5.3% | 1.3% | 97.5% | 3.2% | – | 1.5% |
| server_metrics | 5.0% | 79.2% | 15.6% | 64.8% | 51.9% | – | 17.5% |
| lb_health | 0.0% | 0.3% | 0.0% | 100.0% | 0.1% | – | 0.0% |
| k8s_probe | 0.0% | 2.3% | 0.4% | 100.0% | 1.1% | – | 0.5% |

## Exact instance-level localization by fault family

| family | rashomon | rashomon_cal | flock | deepview | vote007 | panorama | peer_outlier | envoy_outlier | server_metrics | k8s_probe |
|---|---|---|---|---|---|---|---|---|---|---|
| host_contention | 99.3% | 98.0% | 95.3% | 76.0% | 0.0% | 20.7% | 36.0% | 0.0% | 22.7% | 0.0% |
| host_het | 94.7% | 94.0% | 85.3% | 53.3% | 0.0% | 3.3% | 22.0% | 0.0% | 17.3% | 0.0% |
| multi_2 | 99.3% | 95.3% | 72.0% | 40.7% | 0.0% | 2.7% | 20.7% | 6.0% | 14.7% | 2.0% |
| nic_loss | 98.7% | 98.0% | 96.0% | 84.7% | 0.0% | 16.0% | 68.7% | 0.0% | 8.0% | 0.0% |
| same_host_2 | 98.0% | 98.0% | 92.0% | 55.3% | 0.0% | 3.3% | 49.3% | 0.7% | 15.3% | 0.0% |
