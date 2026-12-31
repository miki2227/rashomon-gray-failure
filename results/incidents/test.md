# Real outages, test half

62 outages, 61 with at least 3 usable probes in the right place, 39 of them visible on those probes. 123 quiet windows.

| Method | Exactly right, visible outages | Right one named, visible | Exactly right, all | Names another country's network, all | Quiet windows with a name |
|---|---|---|---|---|---|
| Rashomon | 22/39 = 56.4% (41%–71%) | 25/39 | 22/62 | 2/62 | 5/123 |
| Flock | 20/39 = 51.3% (36%–66%) | 21/39 | 20/62 | 0/62 | 1/123 |
| Majority of probes | 1/39 = 2.6% (0%–13%) | 10/39 | 1/62 | 21/62 | 51/123 |

- Against Majority of probes: only Rashomon exactly right 21, only Majority of probes 0; exact McNemar p = 9.54e-07, Holm 1.91e-06.
- Against Flock: only Rashomon exactly right 3, only Flock 1; exact McNemar p = 0.625, Holm 0.625.

| Visible outages | n | Rashomon | Flock | Majority of probes |
|---|---|---|---|---|
| kind: country | 28 | 17 | 15 | 0 |
| kind: network | 11 | 5 | 5 | 1 |
| severity: mild | 6 | 2 | 1 | 0 |
| severity: severe | 24 | 17 | 16 | 1 |
| severity: unstated | 9 | 3 | 3 | 0 |
| cause: ddos | 1 | 0 | 0 | 0 |
| cause: dns | 1 | 0 | 0 | 0 |
| cause: maintenance | 1 | 0 | 0 | 0 |
| cause: power | 22 | 13 | 11 | 0 |
| cause: routing | 1 | 0 | 0 | 0 |
| cause: shutdown | 5 | 3 | 3 | 0 |
| cause: software | 2 | 2 | 2 | 0 |
| cause: unknown | 6 | 4 | 4 | 1 |

Every setting (exactly right on visible outages, quiet windows with a name):

- rashomon: 22, 5
- rashomon 0.001: 22, 1
- rashomon 0.05: 24, 8
- rashomon 0.1: 27, 11
- rashomon 0.2: 28, 12
- rashomon 0.3: 27, 13
- flock 1e-08 0.1: 13, 0
- flock 1e-08 0.2: 16, 1
- flock 1e-08 0.3: 16, 1
- flock 1e-08 0.4: 17, 1
- flock 1e-08 0.5: 18, 1
- flock 1e-08 0.8: 13, 1
- flock 1e-07 0.1: 15, 1
- flock 1e-07 0.2: 17, 1
- flock 1e-07 0.3: 18, 1
- flock 1e-07 0.4: 19, 1
- flock 1e-07 0.5: 19, 1
- flock 1e-07 0.8: 13, 1
- flock 1e-06 0.1: 17, 1
- flock 1e-06 0.2: 20, 1
- flock 1e-06 0.3: 20, 1
- flock 1e-06 0.4: 20, 1
- flock 1e-06 0.5: 20, 1
- flock 1e-06 0.8: 18, 1
- flock 1e-05 0.1: 20, 1
- flock 1e-05 0.2: 21, 1
- flock 1e-05 0.3: 21, 1
- flock 1e-05 0.4: 22, 1
- flock 1e-05 0.5: 20, 1
- flock 1e-05 0.8: 18, 1
- flock 0.0001 0.1: 21, 1
- flock 0.0001 0.2: 22, 1
- flock 0.0001 0.3: 22, 1
- flock 0.0001 0.4: 22, 1
- flock 0.0001 0.5: 21, 1
- flock 0.0001 0.8: 18, 1
- flock 0.001 0.1: 22, 1
- flock 0.001 0.2: 22, 4
- flock 0.001 0.3: 22, 4
- flock 0.001 0.4: 22, 4
- flock 0.001 0.5: 22, 4
- flock 0.001 0.8: 19, 4
- flock 0.01 0.1: 28, 9
- flock 0.01 0.2: 27, 8
- flock 0.01 0.3: 26, 8
- flock 0.01 0.4: 25, 9
- flock 0.01 0.5: 24, 5
- flock 0.01 0.8: 18, 8
- majority 0.2: 6, 108
- majority 0.3: 3, 95
- majority 0.4: 6, 71
- majority 0.5: 4, 67
- majority 0.6: 3, 57
- majority 0.7: 1, 51
- majority 0.8: 1, 51
- majority 0.9: 1, 47

Left out because the measurements could not be downloaded: us-starlink-2023-09-12.
