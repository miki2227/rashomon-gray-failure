# Healthy-only run: 10080 test windows (3.5 days of 30 s windows), thresholds of tuned baselines set on 10080 other windows

| detector | false alarms | rate (95% upper) | per day |
|---|---|---|---|
| k8s_probe | 0 | 0.000% (0.038%) | 0.0 |
| lb_health | 0 | 0.000% (0.038%) | 0.0 |
| flock_pb0.3 | 0 | 0.000% (0.038%) | 0.0 |
| flockraw_pb0.3 | 0 | 0.000% (0.038%) | 0.0 |
| envoy_outlier | 5 | 0.050% (0.116%) | 1.4 |
| flock_pb0.1 | 49 | 0.486% (0.642%) | 14.0 |
| rashomon_pairs | 109 | 1.081% (1.303%) | 31.1 |
| rashomon | 119 | 1.181% (1.411%) | 34.0 |
| rashomon_no_observer_loci | 126 | 1.250% (1.486%) | 36.0 |
| rashomon_coarse_loci | 135 | 1.339% (1.583%) | 38.6 |
| rashomon_hac | 150 | 1.488% (1.744%) | 42.9 |
| rashomon_metrics | 293 | 2.907% (3.253%) | 83.7 |
| flock_pb0.03 | 342 | 3.393% (3.764%) | 97.7 |
| rashomon_client | 358 | 3.552% (3.931%) | 102.3 |
| flockraw_pb0.1 | 384 | 3.810% (4.201%) | 109.7 |
| rashomon_cal | 494 | 4.901% (5.340%) | 141.1 |
| panorama | 512 | 5.079% (5.525%) | 146.3 |
| peer_outlier | 513 | 5.089% (5.536%) | 146.6 |
| vote007 | 529 | 5.248% (5.701%) | 151.1 |
| server_metrics | 581 | 5.764% (6.236%) | 166.0 |
| flockraw_pb0.03 | 1350 | 13.393% (14.072%) | 385.7 |
| rashomon_family_phi | 1450 | 14.385% (15.084%) | 414.3 |
| binomial_persist | 1556 | 15.437% (16.155%) | 444.6 |
| rashomon_global_dispersion | 2019 | 20.030% (20.822%) | 576.9 |
| rashomon_two_tier | 2417 | 23.978% (24.821%) | 690.6 |
| deepview | 5688 | 56.429% (57.394%) | 1625.1 |
| rashomon_binomial | 8301 | 82.351% (83.083%) | 2371.7 |
