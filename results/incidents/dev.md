# Real outages, dev half

16 outages, 15 with at least 3 usable probes in the right place, 13 of them visible on those probes. 32 quiet windows.

| Method | Exactly right, visible outages | Right one named, visible | Exactly right, all | Names another country's network, all | Quiet windows with a name |
|---|---|---|---|---|---|
| Rashomon | 10/13 = 76.9% (50%–92%) | 11/13 | 10/16 | 0/16 | 1/32 |
| Flock | 11/13 = 84.6% (58%–96%) | 11/13 | 11/16 | 0/16 | 0/32 |
| Majority of probes | 6/13 = 46.2% (23%–71%) | 7/13 | 6/16 | 1/16 | 9/32 |

- Against Majority of probes: only Rashomon exactly right 5, only Majority of probes 1; exact McNemar p = 0.219, Holm 0.438.
- Against Flock: only Rashomon exactly right 0, only Flock 1; exact McNemar p = 1, Holm 1.

| Visible outages | n | Rashomon | Flock | Majority of probes |
|---|---|---|---|---|
| kind: country | 7 | 5 | 5 | 1 |
| kind: network | 6 | 5 | 6 | 5 |
| severity: mild | 4 | 4 | 4 | 0 |
| severity: severe | 5 | 4 | 5 | 4 |
| severity: unstated | 4 | 2 | 2 | 2 |
| cause: certificate | 1 | 1 | 1 | 1 |
| cause: fire | 1 | 1 | 1 | 0 |
| cause: interconnection | 1 | 1 | 1 | 1 |
| cause: maintenance | 2 | 1 | 2 | 2 |
| cause: power | 5 | 3 | 3 | 0 |
| cause: routing | 1 | 1 | 1 | 1 |
| cause: shutdown | 1 | 1 | 1 | 1 |
| cause: unknown | 1 | 1 | 1 | 0 |

Every setting (exactly right on visible outages, quiet windows with a name):

- rashomon: 10, 1
- rashomon 0.001: 10, 1
- rashomon 0.05: 9, 1
- rashomon 0.1: 9, 1
- rashomon 0.2: 9, 1
- rashomon 0.3: 9, 1
- flock 1e-08 0.1: 6, 0
- flock 1e-08 0.2: 9, 0
- flock 1e-08 0.3: 10, 0
- flock 1e-08 0.4: 10, 0
- flock 1e-08 0.5: 10, 0
- flock 1e-08 0.8: 9, 0
- flock 1e-07 0.1: 9, 0
- flock 1e-07 0.2: 9, 0
- flock 1e-07 0.3: 10, 0
- flock 1e-07 0.4: 10, 0
- flock 1e-07 0.5: 10, 0
- flock 1e-07 0.8: 10, 0
- flock 1e-06 0.1: 9, 0
- flock 1e-06 0.2: 9, 0
- flock 1e-06 0.3: 11, 0
- flock 1e-06 0.4: 10, 0
- flock 1e-06 0.5: 10, 0
- flock 1e-06 0.8: 10, 0
- flock 1e-05 0.1: 9, 0
- flock 1e-05 0.2: 10, 0
- flock 1e-05 0.3: 10, 0
- flock 1e-05 0.4: 10, 1
- flock 1e-05 0.5: 9, 1
- flock 1e-05 0.8: 9, 0
- flock 0.0001 0.1: 9, 0
- flock 0.0001 0.2: 10, 1
- flock 0.0001 0.3: 10, 1
- flock 0.0001 0.4: 10, 1
- flock 0.0001 0.5: 9, 1
- flock 0.0001 0.8: 9, 1
- flock 0.001 0.1: 9, 1
- flock 0.001 0.2: 10, 1
- flock 0.001 0.3: 9, 1
- flock 0.001 0.4: 9, 1
- flock 0.001 0.5: 8, 1
- flock 0.001 0.8: 9, 1
- flock 0.01 0.1: 9, 1
- flock 0.01 0.2: 9, 1
- flock 0.01 0.3: 9, 1
- flock 0.01 0.4: 9, 1
- flock 0.01 0.5: 8, 1
- flock 0.01 0.8: 8, 1
- majority 0.2: 2, 25
- majority 0.3: 2, 21
- majority 0.4: 4, 16
- majority 0.5: 5, 15
- majority 0.6: 4, 12
- majority 0.7: 6, 9
- majority 0.8: 5, 9
- majority 0.9: 4, 9
