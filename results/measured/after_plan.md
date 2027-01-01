# After the plan

These questions came up after the planned tests. The code of the correction did not change.

## What happens to the exact answers that the correction loses (Flock, tuned on the same source)?

| data | lost | of these, no name at all | gained | answers with a name: exact, without | exact, with |
|---|---|---|---|---|---|
| outages | 10 | 9 | 4 | 22/34 | 16/18 |
| applications | 25 | 21 | 3 | 121/156 | 99/136 |
| hardware | 0 | 0 | 2 | 83/108 | 85/108 |
| cluster | 12 | 9 | 12 | 211/230 | 211/221 |

## Flock and Rashomon with the same later steps (cluster, exact pods)

- Rashomon 222, Flock alone, its tuned parameters 211 of 234; only Rashomon 20, only Flock 9, p = 0.061
- Rashomon 222, Flock with the correction 211 of 234; only Rashomon 12, only Flock 1, p = 0.0034

## Is a stricter prior enough?

Flock (our version) alone with priors down to 1e-300, and with the correction (prior 1e-4) at several levels: exact answers / healthy windows with a name.
The planned grid ended at 1e-12.

| variant | bad probability | prior or level | outages (39 / 738) | applications (162 / 162) | cluster (234 / 50) | all |
|---|---|---|---|---|---|---|
| alone | 0.03 | 1e-02 | 7 / 550 | 59 / 96 | 210 / 1 | 276 / 647 |
| alone | 0.03 | 1e-04 | 13 / 393 | 82 / 36 | 211 / 1 | 306 / 430 |
| alone | 0.03 | 1e-06 | 16 / 319 | 93 / 25 | 211 / 1 | 320 / 345 |
| alone | 0.03 | 1e-09 | 17 / 258 | 100 / 18 | 206 / 1 | 323 / 277 |
| alone | 0.03 | 1e-12 | 22 / 88 | 105 / 15 | 202 / 1 | 329 / 104 |
| alone | 0.03 | 1e-16 | 22 / 60 | 114 / 10 | 202 / 1 | 338 / 71 |
| alone | 0.03 | 1e-20 | 22 / 47 | 118 / 10 | 197 / 1 | 337 / 58 |
| alone | 0.03 | 1e-30 | 17 / 24 | 113 / 8 | 193 / 1 | 323 / 33 |
| alone | 0.03 | 1e-45 | 14 / 11 | 104 / 8 | 184 / 1 | 302 / 20 |
| alone | 0.03 | 1e-70 | 11 / 7 | 105 / 7 | 172 / 1 | 288 / 15 |
| alone | 0.03 | 1e-100 | 9 / 5 | 99 / 6 | 168 / 1 | 276 / 12 |
| alone | 0.03 | 1e-150 | 8 / 3 | 88 / 6 | 159 / 0 | 255 / 9 |
| alone | 0.03 | 1e-200 | 8 / 2 | 79 / 6 | 148 / 0 | 235 / 8 |
| alone | 0.03 | 1e-300 | 2 / 1 | 62 / 6 | 128 / 0 | 192 / 7 |
| corrected | 0.03 | 3e-01 | 24 / 23 | 89 / 11 | 216 / 1 | 329 / 35 |
| corrected | 0.03 | 1e-01 | 20 / 16 | 93 / 7 | 219 / 1 | 332 / 24 |
| corrected | 0.03 | 3e-02 | 19 / 14 | 96 / 5 | 217 / 0 | 332 / 19 |
| corrected | 0.03 | 1e-02 | 16 / 13 | 97 / 2 | 214 / 0 | 327 / 15 |
| corrected | 0.03 | 1e-03 | 12 / 11 | 91 / 1 | 211 / 0 | 314 / 12 |
| corrected | 0.03 | 1e-04 | 11 / 9 | 78 / 1 | 210 / 0 | 299 / 10 |
| corrected | 0.03 | 1e-06 | 8 / 7 | 50 / 0 | 197 / 0 | 255 / 7 |
| alone | 0.1 | 1e-02 | 12 / 404 | 67 / 79 | 220 / 1 | 299 / 484 |
| alone | 0.1 | 1e-04 | 15 / 360 | 99 / 42 | 217 / 1 | 331 / 403 |
| alone | 0.1 | 1e-06 | 17 / 335 | 108 / 19 | 214 / 1 | 339 / 355 |
| alone | 0.1 | 1e-09 | 20 / 288 | 111 / 14 | 211 / 1 | 342 / 303 |
| alone | 0.1 | 1e-12 | 19 / 259 | 115 / 13 | 208 / 1 | 342 / 273 |
| alone | 0.1 | 1e-16 | 23 / 141 | 119 / 10 | 207 / 1 | 349 / 152 |
| alone | 0.1 | 1e-20 | 28 / 50 | 123 / 8 | 205 / 1 | 356 / 59 |
| alone | 0.1 | 1e-30 | 26 / 39 | 126 / 8 | 199 / 1 | 351 / 48 |
| alone | 0.1 | 1e-45 | 21 / 17 | 125 / 7 | 190 / 1 | 336 / 25 |
| alone | 0.1 | 1e-70 | 18 / 11 | 117 / 6 | 177 / 0 | 312 / 17 |
| alone | 0.1 | 1e-100 | 14 / 8 | 108 / 6 | 172 / 0 | 294 / 14 |
| alone | 0.1 | 1e-150 | 9 / 5 | 105 / 5 | 156 / 0 | 270 / 10 |
| alone | 0.1 | 1e-200 | 9 / 2 | 93 / 5 | 146 / 0 | 248 / 7 |
| alone | 0.1 | 1e-300 | 8 / 2 | 81 / 5 | 123 / 0 | 212 / 7 |
| corrected | 0.1 | 3e-01 | 26 / 22 | 102 / 16 | 221 / 1 | 349 / 39 |
| corrected | 0.1 | 1e-01 | 21 / 17 | 100 / 9 | 222 / 1 | 343 / 27 |
| corrected | 0.1 | 3e-02 | 21 / 16 | 102 / 4 | 221 / 0 | 344 / 20 |
| corrected | 0.1 | 1e-02 | 18 / 15 | 99 / 3 | 218 / 0 | 335 / 18 |
| corrected | 0.1 | 1e-03 | 14 / 13 | 93 / 0 | 214 / 0 | 321 / 13 |
| corrected | 0.1 | 1e-04 | 12 / 11 | 80 / 0 | 212 / 0 | 304 / 11 |
| corrected | 0.1 | 1e-06 | 9 / 9 | 47 / 0 | 197 / 0 | 253 / 9 |
| alone | 0.3 | 1e-02 | 17 / 340 | 102 / 35 | 192 / 0 | 311 / 375 |
| alone | 0.3 | 1e-04 | 19 / 298 | 117 / 23 | 189 / 0 | 325 / 321 |
| alone | 0.3 | 1e-06 | 19 / 282 | 120 / 13 | 186 / 0 | 325 / 295 |
| alone | 0.3 | 1e-09 | 21 / 220 | 123 / 9 | 179 / 0 | 323 / 229 |
| alone | 0.3 | 1e-12 | 22 / 177 | 121 / 8 | 177 / 0 | 320 / 185 |
| alone | 0.3 | 1e-16 | 23 / 130 | 120 / 5 | 177 / 0 | 320 / 135 |
| alone | 0.3 | 1e-20 | 25 / 84 | 122 / 4 | 173 / 0 | 320 / 88 |
| alone | 0.3 | 1e-30 | 24 / 39 | 123 / 3 | 164 / 0 | 311 / 42 |
| alone | 0.3 | 1e-45 | 21 / 24 | 121 / 3 | 154 / 0 | 296 / 27 |
| alone | 0.3 | 1e-70 | 19 / 13 | 121 / 3 | 142 / 0 | 282 / 16 |
| alone | 0.3 | 1e-100 | 17 / 10 | 114 / 3 | 132 / 0 | 263 / 13 |
| alone | 0.3 | 1e-150 | 13 / 7 | 105 / 3 | 122 / 0 | 240 / 10 |
| alone | 0.3 | 1e-200 | 9 / 5 | 90 / 3 | 119 / 0 | 218 / 8 |
| alone | 0.3 | 1e-300 | 9 / 2 | 73 / 3 | 101 / 0 | 183 / 5 |
| corrected | 0.3 | 3e-01 | 26 / 30 | 109 / 10 | 189 / 0 | 324 / 40 |
| corrected | 0.3 | 1e-01 | 20 / 25 | 107 / 6 | 189 / 0 | 316 / 31 |
| corrected | 0.3 | 3e-02 | 19 / 24 | 105 / 3 | 188 / 0 | 312 / 27 |
| corrected | 0.3 | 1e-02 | 16 / 24 | 101 / 2 | 187 / 0 | 304 / 26 |
| corrected | 0.3 | 1e-03 | 12 / 22 | 97 / 0 | 184 / 0 | 293 / 22 |
| corrected | 0.3 | 1e-04 | 11 / 20 | 82 / 0 | 181 / 0 | 274 / 20 |
| corrected | 0.3 | 1e-06 | 8 / 19 | 48 / 0 | 168 / 0 | 224 / 19 |

## The authors' code over their whole parameter grid (hardware testbed, test half)

| fault | correction | settings | exact, smallest to largest | healthy windows with a name | F-score |
|---|---|---|---|---|---|
| wred | alone | 720 | 48-55 of 60 | 1-6 of 30 | 0.932-0.982 |
| wred | flow | 720 | 55-55 of 60 | 0-0 of 30 | 0.988-0.988 |
| wred | corrected | 720 | 55-55 of 60 | 0-0 of 30 | 0.988-0.988 |
| corruption | alone | 720 | 1-27 of 30 | 1-4 of 29 | 0.666-0.966 |
| corruption | flow | 720 | 1-29 of 30 | 1-1 of 29 | 0.670-0.983 |
| corruption | corrected | 720 | 1-29 of 30 | 1-1 of 29 | 0.670-0.983 |
| flap | alone | 940 | 0-1 of 27 | 0-22 of 28 | 0.249-0.811 |
| flap | flow | 940 | 0-1 of 27 | 0-0 of 28 | 0.662-0.811 |
| flap | corrected | 940 | 0-1 of 27 | 0-0 of 28 | 0.660-0.811 |

## The true service named first, and among the first three (applications; measure 5 of the plan)

| system | re2ob | re2tt | re3ob | re3tt | all: first | all: first three |
|---|---|---|---|---|---|---|
| Flock alone | 53/60 | 53/60 | 20/20 | 14/22 | 140/162 | 153/162 |
| Flock with the correction | 47/60 | 49/60 | 20/20 | 5/22 | 121/162 | 131/162 |
| Rashomon's search with the correction | 48/60 | 55/60 | 19/20 | 5/22 | 127/162 | 135/162 |
| TraceRCA | 6/60 | 36/60 | 1/20 | 17/22 | 60/162 | 107/162 |
| MicroRank | 0/60 | 1/60 | 0/20 | 13/22 | 14/162 | 68/162 |

Flock with the correction against TraceRCA, first: only the former 80, only TraceRCA 19, p = 4.4e-10

Rashomon's search with the correction against TraceRCA, first: only the former 84, only TraceRCA 17, p = 7.9e-12

## Quiet outage hours that still get a name (Flock with the correction)

16 of 738 (1.3-3.5%): it-fastweb-2025-10-22 4, cz-2025-07-04 2, iq-2023-09-17 1, pa-2023-12-24 1, pa-2025-03-16 1, es-2025-04-28 1, ph-sky-2025-05-07 1, mv-2025-06-01 1, us-starlink-2025-07-24 1, gb-vodafone-2025-10-13 1, ke-2025-12-09 1, do-claro-2025-12-09 1. Quiet means that no outage was reported, not that nothing happened.
