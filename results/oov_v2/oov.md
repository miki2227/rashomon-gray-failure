# Out-of-vocabulary fault (pair:A->B), 200 windows

| detector | detect | blames target B alone | blames a bystander | honest (alarm, only A/B blamed, never B alone) | named exactly (pair:A->B) |
|---|---|---|---|---|---|
| rashomon_pairs | 100.0% | 0.0% | 1.0% | 99.0% | 98.0% |
| rashomon | 100.0% | 7.0% | 11.5% | 83.5% | 0.0% |
| rashomon_hac | 100.0% | 7.0% | 11.5% | 83.5% | 0.0% |
| rashomon_coarse_loci | 100.0% | 7.0% | 11.5% | 83.5% | 0.0% |
| rashomon_cal | 100.0% | 7.0% | 12.5% | 82.5% | 0.0% |
| flock_pb0.1 | 93.0% | 6.5% | 8.5% | 80.0% | 0.0% |
| binomial_persist | 97.0% | 7.0% | 22.5% | 69.5% | 0.0% |
| rashomon_family_phi | 100.0% | 7.0% | 27.0% | 68.5% | 0.0% |
| rashomon_metrics | 98.0% | 30.0% | 2.5% | 65.5% | 0.0% |
| rashomon_two_tier | 100.0% | 7.0% | 30.5% | 65.0% | 0.0% |
| rashomon_global_dispersion | 97.0% | 7.0% | 29.5% | 63.0% | 0.0% |
| rashomon_client | 96.5% | 44.5% | 2.0% | 50.0% | 0.0% |
| rashomon_no_observer_loci | 100.0% | 39.0% | 35.0% | 50.0% | 0.0% |
| rashomon_binomial | 100.0% | 6.5% | 69.5% | 28.5% | 0.0% |
| server_metrics | 22.0% | 0.0% | 6.5% | 15.5% | 0.0% |
| peer_outlier | 13.0% | 0.0% | 4.5% | 8.5% | 0.0% |
| panorama | 9.5% | 0.0% | 5.5% | 4.0% | 0.0% |
| deepview | 1.0% | 0.0% | 0.5% | 0.5% | 0.0% |
| k8s_probe | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| lb_health | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| envoy_outlier | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| vote007 | 64.0% | 1.0% | 64.0% | 0.0% | 0.0% |

Rashomon reported an *unexplained* residual (detection without a vocabulary explanation) in 91.5% of windows.

Examples (truth -> Rashomon findings, #unexplained groups):
- pair:inventory-2->db-2 -> [('inventory-2.cli', 0.045, 294.8)], 1
- pair:frontend-1->cart-0 -> [('nic:h-b12', 0.026, 480.0)], 1
- pair:cache-2->db-0 -> [('cache-2.cli', 0.094, 225.0)], 1
- pair:cache-0->db-2 -> [('cache-0.cli', 0.097, 243.6)], 1
- pair:recommend-1->catalog-0 -> [('recommend-1.cli', 0.038, 682.3)], 1
- pair:order-0->db-1 -> [('order-0.cli', 0.021, 122.6)], 1
- pair:order-2->inventory-1 -> [('order-2.cli', 0.031, 142.2)], 1
- pair:order-0->db-1 -> [('edge:order->db', 0.029, 228.4)], 1
- pair:cache-1->db-3 -> [('cache-1.cli', 0.093, 237.5)], 1
- pair:frontend-2->recommend-0 -> [('edge:frontend->recommend', 0.066, 2626.6)], 1
- pair:catalog-2->cache-1 -> [('catalog-2.cli', 0.077, 557.5)], 1
- pair:frontend-1->inventory-1 -> [('nic:h-c02', 0.055, 1085.3)], 1
- pair:cache-0->db-3 -> [('cache-0.cli', 0.077, 163.5)], 1
- pair:order-0->payment-1 -> [('order-0.cli', 0.048, 399.9)], 1
- pair:cache-0->db-3 -> [('cache-0.cli', 0.097, 229.6)], 1
