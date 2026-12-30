# Benchmark summary

Test: 750 fault windows (750 identifiable, 0 provably non-identifiable), 200 healthy windows. Baseline thresholds set on 200 separate healthy windows (target false-alarm rate 5%).

| detector | false-alarm rate | detection | exact (instances) | inst. precision | inst. recall | exact (loci) | exact on identifiable |
|---|---|---|---|---|---|---|---|
| rashomon | 0.5% | 100.0% | 95.3% | 99.6% | 98.9% | 80.0% | 95.3% |
| rashomon_cal | 4.0% | 100.0% | 93.2% | 98.8% | 98.9% | 77.5% | 93.2% |
| rashomon_hac | 0.5% | 100.0% | 95.1% | 99.4% | 98.9% | 79.9% | 95.1% |
| rashomon_pairs | 0.5% | 100.0% | 95.9% | 99.8% | 98.9% | 80.3% | 95.9% |
| rashomon_shared | 0.5% | 100.0% | 95.9% | 99.6% | 99.1% | 94.9% | 95.9% |
| binomial_persist | 16.0% | 99.9% | 78.7% | 96.0% | 96.2% | 65.5% | 78.7% |
| rashomon_two_tier | 23.5% | 100.0% | 74.4% | 93.5% | 99.0% | 60.4% | 74.4% |
| rashomon_client | 1.5% | 100.0% | 74.1% | 98.6% | 93.5% | 64.9% | 74.1% |
| rashomon_metrics | 2.0% | 99.6% | 70.7% | 98.0% | 84.8% | 45.5% | 70.7% |
| rashomon_binomial | 83.0% | 100.0% | 33.5% | 79.7% | 99.1% | 25.7% | 33.5% |
| rashomon_family_phi | 12.5% | 99.9% | 82.8% | 96.5% | 97.6% | 71.6% | 82.8% |
| rashomon_global_dispersion | 15.0% | 99.7% | 77.5% | 95.4% | 96.4% | 65.1% | 77.5% |
| rashomon_no_observer_loci | 0.5% | 100.0% | 90.3% | 97.8% | 97.3% | 74.9% | 90.3% |
| rashomon_coarse_loci | 0.5% | 99.9% | 86.0% | 96.3% | 96.7% | – | 86.0% |
| flock | 2.0% | 99.3% | 76.3% | 92.4% | 94.5% | 73.9% | 76.3% |
| flock_raw | 12.0% | 99.9% | 72.4% | 90.2% | 96.9% | 68.9% | 72.4% |
| deepview | 52.0% | 81.6% | 58.7% | 99.3% | 69.5% | 46.5% | 58.7% |
| vote007 | 5.0% | 96.0% | 0.0% | 24.1% | 94.2% | 0.0% | 0.0% |
| panorama | 4.5% | 55.5% | 1.2% | 81.9% | 20.7% | – | 1.2% |
| peer_outlier | 4.5% | 94.1% | 15.5% | 97.9% | 55.0% | – | 15.5% |
| envoy_outlier | 0.5% | 5.6% | 0.3% | 96.8% | 2.4% | – | 0.3% |
| server_metrics | 5.0% | 96.0% | 7.6% | 61.6% | 56.3% | – | 7.6% |
| lb_health | 0.0% | 0.1% | 0.0% | 100.0% | 0.0% | – | 0.0% |
| k8s_probe | 0.0% | 3.5% | 0.9% | 100.0% | 1.9% | – | 0.9% |

## Exact instance-level localization by fault family

| family | rashomon | rashomon_cal | flock | deepview | vote007 | panorama | peer_outlier | envoy_outlier | server_metrics | k8s_probe |
|---|---|---|---|---|---|---|---|---|---|---|
| host_contention | 100.0% | 96.7% | 97.3% | 79.3% | 0.0% | 0.0% | 0.0% | 0.0% | 8.0% | 0.0% |
| host_het | 82.7% | 80.7% | 96.0% | 38.7% | 0.0% | 0.0% | 0.0% | 0.0% | 3.3% | 0.0% |
| multi_2 | 97.3% | 96.7% | 76.7% | 42.7% | 0.0% | 0.0% | 11.3% | 1.3% | 12.0% | 4.7% |
| nic_loss | 98.7% | 96.7% | 98.0% | 95.3% | 0.0% | 0.0% | 18.7% | 0.0% | 0.0% | 0.0% |
| same_host_2 | 98.0% | 95.3% | 13.3% | 37.3% | 0.0% | 6.0% | 47.3% | 0.0% | 14.7% | 0.0% |
