# Localizing gray failures from conflicting observations

**Problem.** A server can look completely healthy to its monitoring while failing real users
([Huang et al., *Gray Failure: The Achilles' Heel of Cloud-Scale Systems*, HotOS 2017](https://www.microsoft.com/en-us/research/publication/gray-failure-achilles-heel-cloud-scale-systems/)).
The paper calls the root cause *differential observability*: the load balancer's health check,
the kubelet probe, the server's own metrics, and each client see different parts of the system
and disagree. The open question: how can a distributed system reliably detect, and *localize*,
partial failures when its components report conflicting health?

**Answer in one paragraph.** Stop treating health as a property that observers report and
someone votes on. Treat every observation as a *test*: one RPC attempt as seen by the
caller's sidecar, the same attempt as seen by the callee's sidecar, one kubelet probe, one
load-balancer check. Each test either succeeds or fails, and it exercises a known set of
components, its **cover**. The conflict is then not noise to be outvoted; it is the
signal. A passing LB check and failing user requests on the same instance pin the fault on
exactly the data-path components the check does not exercise. Given the bipartite **evidence
graph** (tests ↔ components), the diagnosis is the *sparsest set of component faults that
explains all observations jointly at a calibrated significance level*. **Rashomon**, the
algorithm here, fits every candidate set exactly with a convex likelihood and searches over
sets by forward selection with pruning and boundary likelihood-ratio tests. The search is
greedy, so it is not guaranteed to find the global optimum (§7). A cluster-robust (sandwich)
dispersion, estimated *inside the window*, keeps the false-alarm rate honest when failures
arrive in bursts. The same graph says, before any incident, which faults *no* method could
tell apart. It also says which probes to add so they become distinguishable.

**What is new, and what is not.** Joint sparse inference over a component-to-observation
graph is an established idea. Its lineage runs from noisy-OR fault localization
([Steinder & Sethi 2004](https://www.eecis.udel.edu/~sethi/papers/04/comnet04.pdf)) and
Sherlock's inference graphs to Deepview, Kaleidoscope, Flock and IBM Instana's root-cause
engine (§8; the full search is in [PRIOR_ART.md](PRIOR_ART.md)). The gray-failure paper itself
calls for aggregating many observers. The identifiability results and the bounds below are
known results, specialized here to service telemetry. What this work adds:

- **Calibration under bursty, dependent failures.** The dispersion is cluster-robust, per
  candidate, and estimated from time bins inside the window, not learned from fault data.
  My prior-art search found no localization system that does this. Prior systems assume
  independent trials or fix their parameters in advance. In the ablation (§5.4), this one
  choice moves the false-alarm rate from 82% to 1.7%.
- **One likelihood over every kind of evidence.** Both sidecar views of each RPC, kubelet and
  LB probes, and synthetic probes all enter it. The vocabulary includes observer-side loci
  (caller client, per-edge config, and optionally per-pair loci), so "the observers are
  broken" is a hypothesis the method can accept.
- **Shared causes with uneven impact.** A remainder test separates one host-level fault that hurts
  its pods unevenly from several independent pod faults (§3 step 8, §5.13).
- **An end-to-end, reproducible evaluation.** Nine production and research baselines run on
  identical telemetry, in simulation on held-out seeds and on a real Kubernetes + Istio cluster
  (§5.14, §5.18). The evaluation includes the negative results.

The contribution is therefore *a careful integration with calibrated false-alarm control*. It
is not a new principle.

**What "definitive" means here, and what this document delivers:**

1. **Conditions** that are necessary and sufficient for localization to be possible at all.
   Theorems 1–3 cover invisibility, identifiability, and the *locality barrier* that defeats
   per-subject voting. These are known results from tomography, group testing and
   system-level diagnosis, stated for service telemetry.
2. **An algorithm** that comes close to these limits, with false-alarm control that holds
   under dependent, bursty noise without fault data (§3, Proposition 5). The control is
   approximate, and it is checked empirically on held-out healthy windows (§5).
3. **Sample-complexity bounds.** A lower bound (any method) and an upper bound (the ML rule)
   on the traffic needed, computed exactly from the evidence graph under independent trials.
   Rashomon is greedy and thresholded, so the ML upper bound is not a proof about Rashomon.
   Its measured error lies between the bounds and close to the ML oracle (Theorem 4, §5.8).
4. **Constructive diagnosability.** A probe planner that greedily minimizes the localization
   error bound, fixing structural *and* statistical ambiguity (§4, §5.9). It has no
   approximation guarantee.
5. **Honest limits.** What cannot be solved, proved where possible: lying observers,
   single-burst faults (Proposition 6), silent data corruption, metastable feedback, and
   out-of-vocabulary faults. Negative results are reported, including one of my own designs
   that failed (§5.11, §7). Several limits found during this work were then reduced:
   pair-specific faults (§5.6), short outages (§5.7), and long-window calibration (§5.7).

**Headline.**

- *Simulator* (1,700 fault windows, 17 fault families, 300 healthy windows, seeds never used in
  development): 98.9% of faults localized to exactly the right instances at a 1.7% false-alarm rate. The
  best baseline, Flock on the same evidence graph, gets 93.7% (§5.2).
- *Real Kubernetes and Istio cluster* (third run: 234 fault and 50 healthy windows, analysis plan and code
  published before it started): 95.7% with 1 false alarm. Flock on the same evidence gets 85.9%, also with 1.
  The difference is significant (p = 1.6 × 10⁻⁶ after correction, §5.18). Every other detector gets at most 39%.
  The second run gave 91.8% against 88.2%, which was not significant. The first gave 76.9%; its errors were
  traced to how logs became tests, and fixed (§5.14).

Code: [`rashomon/`](../rashomon) (library), [`experiments/`](../experiments) (benchmark),
[`tests/`](../tests). How the runs were executed:
[RUNNING_ON_EC2.md](RUNNING_ON_EC2.md).

---

## 1. Model: the evidence graph

**Fault loci.** A vocabulary of components that can fail, at the granularity operators can act
on. In the benchmark topology (277 loci): per instance `X.ep:<endpoint>`, `X.srv` (request
handling), `X.proc` (process), `X.health` (health endpoint), `X.cli` (its client side:
connection pools, TLS config, resolver), `X.shard:<k>`; per service `svc:S.ep:<e>` (a bad
deploy of one endpoint everywhere), `svc:S.cli`, `edge:S->T` (client config for one
dependency), `svc:S.shard:<k>`; infrastructure `host:H.cpu`, `nic:H`, `tor:R`,
`zlink:A-B`, `zone:Z`, `lb:Z`, `ext:<ISP>`.

**Tests.** Every observation is a Bernoulli trial: *bad* = error, refusal, hang, or an
SLO-violating latency. Its **cover** is the set of loci whose failure could spoil it.

| observation | cover (what it exercises) |
|---|---|
| server-side span of RPC `A→X /e` (callee sidecar) | `X.ep:e, X.srv, X.proc, svc:S.ep:e, host:H(X).cpu, [shard]` |
| transport part of the same RPC (caller span − callee span) | `A.cli, svc(A).cli, edge:svc(A)->S, nic:H(A), nic:H(X), tor…, zlink…` |
| kubelet liveness/readiness probe of X | `X.health, X.proc` |
| load-balancer health check of X from zone Z | `X.health, X.proc, lb:Z, nic:H(X), …` |
| synthetic probe (ping, host benchmark, deep check) | as declared |

Tests with the same cover and baseline are aggregated into **groups** with `n` trials and `k`
bad ones, also counted per one-second **time bin** (`n_gt`, `k_gt`).

**Likelihood (noisy-OR / multiplicative survival).** Locus `f` has unknown intensity
`θ_f ≥ 0` (it spoils a test that exercises it with probability `q_f = 1 − e^{−θ_f}`), so

  P(test in group g is good) = exp(−s_g),  s_g = β_g + Σ_f A_gf θ_f,

where `β_g` is the healthy baseline hazard learned on healthy history. The per-group negative
log-likelihood `φ(s) = (n−k)s − k log(1 − e^{−s})` is convex
(`φ'' = k e^{−s}/(1−e^{−s})² ≥ 0`). It is defined for `k = 0` and `k = n`, and each group
counts in proportion to its sample size. The model itself is standard: noisy-OR fault-symptom
models (Steinder & Sethi), product-of-health binomial models (Kaleidoscope, Instana), and
log-binomial regression in statistics. The likelihood is what differs from the network
tomography baselines. Deepview fits log success ratios by least squares (Lasso), and the log
breaks down when every request on a path fails (`k = n`). NetBouncer fits success
probabilities by least squares in product form, which is defined at both extremes but is not a
binomial likelihood. Its authors report that this non-convex form works better than their
convex log-transformed variant.

**Differential observability is the structure of `A`.** A health check and a user request
disagree because their covers differ. The disagreement is informative exactly where the
columns of `A` differ.

## 2. What can and cannot be known

Write `A_O` for the cover matrix of the tests an observer set `O` produces, and `P_θ` for the
distribution of all test outcomes under intensities `θ`. Theorems 1–2 are standard
identifiability facts from network tomography and group testing
([Ma et al.](https://arxiv.org/pdf/1509.06333) on k-identifiability;
[Tang et al.](https://people.ece.cornell.edu/atang/pub/11/ToSP11.pdf) on unique non-negative
solutions; the [group-testing monograph](https://arxiv.org/pdf/1902.06002)). They are stated
here because they turn the gray-failure intuition into checkable conditions on a concrete
service graph.

**Theorem 1 (invisibility).** If `A_O θ = A_O θ'`, then `P_θ = P_θ'`: no method using only
`O`'s tests can distinguish `θ` from `θ'`. In particular, a locus whose column of `A_O` is
zero is *blind*: every fault on it is indistinguishable from health.

*Proof.* The outcome distribution depends on `θ` only through `s = β + A_O θ`. ∎

*Corollary (the gray-failure statement, formally).* With health checks only, `A_O` has
non-zero columns only for `X.health`, `X.proc` and the probe path. Every data-path locus
(`X.ep:e`, `X.srv`, shards, client-side loci, dependencies) is blind. "Healthy to monitoring,
failing users" is exactly a fault on a zero column. More probing of the *same* covers cannot
help; only tests with *different* covers can.

**Theorem 2 (identifiability).**
(a) Single faults are identifiable iff every column of `A_O` is non-zero and no two columns
are proportional. In the 0/1 case: identical columns. Identical columns form **structural
classes**, the finest resolution any method can achieve.
(b) A set of at most `k` faults is identifiable iff no two distinct non-negative `k`-sparse
vectors have the same image `A_O θ`. The non-negative null-space condition is necessary and
sufficient; `k`-disjunctness of the support pattern is a convenient sufficient condition.
`rashomon.identify` checks both on a given design.

*Proof.* (a) If columns `f ≠ f'` are proportional, `A(t e_f) = A(t' e_{f'})` for suitable `t, t'`
and Theorem 1 applies. Conversely, if `A(t e_f) = A(t' e_{f'})` with `t, t' > 0`, the columns
are proportional. Since `s` determines `P` and, through the per-group bad rates, vice versa,
distinct images give distinct distributions. (b) is the same argument with `k`-sparse
non-negative vectors. ∎

**Theorem 3 (locality barrier for per-subject voting).** Consider any rule that decides
whether to convict subject `X` using only observations *about X*, i.e. the outcomes of calls to
`X` reported by its observers `O_1, …, O_r`. This is the design of Panorama-style
bounded-look-back voting. Peer-relative outlier detection is *not* covered: it compares `X`
with its peers, so it also uses observations about other subjects. Let H₁ be "`X`'s request handling fails
with probability `q`" and H₂ be "every observer's client side fails with probability `q`" (an
overloaded or misconfigured caller fleet). If the observers' client sides are exercised only
by calls to `X` within the rule's input, then the rule convicts `X` with the same probability
under H₁ and H₂. Its error on {H₁, H₂} is at least 1/2 under equal priors.

*Proof.* Each call to `X` has cover `{O_i.cli, …, X.srv, …}`. Under both hypotheses its bad
probability is `1 − e^{−β−θ}` with the same `θ`, independently across calls. So the joint law of
the rule's input is identical under H₁ and H₂. ∎

The result is Theorem 1 restricted to per-subject data. The limit is classical in
system-level diagnosis: in the PMC model, a faulty tester's verdict is unreliable, and
diagnosis needs enough independent testers
([survey](https://www.inf.ufpr.br/roverli/files/2011-acm-csur-duarte_jr-ziwich-albini_.pdf)).
Panorama's own evaluation reports this failure mode: "When there were many such overloaded
followers, however, the leader was falsely convicted as UNHEALTHY even though the actual
issues were within the observers" ([Panorama, OSDI 2018, §7.6](https://www.usenix.org/conference/osdi18/presentation/huang)).
The escape is *joint* inference across subjects. Under H₂ the observers' calls to *other*
targets also fail, so the observer columns differ from `X`'s column, and Theorem 2 applies. The
evidence graph includes those calls by construction. Server-side sidecar observations give a
second escape: they have covers without the caller's client side.

**Theorem 4 (how much traffic localization needs).** The pattern, an ML upper bound plus a
Fano-type lower bound, is the one used for noisy group testing
([Atia & Saligrama](https://arxiv.org/pdf/0907.1061)). It is stated here for arbitrary cover
matrices with per-group baselines, and evaluated numerically on the benchmark graph. Trials
are assumed independent. Under bin-level dependence (Proposition 5), a heuristic correction is
to replace `n_g` by the effective sample size `n_g/φ_g`. Fix a single fault of intensity `q`
placed uniformly over `C` classes. Let `bc_g = √(p₁p₀) + √((1−p₁)(1−p₀))` be the per-trial
Bhattacharyya coefficient between group `g`'s faulty and healthy bad-rates. Let
`BC(f,f') = Π_{g ∈ cov(f) Δ cov(f')} bc_g^{n_g}`, and `BC(f,H)` the same against the no-fault
hypothesis. Then:

- *any* localizer has error  `P_e ≥ max( (1/C) Σ_{(f,f')∈M} (1 − √(1 − BC(f,f')²)),  1 − (Ī + log 2)/log C )`
  for every matching `M` of class pairs (first term), with `Ī ≤ C⁻² Σ KL(P_f‖P_{f'})` (Fano);
- the maximum-likelihood rule has error  `P_e ≤ (1/C) Σ_f min(1, Σ_{f'≠f} BC(f,f') + BC(f,H))`.

The pairwise term needs a matching with *many* close pairs to bite: a single close pair
contributes at most about `BC²/(2C)`. The benchmark graph has one near-confusable pair per
instance (`X.srv` and `X.proc`), so the bound is informative there (§5.8). The upper bound is
for the exact ML rule, not for Rashomon's thresholded greedy search. Rashomon is compared with
it empirically.

*Proof sketch.* Upper bound: `P(L_{f'} ≥ L_f | f) ≤ BC(f,f')` (Chernoff at exponent 1/2), a
union over alternatives, and the trivial bound 1. Lower bound: for the uniform prior, the Bayes
error is `1 − C⁻¹ ∫ max_f p_f`. Bound `max_f p_f` by the sum over matched pairs of
`max(p_f, p_{f'})` plus the unmatched densities, use `∫ max(p,p') = 1 + TV`, and use
`TV ≤ √(1 − BC²)`. Fano is standard. ∎

*Consequence.* With traffic `n_g = λ ν_g`, `log BC(f,f') = −λ d(f,f')`, where
`d(f,f') = Σ_{g∈fΔf'} ν_g D_B(g)`. The ML error falls below ε once
`λ ≳ (log C + log 1/ε)/d_min`. No method gets below ε unless `λ ≳ log(1/(2Cε))/(2 d_min)`, and
by Fano `λ ≳ log C / d̄_KL`. So the required traffic is `Θ(log C / d)` whenever pairwise
distances are comparable. The constant is governed by the *closest pair* of classes. Both
bounds are computed exactly from `A`, `n`, `β` with two sparse products
(`experiments/exp_limits.py`), and the closest pairs are exactly what probe planning (§4)
should separate.

**Proposition 5 (calibration under dependent outcomes).** Bad outcomes are not independent: a
400 ms GC pause spoils every request that arrives during it. Assume dependence is confined to
time bins (bins independent, arbitrary dependence inside a bin). For a candidate class `c` at
the fitted model, let `U_t` be `c`'s score in bin `t` and `I_t` its Fisher information. Then
`φ̂_c = T'/(T'−1) · Σ_t r_t² / Σ_t I_t`, with `r_t = U_t − I_t ΣU/ΣI`, is the cluster-robust
(sandwich) estimate of the variance inflation. Referring the scaled likelihood ratio `LR/φ̂_c`
to `F(1, T'−1)` is the usual quasi-likelihood approximation with estimated dispersion. It is
an approximation, not a proved property: it needs bins of comparable size, and cluster-robust
tests are known to over-reject when only a few clusters carry the signal
([MacKinnon & Webb](https://ageconsearch.umn.edu/record/274713/files/qed_wp_1387.pdf)). It
tends to `χ²₁` as `T' → ∞`. Here `T'` is the number of informative bins. Bursts that straddle a
bin edge break the independent-bins assumption slightly. §5.4 checks the calibration
empirically under heavy GC bursts of up to 1.5 s, and with 0.5 s and 2 s bins. Under independence `φ̂_c → 1`
and no power is lost. References: Wedderburn (1974, Biometrika), quasi-likelihood; Liang &
Zeger (1986, Biometrika), GEE / sandwich; McCullagh & Nelder, *Generalized Linear Models*
(1989), F tests with estimated dispersion; Bester, Conley & Hansen (2011, J. Econometrics),
inference with few clusters. The boundary (`θ ≥ 0`) mixture `½χ²₀ + ½χ²₁` follows
[Self & Liang (1987)](https://pages.stat.wisc.edu/~larget/Stat998/Fall2015/Self-Liang-1987.pdf).

**Proposition 6 (the single-burst limit).** Suppose the null hypothesis allows arbitrary
dependence within bins, as Proposition 5 does in order to be robust. Then no test can reliably
detect a fault that is confined to a single bin. The process "each bin is entirely bad with
probability β (the healthy bad-rate) and entirely good otherwise" is a legal null. Conditioned
on exactly one bad bin, it *is* a single-bin outage. Hence for any rejection region `R` of
level α,

  P_outage(R) ≤ α / (T β (1−β)^{T−1}).

With `T = 30`, `β = 10⁻³`, `α = 0.01`, power is at most about 0.34. For `k` separate outages the
corresponding bound grows like `α k!/(Tβ)^k` and stops binding at `k ≥ 2`. Two consequences
follow. (i) Short single outages, such as one crash-loop restart in a window, need either a
null that knows the scale of healthy bursts (a stationarity assumption; my attempt at this
failed, §5.11) or *longer windows* that contain several outages (§5.7). (ii) This is a property
of the problem, not of the algorithm.

## 3. The algorithm (Rashomon)

Per evaluation window (default 30 s, one-second bins):

0. **Classes.** Merge loci with identical columns into structural classes (Theorem 2). Report
   blind loci (zero columns) separately; nothing can be said about them.
1. **Screen.** One sparse mat-vec gives every class's Rao score at the current model. Each score
   is divided by a one-step robust dispersion, and the top `m = 8` candidates are kept. If all of
   them are rejected in step 2, the search continues down the list. A class also gets a place on it if
   it covers an anomalous group whose failures recur in separate bins, whatever its score (§5.17).
2. **Refit exactly.** For each candidate, refit the convex likelihood with it added (projected
   Newton on the few active columns, warm-started). Its significance is `LR/φ̂_c` against the
   Bonferroni boundary critical value at `α/C`. Use `F(1, T'−1)` when `φ̂_c > 1` (dispersion
   estimated), else `χ²`. A candidate must also have intensity `q ≥ q_min = 0.01`. A weaker one is
   accepted only if it covers a group that the residual test (step 6) finds anomalous: it then names
   an alarm the window raises anyway, and is marked as weak (§5.15).
3. **Choose by likelihood.** Among the *significant* candidates, accept the one with the largest
   likelihood gain. Dispersion decides significance, never ranking; otherwise noise in `φ̂`
   ranks near-equivalent explanations. Example: `X.srv` vs `X.proc`, which differ only by three
   kubelet probes.
4. **Prune.** After each acceptance, drop any active class whose drop-one test is no longer
   significant.
5. **Alternatives.** For each finding, swap it with each overlapping class and refit. Classes
   within a likelihood factor of 20 are reported as plausible alternatives with relative
   weights.
6. **Residual test.** Groups still significantly worse than the fitted model (per-group temporal
   Pearson dispersion, `α/G`) are reported as **unexplained**: detection without a vocabulary
   explanation, typically a fault outside the vocabulary.
7. **Horizons (streaming).** Run steps 0–6 on the trailing 30 s *and* on a longer horizon
   (60–120 s), each at `α/2`. The longer horizon's findings take precedence. A shorter horizon
   adds a finding only on instances the longer one leaves unexplained. The short horizon gives
   detection latency; the long one catches flapping faults that no 30 s window can certify
   (Proposition 6). Baselines `β` must come from at least about four times the longest horizon
   of healthy history (§5.7).

8. **Shared-resource consolidation** ([`rashomon/shared.py`](../rashomon/shared.py)). One cause can
   hurt its users unevenly: on the real cluster, a CPU hog slowed 23% of one pod's requests and
   0.1% of another's on the same node. A locus has one intensity, so steps 1–4 describe such a
   fault as several narrower findings. Those findings are merged into the shared locus `F` (a pod
   for its endpoints; a host, NIC, rack, … for its pods) when `F`'s *remainder*, the tests `F` can
   spoil that no finding explains, is itself degraded. The test is a one-sided score test of
   `θ_F > 0` with the same in-window dispersion, at `α` divided by the number of shared loci tested.
   Independent faults leave the remainder healthy, so they are merged with probability at most
   about `α`. If `F` is already a finding, narrower findings inside it become its components.
   The report lists the members. When one narrower locus covers the whole remainder (typical of a
   host with two pods), both readings fit identically, and the report gives both (§5.13).

**Optional vocabulary: pair loci.** `Observer(..., pairs=True)` adds one locus `pair:A->B` per
caller and callee instance pair that can talk. It covers only the transport tests of calls from
`A` to `B`, and it stands for a per-peer connection pool, TLS state or firewall rule. It is also
the locus a *lying* observer `A` maps to (§7). It increases the number of classes `C`, and with
it the Bonferroni divisor, by about half (277 → 406 loci on the benchmark).

Output (from `Diagnosis.report()` on a real benchmark window):

```
Rashomon diagnosis: 1 finding(s), 0 unexplained anomaly group(s); …
  [1] cart-1.cli: intensity q=0.318, LR=4501.0, p=…, phi=1.00, evidence 912/2871 bad
      confidence 97%; plausible alternatives: svc:cart.cli (3%)
```

Defaults: α = 0.01 per window (familywise, all classes), `q_min = 0.01`, at most 8 faults,
bins of 1 s, at least 8 informative bins for the sandwich. Nothing is tuned on fault data.
Complexity: each step is sparse mat-vecs over the evidence graph plus small dense Newton
solves. Diagnosis takes ~16 ms per window on the benchmark (277 loci); scaling to 10⁵ loci
is in §5.10.

## 4. Making a system diagnosable: probe planning

Theorem 4 turns diagnosability into a number that can be optimized before any incident.
`plan_probes_stat` (in `rashomon/identify.py`) greedily adds, from a catalog of candidate
synthetic probes, the probe that most reduces the ML error bound

  U = mean_f min(1, Σ_{f'} BC(f,f') + BC(f,H)).

The criterion, minimizing a Bhattacharyya bound on the error of choosing among fault models,
is published for control input design
([Blackmore & Williams](https://skoge.folk.ntnu.no/prost/proceedings/cdc-ecc05/pdffiles/papers/2941.pdf)).
Probe planning for *identifiability* is classical ([Rish et al.](https://research.ibm.com/publications/adaptive-diagnosis-in-distributed-systems),
[deTector](https://www.usenix.org/system/files/conference/atc17/atc17-peng.pdf), NetBouncer).
What is new here is only the application of the statistical criterion to a probe catalog for
service telemetry. Unlike deTector's submodular objective, the greedy minimization of `U`
carries no approximation guarantee. The summed bound can also be loose when there are clusters
of near-identical hypotheses.

A probe running `n` times per window adds `n·log bc < 0` to `log BC(f,f')` for every pair it
separates (covers exactly one of them), and to `log BC(f,H)` for every locus it covers. So
each candidate's effect is one vectorized update. One objective handles *structural* ambiguity
(BC = 1), *statistical* weakness (BC close to 1), and blindness. A classical separating-system
planner (`plan_probes`) only sees the first.

The catalog in the benchmark (404 candidates) contains host-pair pings, host CPU benchmarks,
per-endpoint deep health checks, and a fast node-local liveness probe. On the benchmark graph
the planner's first picks are liveness probes. They are the only observation that separates
`X.proc` from `X.srv`, which by default are told apart by three kubelet probes per 30 s
(BC = 0.88 even at q = 0.1). Then come per-endpoint deep checks.

## 5. Evaluation

### 5.1 Setup

**Simulator.** A discrete-event simulator of a microservice deployment: 10 services, 29
instances, 18 hosts (3 zones × 2 racks × 3 hosts), 277 fault loci, 200 user requests/s with
fan-out RPCs. It models sidecar spans on both sides of every call, kubelet probes every 10 s,
zonal load-balancer health checks, GC pauses (bursts that spoil every request arriving
during the pause), and TCP retransmission delays. Windows are 30 s with 1 s bins. Baselines
`β` and latency thresholds `τ` come from 120 s of preceding healthy traffic.

**Faults.** 17 families with randomized locus, intensity and mode: `endpoint_5xx`,
`handler_hang`, `fail_slow`, `shard_fault`, `nic_loss`, `tor_loss`, `zlink_loss`,
`host_contention`, `observer_fault` (a caller's client side, the Panorama §7.6 case),
`client_misconfig`, `bad_deploy`, `health_broken`, `crash`, `ext_isp`, `intermittent`, and two
or three simultaneous faults (`multi_2`, `multi_3`). Two more families appear only in their
own studies: `proc_flap` (crash-loop restarts, §5.7) and `pair_fault` (out of vocabulary,
§5.6). The faults are gray: during fault windows only 1.26% of user requests violate the SLO,
against 0.066% in healthy windows.

**Detectors.** Rashomon and nine baselines run on *identical* telemetry. The production
baselines are Kubernetes probes, LB health checks, server-side metrics, Envoy outlier
detection, and peer-relative outlier detection. The research baselines are Panorama-style
per-subject voting, 007 voting, Deepview, and Flock. The last three run on Rashomon's own
evidence graph, so they differ only in inference.

**Protocol.** Each run has a `cal` split of healthy windows, used *only* to set each tuned
baseline's threshold to a 5% false-alarm target, and a `train` split of fault windows, used
*only* to choose Flock's `p_bad` from {0.03, 0.1, 0.3}. Everything is reported on a separate
`test` split. Rashomon is not tuned: `α = 0.01` per window and `q_min = 0.01` were fixed
before the benchmark. Development used one seed range. The headline uses a
**confirmation** range (seed offset 10⁷) that was first run only after the code was frozen.
Variants added later (multi-horizon, pair loci, Newey–West) were designed on the development,
window-study and out-of-vocabulary seeds, then run once on the confirmation seeds.

**Metrics.** *False-alarm rate*: share of healthy test windows with any alarm, including an
"unexplained" residual. *Detection*: share of fault windows with an alarm. *Exact
(instances)*: the set of blamed instances equals the true set; a service-level or
infrastructure locus blames all the instances it covers. *Exact (loci)*: the set of blamed
structural classes equals the true set (§2: a class is the finest resolution any method can
reach). Every fault window in the confirmation run is identifiable (checked with
`rashomon.identify`), so exact localization is achievable in principle.

### 5.2 Main result

Confirmation run: 1,700 fault windows (100 per family) and 300 healthy test windows.

| detector | false alarms | detection | exact (instances) | exact (loci) |
|---|---|---|---|---|
| **Rashomon** (α = 0.01, untuned) | 1.7% | 99.8% | **98.9%** | **98.6%** |
| Rashomon + pair loci | 1.7% | 99.7% | 98.8% | 98.5% |
| Rashomon + consolidation (§3 step 8) | 1.7% | 99.8% | 98.8% | 98.5% |
| Flock (same evidence graph, `p_bad` tuned) | 0.7% | 96.7% | 93.7% | 93.3% |
| Flock on raw counts | 4.3% | 98.4% | 92.2% | 91.5% |
| Deepview (same graph) | 53.7% | 70.1% | 58.8% | 49.0% |
| 007 voting (same graph) | 6.0% | 74.3% | 1.5% | 0.5% |
| Panorama-style per-subject voting | 3.3% | 34.7% | 9.1% | – |
| Peer-relative outlier detection | 1.7% | 61.1% | 40.3% | – |
| Server-side metrics | 3.0% | 71.7% | 25.9% | – |
| Envoy outlier detection | 0.0% | 14.2% | 9.1% | – |
| Kubernetes probes | 0.0% | 13.6% | 11.9% | – |
| LB health checks | 0.0% | 1.5% | 1.3% | – |

![Main benchmark](figures/main_benchmark.png)

Health checks and probes see almost nothing (1.5–13.6% detection): this is differential
observability, measured. Per-subject voting detects a third of the faults and localizes 9%.
The joint methods on the evidence graph are in a different class. Among them, Rashomon is
the most accurate at a comparable false-alarm rate. The development run (different seeds)
gives the same picture: Rashomon 0.3% false alarms and 99.2% exact, Flock 0.3% and 94.8%.
Diagnosis takes about 18 ms per window.

### 5.3 By fault family (exact instances, confirmation)

| family | Rashomon | Flock | Deepview | peer outlier | server metrics | k8s probes |
|---|---|---|---|---|---|---|
| bad_deploy | 99 | 81 | 47 | 0 | 46 | 0 |
| client_misconfig | 100 | 99 | 75 | 0 | 21 | 0 |
| crash | 100 | 99 | 100 | 92 | 45 | 100 |
| endpoint_5xx | 94 | 82 | 49 | 67 | 70 | 0 |
| ext_isp | 100 | 100 | 46 | 0 | 0 | 0 |
| fail_slow | 100 | 98 | 68 | 52 | 43 | 0 |
| handler_hang | 100 | 95 | 63 | 89 | 0 | 0 |
| health_broken | 98 | 99 | 3 | 0 | 0 | 100 |
| host_contention | 100 | 100 | 75 | 38 | 15 | 0 |
| intermittent | 100 | 99 | 62 | 89 | 83 | 0 |
| multi_2 | 99 | 88 | 40 | 29 | 11 | 2 |
| multi_3 | 95 | 87 | 16 | 7 | 6 | 0 |
| nic_loss | 99 | 98 | 83 | 65 | 7 | 0 |
| observer_fault | 100 | 100 | 44 | 64 | 39 | 0 |
| shard_fault | 98 | 98 | 74 | 74 | 54 | 0 |
| tor_loss | 99 | 83 | 76 | 19 | 0 | 0 |
| zlink_loss | 100 | 87 | 78 | 0 | 0 | 0 |

The largest gains over Flock are on faults with many affected tests and overlapping covers:
service-wide bad deploys, rack and zone-link loss, and two or three simultaneous faults.
There, fixed good and bad rates misfit, and a continuous intensity per locus does not.
`observer_fault`, the case that defeats per-subject voting (Theorem 3), is localized exactly
in every window by both joint methods.

### 5.4 Noise model: why the in-window sandwich matters

Same engine and evidence; only the treatment of dependent (bursty) outcomes changes. The
"stress" run uses heavy GC noise (pause rate 0.2/s, mean 150 ms, up to 1.5 s).

| treatment of bursts | false alarms (normal) | exact inst. (normal) | false alarms (stress) | exact inst. (stress) |
|---|---|---|---|---|
| none (binomial, independent trials) | 82.3% | 34.1% | 98.0% | 2.3% |
| binomial + persistence (≥ 2 of 3 sub-windows) | 17.0% | 77.8% | 44.0% | 42.5% |
| fixed global dispersion from healthy history | 20.7% | 74.6% | 20.3% | 55.5% |
| fixed per-family dispersion from healthy history | 14.0% | 83.5% | 15.3% | 64.1% |
| + per-locus history tier (two-tier, §5.11) | 28.3% | 77.6% | 19.7% | 68.1% |
| **in-window cluster-robust (Rashomon)** | **1.7%** | **98.9%** | **1.7%** | **84.6%** |
| in-window, Newey–West lag 1 | 2.0% | 98.9% | 2.3% | 82.6% |

![Noise ablation](figures/noise_ablation.png)

Only the in-window estimate holds the false-alarm rate near nominal in both regimes. Every
history-based alternative is calibrated for an *average* burst level, and a window with more
bursts than average then looks like a fault. Under stress, Rashomon's accuracy drops (84.6%)
because bursts hide real signal, but its false-alarm rate does not move. Flock's rises from
0.7% to 3.7% and its accuracy falls to 66.2%.

**Bin width.** The sandwich assumes bins are independent, and bursts that straddle a bin edge
violate that. Same seeds, 30 s windows:

| bin width | Rashomon false alarms | exact inst. | Newey–West lag 1 false alarms | exact inst. |
|---|---|---|---|---|
| 0.5 s | 4.0% | 97.6% | 1.0% | 96.7% |
| 1 s (default) | 0.5% | 97.5% | 0.5% | 95.8% |
| 2 s | 1.0% | 94.6% | 1.5% | 92.4% |

With 0.5 s bins, GC pauses regularly straddle bin edges, so adjacent bins are correlated. The
plain sandwich then underestimates the dispersion, and false alarms rise to 4.0%. Adding a
Newey–West (Bartlett) lag-1 term across adjacent bins (`Rashomon(hac_lag=1)`) restores
calibration (1.0%) at a cost of about one point of accuracy. At the default 1 s bins the lag
term gains nothing and costs 1.7 points. 2 s bins lose power, because 15 bins leave few degrees
of freedom (`proc_flap`: 32% at 2 s against 80% at 1 s). So the default stays 1 s without the
lag term. The lag term is the fix when bins must be shorter than the longest common burst.

### 5.5 Telemetry and vocabulary ablations (confirmation)

| variant | false alarms | detection | exact inst. | exact loci |
|---|---|---|---|---|
| Rashomon, sidecar spans (both sides) + probes | 1.7% | 99.8% | 98.9% | 98.6% |
| client-side spans only (no callee view) | 3.3% | 99.1% | 90.2% | 95.1% |
| per-edge metrics only (no spans) | 2.7% | 95.6% | 80.4% | 69.4% |
| no observer-side loci (`*.cli`, `edge:*` removed) | 1.7% | 99.8% | 86.2% | 83.5% |
| instance-level loci only (coarse) | 1.7% | 87.8% | 66.9% | – |

The callee-side view of each call matters (+8.7 points). It gives tests whose covers exclude
the caller. Observer-side loci matter as much (+12.7 points). Without them, a broken caller
must be explained by blaming the things it calls, which is Theorem 3's failure mode moved into
the vocabulary.

### 5.6 Out-of-vocabulary and pair-specific faults

`pair:A->B`: calls from instance `A` to instance `B` fail (a stale pooled connection, per-peer
TLS state, a host-pair firewall rule). It is also exactly what a *lying* observer `A` about
`B` looks like. 200 windows:

| detector | detect | blames B alone | blames a bystander | honest | names `pair:A->B` |
|---|---|---|---|---|---|
| Rashomon + pair loci | 100% | **0.0%** | 1.0% | **99.0%** | **98.0%** |
| Rashomon (default vocabulary) | 100% | 7.0% | 11.5% | 83.5% | – |
| Flock | 93% | 6.5% | 8.5% | 80.0% | – |
| binomial + persistence | 97% | 7.0% | 22.5% | 69.5% | – |
| Panorama-style voting | 9.5% | 0.0% | 5.5% | 4.0% | – |
| 007 voting | 64% | 1.0% | 64.0% | 0.0% | – |

"Honest" means an alarm in which nothing outside {A, B} is blamed, and B is never blamed
alone. Without pair loci, Rashomon flags the closest vocabulary explanation (usually `A.cli`)
*and* reports an unexplained residual in 91.5% of windows, so the operator learns that the
vocabulary did not fit. With pair loci, the fault is named exactly in 98% of windows. The
in-vocabulary accuracy is unchanged (§5.2), so pair loci are the recommended default.

### 5.7 Window length, horizons and calibration history

Same seeds for every row: 17 families plus `proc_flap` (40 windows each) and 200 healthy test
windows. `proc_flap` is a process that crash-loops with 1–3 s outages, a few times a minute.

| window | baseline history | Rashomon false alarms | exact inst. | `proc_flap` exact | Flock false alarms | Flock exact inst. |
|---|---|---|---|---|---|---|
| 10 s | 120 s | 0.0% | 74.2% | 0% | 3.5% | 73.8% |
| 30 s | 120 s | 0.5% | 97.5% | 80% | 0.5% | 94.2% |
| 60 s | 240 s | 1.5% | 99.2% | 100% | 0.0% | 95.6% |
| 120 s | 120 s | 5.0% | 99.3% | 100% | 1.5% | 98.3% |
| 120 s | 480 s | 0.5% | **99.9%** | 100% | 0.5% | 98.6% |
| **30 s + 120 s horizons** (α/2 each) | 480 s | **0.0%** | 99.7% | **100%** | – | – |

Two findings. First, Proposition 6 in action: one 30 s window cannot certify a single short
outage against a burst-robust null (80% at 30 s, 0% at 10 s). Several outages in a longer
horizon can be certified (100%). The two-horizon detector keeps 30 s detection latency for
persistent faults and certifies flapping ones at 120 s, with no false alarms in 200 healthy
windows. Second, the 5.0% false-alarm rate in the 120 s row with 120 s of history is a
*calibration* artifact. The baselines `β` were then estimated from as much data as the test
window contains, so their estimation error is as large as the test noise. With history four
times the window, the rate is back to 0.5%. The rule is to keep at least about 4× the longest
horizon of healthy history. Production systems have days of it.

### 5.8 Distance to the information-theoretic limit

Single faults placed uniformly over all 249 classes of the benchmark graph (including the
hard ones), intensity `q`, traffic scaled by `λ` relative to one 30 s window (400 trials per
point). Error = not exactly the true class.

| q | λ | lower bound (any method) | ML oracle | Rashomon | ML upper bound |
|---|---|---|---|---|---|
| 0.1 | 0.1 | 0.168 | 0.225 | 0.285 | 0.682 |
| 0.1 | 0.5 | 0.091 | 0.180 | 0.195 | 0.346 |
| 0.1 | 1 | 0.076 | 0.158 | 0.188 | 0.312 |
| 0.1 | 2 | 0.050 | 0.113 | 0.152 | 0.284 |
| 0.03 | 1 | 0.121 | 0.198 | 0.235 | 0.480 |
| 0.03 | 2 | 0.102 | 0.177 | 0.215 | 0.361 |
| 0.01 | 1 | 0.159 | 0.347 | 0.693 | 0.770 |

![Limits](figures/limits.png)

At the benchmark's traffic (`λ ≥ 0.5`) and `q ≥ 0.03`, Rashomon is within 2–4 points of the ML
oracle. The oracle knows that exactly one fault is present and picks the most likely class.
Rashomon must also decide whether there is a fault at all, at `α = 0.01`. At lower traffic
the gap widens (14 points at `q = 0.03`, `λ = 0.1`), and almost all of it is abstention. At `q = 0.01` (1% of a component's requests spoiled), most of
Rashomon's error is abstention (55 of the 69 points): too little evidence to clear a
familywise test. Both bounds say the remaining error is mostly not recoverable at this traffic.
The dominant confusable pair is `X.srv` and `X.proc` (BC = 0.88 at `q = 0.1`), separated only
by three kubelet probes per window. That is what probe planning should fix.

### 5.9 Probe planning

Same setting (`q = 0.1`, `λ = 1`). Each added probe runs once per second.

Trials are independent of §5.8's, so the no-probe row differs slightly from it.

| plan | probes | Rashomon error | ML oracle error |
|---|---|---|---|
| none | 0 | 19.8% | 16.5% |
| structural (separating system) | 7 | 16.8% | – |
| random from the catalog | 12–60 | 18–21% | – |
| statistical planner (§4) | 12 | 15.8% | – |
| statistical planner | 30 | 9.5% | – |
| statistical planner | 60 | **4.8%** | **1.5%** |

![Planning](figures/planning.png)

Random probes do not help: they rarely separate the pairs that matter. The structural
planner stops once every class is separable *in principle* (7 probes). The statistical planner
keeps going where separation is weak, and its first picks are node-local liveness probes that
split `X.proc` from `X.srv`. In the full simulator, the 30-probe plan raised exact-locus
accuracy from 95.4% to 96.5% (false alarms 1%), and `proc_flap` detection from 77% to 85% at
30 s.

### 5.10 Scalability

Synthetic four-tier evidence graphs, 30 bins, one core:

| loci | groups | tests per window | time (1 / 2 / 3 faults) | exact |
|---|---|---|---|---|
| 1,000 | 5,000 | 1.0 M | 0.018 / 0.026 / 0.038 s | 100% |
| 10,000 | 50,000 | 10 M | 0.11 / 0.15 / 0.18 s | 100% |
| 30,000 | 150,000 | 30 M | 0.40 / 0.50 / 0.62 s | 100% |
| 100,000 | 500,000 | 100 M | 1.7 / 2.1 / 2.7 s | 100% |

![Scale](figures/scale.png)

Time grows roughly linearly in the size of the evidence graph. A 100,000-locus deployment
fits a 10 s diagnosis cadence on one core.

### 5.11 Negative results

1. **Per-locus history dispersion ("two-tier") failed.** The design added a second test
   that used each locus's burstiness learned on healthy history, to catch single short
   outages (Proposition 6). It had a 28.3% false-alarm rate on confirmation (19.7% under
   stress). Heavy-tailed burst counts make a variance-ratio estimate from history unreliable
   for any particular window. It is off by default and kept as an ablation. The horizon
   approach (§5.7) solves the problem it targeted.
2. **Fixed dispersion and persistence filters do not calibrate** (§5.4): 14–21% and 17%
   false alarms, worse under stress.
3. **Tuning α on healthy data did not help.** Choosing α on the `cal` split to hit 5% false
   alarms (`rashomon_cal`) gave 5.3% false alarms and 97.1% exact, worse than the untuned
   default. Extra alarms bought nothing.
4. **Short windows lose short outages** (§5.7): 10 s windows certify none of the `proc_flap`
   faults, where Flock detects them. Flock has no burst-robust null, and the price is paid
   in healthy windows under stress (3.7% false alarms, and 20% on raw counts).
5. **The first long-window run had 5% false alarms**, traced to calibration history no longer
   than the window (§5.7).

### 5.12 Operating point: false alarms per day

A per-window rate of 1% is about 29 false alarms a day at one 30 s window every 30 s, which
is too many for paging. The level `α` sets this trade-off, and it needs no fault data.
Confirmation run (600 healthy and 1,700 fault windows):

| α per window | false alarms (of 600) | detection | exact inst. | stress: false alarms | stress: exact inst. |
|---|---|---|---|---|---|
| 10⁻⁸ | 0 | 86.4% | 81.9% | 0 | 63.9% |
| 10⁻⁶ | 0 | 95.4% | 92.8% | 0 | 72.9% |
| 10⁻⁴ | 0 | 98.9% | 98.1% | 0 | 79.1% |
| 10⁻³ | 0 | **99.6%** | **99.2%** | 1 | 83.2% |
| 10⁻² (default) | 7 | 99.8% | 98.9% | 9 | 84.6% |
| 5·10⁻² | 24 | 99.8% | 97.1% | 28 | 83.2% |

**A simulated week.** 20,160 healthy windows (seven days of 30 s windows):

| α per window | false alarms | rate | per day |
|---|---|---|---|
| 10⁻² (default) | 241 | 1.20% | 34 |
| 10⁻³ | 23 | 0.11% | 3.3 |
| 10⁻⁴ | 6 | 0.03% | 0.9 |
| 10⁻⁶ | 0 | < 0.02% (95% bound) | < 0.6 |

The measured rate follows α closely down to 10⁻³ and is about three times the nominal value at
10⁻⁴, where the F approximation is stretched furthest. For paging, use α = 10⁻³: it costs
nothing measurable on the confirmation run (99.6% detection, 99.2% exact) and gives about three
false alarms a day. Keep 10⁻² for a dashboard.

### 5.13 Shared causes with uneven impact

The first run on a real cluster exposed a failure the simulator had not: a CPU hog on one node was
reported as eight separate pod-level findings, because it hurt some pods 200 times more than others.
Consolidation (§3 step 8) was designed for this. To measure it, the simulator gained uneven host
faults (each instance on the host is slowed with probability `q·U`, `U` uniform on [0, 1]) and a
control built to provoke wrong merges: two *independent* faults on instances of the same host.
150 windows per row, α = 0.01, seeds not used for its design.

**Hosts with 4–5 instances** (the usual situation in Kubernetes):

| fault | exact locus, before | exact locus, after | wrong merges |
|---|---|---|---|
| host fault, uneven impact | 10.0% | **84.7%** | 0 |
| host fault, even impact | 99.3% | 100.0% | 0 |
| NIC loss | 98.7% | 98.7% | 0 |
| two random faults | 95.3% | 94.7% | 0 |
| two independent faults on one host (control) | 96.7% | 96.7% | **0** (95% bound 2.5%) |
| healthy (400 windows) | – | – | 0 |

![Consolidation](figures/shared.png)

**Hosts with 1–2 instances** (the default benchmark topology): uneven host faults improve from 63.3%
to 92.0%. The control does badly, 29.3% before *and* after, and 57 of 150 windows are merged
wrongly. That is not a tuning problem. On a host with two instances, "host fault, uneven" and "one
fault on each instance" predict exactly the same data, and no third instance can refute the host.
The report says so: 55 of the 57 merges are marked ambiguous, and 54 name the two true faults as the
other reading. One further wrong merge occurred among 150 windows with two random faults.

On the main benchmark, whose host faults are even, consolidation changes nothing that matters (98.8%
against 98.9% exact, same false-alarm rate).

### 5.14 A real cluster

**Setup.** Kubernetes 1.33 (kind, three workers pinned to separate CPU cores), Istio 1.27 sidecars, and
Google's Online Boutique: 10 services, 23 application pods, Redis, three load generators, about 120
user requests per second and 1,400 calls per second. The evidence is what a mesh already records:
both sidecars' access logs for every call, and the kubelet's journal. Code: [`testbed/`](../testbed).

**Faults** use real mechanisms, not simulated outcomes: Envoy fault filters on one pod, one
endpoint, one client or one edge; random packet drop between two pods (`iptables`); packet loss on a
node's interface (`tc netem`); a CPU hog on a node; a CPU limit lowered on a running pod; killing a
container; and two faults at once. Windows last 30 s, in random order, one at a time.

**First run: 156 fault and 30 healthy test windows.** The method was frozen before these windows were
analyzed, and they were analyzed once. Baselines had their thresholds set on 30 other healthy
windows, and Flock its `p_bad` on 13 other fault windows.

| detector | false alarms | detected | exact pods (95% interval) | exact fault |
|---|---|---|---|---|
| **Rashomon** (pair loci, consolidation) | 0 of 30 | 90.4% | **76.9%** (70–83) | **71.8%** |
| Rashomon without consolidation | 0 of 30 | 90.4% | 69.9% (62–77) | 64.7% |
| Flock (same evidence graph) | 1 of 30 | 96.2% | 75.0% (68–81) | 65.4% |
| Peer outlier detection | 7 of 30 | 75.6% | 35.3% (28–43) | – |
| Server-side metrics | 6 of 30 | 89.7% | 32.7% (26–40) | – |
| Deepview (same evidence graph) | 3 of 30 | 43.6% | 23.7% (18–31) | 17.3% |
| Panorama-style voting | 0 of 30 | 11.5% | 8.3% (5–14) | – |
| Kubernetes probes and restarts | 0 of 30 | 9.0% | 8.3% (5–14) | – |
| Envoy outlier detection | 0 of 30 | 5.8% | 4.5% (2–9) | – |

**This is much worse than the simulator's 98.9%, and Rashomon does not beat Flock here.** They are right
in different windows (16 only Rashomon, 13 only Flock; McNemar p = 0.71). Both are far ahead of
everything else in the table, including Deepview on the same evidence. Per fault, exact pods out of
12:

| fault | had any effect | Rashomon | Flock | peer outlier | server metrics |
|---|---|---|---|---|---|
| bad deploy of one endpoint | 12 | 12 | 11 | 0 | 7 |
| one client broken | 12 | 12 | 11 | 10 | 9 |
| one observer broken (load generator) | 12 | 12 | 11 | 0 | 0 |
| one service-to-service edge | 12 | 12 | 12 | 0 | 3 |
| one pod returns errors | 12 | 12 | 11 | 12 | 8 |
| one endpoint returns errors | 12 | 11 | 11 | 9 | 11 |
| one pod slow | 12 | 11 | 9 | 6 | 2 |
| host CPU contention | 12 | 11 | 11 | 0 | 0 |
| one pod-to-pod path drops packets | 12 | 10 | 12 | 0 | 0 |
| two faults | 12 | 7 | 3 | 3 | 1 |
| CPU limit lowered | 6 | 5 | 4 | 6 | 0 |
| container killed | 12 | **4** | 11 | 9 | 10 |
| node packet loss | 12 | **1** | 0 | 0 | 0 |

**Why it failed.** Every cause was in how logs became tests, not in the inference:

- *Node packet loss.* The bad interface was found in all 12 windows, but slow pods were blamed as well.
  Some of a pod's work never reaches a log. The frontend's home page does a DNS lookup, and a lost
  packet there costs exactly the resolver's 5 s timeout. The cart talks raw TCP to Redis. Checkout drops
  the trace context on its currency calls. This hidden waiting was counted as the server's own time.
- *Timeouts.* The frontend abandons ad requests after 100 ms. A request delayed by the network reached
  the ad service already cancelled and was logged there as a failure.
- *Container killed.* One outage is one burst, which the burst-robust test refuses to certify
  (Proposition 6). The kubelet knew the container had died, and that was not in the evidence.
- *CPU limit.* Limits were drawn without regard to what the pod used. 6 of the 12 changed nothing at
  all, and no detector could have been right about them.

**Fixes** (made on the first run's windows, which became development data):

1. An interface *reaches* the slow-request tests of the pods behind it. It is never convicted on them.
   Once convicted on its own tests, it explains a slow pod unless that pod also shows errors the
   network cannot cause, or is more than three times as affected.
2. Calls that lost their trace context are subtracted from the caller's own time.
3. A cancelled call is judged by how long the server held it.
4. "The container stayed up" is a test, once per second. Tests that exercise a single locus can convict
   it on their own.

Rescored on the same windows, exact pods rise to 89.9% of 169 faults, with 0 alarms in 60 healthy
windows. That number is optimistic, because the fixes were designed on these windows.

**Second run: 195 fault and 90 healthy test windows.** New seed. The code was frozen (tag `run2-frozen`)
and the [analysis plan](../results/real_run2/PLAN.md) published before any test window was analyzed. They
were analyzed once.

| detector | false alarms | detected | exact pods (95% interval) | exact fault |
|---|---|---|---|---|
| **Rashomon** (pair loci, consolidation) | 0 of 90 | 99.0% | **91.8%** (87–95) | **85.6%** |
| Rashomon without consolidation | 0 of 90 | 99.0% | 79.0% (73–84) | 64.1% |
| Flock (same evidence graph) | 6 of 90 | 99.0% | 88.2% (83–92) | 76.9% |
| Peer outlier detection | 7 of 90 | 73.8% | 42.6% (36–50) | – |
| Server-side metrics | 16 of 90 | 88.2% | 33.8% (28–41) | – |
| Deepview (same evidence graph) | 6 of 90 | 42.1% | 26.2% (20–33) | 11.8% |
| Panorama-style voting | 0 of 90 | 22.1% | 15.9% (11–22) | – |
| Envoy outlier detection | 0 of 90 | 13.3% | 10.8% (7–16) | – |
| Kubernetes probes and restarts | 0 of 90 | 8.2% | 7.7% (5–12) | – |

![Real cluster, second run](figures/real_run2.png)

Against the three criteria in the plan:

- **The fixes hold on new windows.** 91.8% is clearly above 76.9%. The old version, run afterwards on these
  same windows, gets 75.9%, so the two runs are about equally hard and the gain comes from the fixes
  (34 windows only the new version gets right, 3 only the old one).
- **An advantage over Flock in finding the right pods is not demonstrated.** Rashomon alone is right in 17
  windows, Flock alone in 10 (p = 0.25). The fixes corrected the evidence, and Flock reads the same
  evidence: it rose from 73.8% to 88.2%. What matters most is the evidence graph, which both share.
- **False alarms are controlled:** 0 of 90, a 95% upper bound of 4.0%.

Two comparisons were not planned and are supporting evidence only. Rashomon names the exact fault more
often (85.6% against 76.9%, p = 0.006) and raised fewer false alarms (0 against 6 of 90, p = 0.03).

Exact pods out of 15:

| fault | Rashomon | old version | Flock | peer outlier | server metrics |
|---|---|---|---|---|---|
| bad deploy of one endpoint | 15 | 15 | 14 | 0 | 12 |
| one client broken | 15 | 15 | 15 | 14 | 7 |
| one observer broken (load generator) | 15 | 15 | 14 | 0 | 0 |
| one service-to-service edge | 15 | 15 | 13 | 0 | 8 |
| one pod returns errors | 15 | 15 | 15 | 14 | 13 |
| one pod slow | 15 | 13 | 14 | 15 | 1 |
| node packet loss | 14 | 1 | 10 | 0 | 0 |
| CPU limit lowered | 14 | 4 | 14 | 14 | 3 |
| container killed | 13 | 9 | 14 | 12 | 12 |
| one endpoint returns errors | 13 | 13 | 13 | 11 | 10 |
| host CPU contention | 12 | 13 | 13 | 0 | 0 |
| one pod-to-pod path drops packets | 12 | 12 | 14 | 0 | 0 |
| two faults | 11 | 8 | 9 | 3 | 0 |

"Detected" counts any alarm. In 7 of the 193 detected windows the alarm was an anomaly the method could not
explain, with no component named. The 16 misses, and what differed between the runs, are in
[results/real_run2](../results/real_run2/README.md).

### 5.15 A flaw found in the second run: weak faults hiding strong ones

In window 277 of the second run, one node lost 1.2% of its packets while one client failed 6% of its calls.
The alarm fired and nothing was named, although the client's likelihood ratio was 950. The best-scoring
candidate was the right network card, at intensity 0.9%, just under `q_min = 1%`, so it was rejected. The next
seven on the shortlist were rejected for the same reason: they overlap the card. The client was ninth.

Skipping weak candidates is not enough. In window 204, with the same packet loss alone, it would convict an
innocent pod pair that happens to sit above 1%. The search now does two things (§3, steps 1 and 2):

- If the whole shortlist is rejected, it continues down the list.
- A locus below `q_min` may be named if it covers a group the residual test already finds anomalous. The
  window raises an alarm either way; the change is that the alarm gets a name.

The second rule cannot add an alarm. The first can, because more candidates are tested, though all at the same
Bonferroni level: it added one in 20,160 healthy windows.

| | before | after |
|---|---|---|
| Second real run, exact pods (195 faults) | 91.8% | 93.3% |
| First real run, exact pods (156 faults) | 90.4% | 92.3% |
| Real healthy test windows with an alarm | 0 of 120 | 0 of 120 |
| Simulator, exact instances / false alarms | 98.8% / 1.7% | 98.8% / 1.7% |
| Simulator with heavy bursts | 84.4% / 1.7% | 84.4% / 1.7% |
| Simulated healthy week, false alarms at α = 10⁻³ | 23 of 20,160 | 23 of 20,160 |
| Simulated healthy week, false alarms at α = 10⁻² | 241 of 20,160 | 242 of 20,160 |

No real fault window whose pods were right became wrong. **The two real-cluster gains are optimistic**,
because the flaw was found in these windows; §5.18 tests the result on new ones. There are two
costs. In three windows the pods stay right but the exact fault, right before, now has an extra or a
different name. And in window 135, a CPU hog too mild to identify, the alarm used to name nothing and now
names two pods on the affected host instead of the host.

The tables in §5.2–§5.13 come from the version before this change (tag `run2-frozen`). With it, Rashomon
without consolidation moves from 98.9% to 98.8% on the main benchmark. An ablation that ignores
burstiness gets worse (34.1% to 17.2%), because its longer search finds more false candidates.
[`results/weak_faults/`](../results/weak_faults) has the full tables.

### 5.16 One real outage, replayed

On 14 July 2025 Cloudflare's resolver 1.1.1.1 was unreachable for about an hour. RIPE Atlas probes were querying
it, and Quad9, once an hour. With the method fixed before the incident observations were fetched
([plan](../results/atlas/PLAN.md)), each query got two possible causes: its probe or the path to its resolver.

In the outage hour 106 of 230 probes timed out on Cloudflare and 21 on Quad9. Rashomon named the Cloudflare path,
blamed no probe, and raised nothing in the 48 hours around it. A majority vote missed the outage (46%). A
threshold at the highest rate seen in calibration caught it and raised one other alarm, on Quad9.

This is one large, documented outage that a simple threshold also finds. It tests separating a failing path
from failing observers on public data. It does not test burst handling, detection delay or naming an internal
cause. Details: [`results/atlas/`](../results/atlas/README.md).

### 5.17 Quiet routes, double counting and abandoned calls

The remaining misses of both real runs showed three more errors. Each was first written as a failing test.

1. **Quiet routes.** A route that carries one call a second and fails in two or more separate seconds raised an
   alarm with nothing named. With a tiny healthy failure rate its robust score is about the number of bad
   seconds, however unlikely those failures are, so it never reached the shortlist. It now gets a place. It
   must still pass the same likelihood test, and failures in adjacent seconds count as one burst.
2. **One failure counted twice.** Checkout drops the trace context on some calls. When such a call failed, the
   caller was blamed, and so was its own endpoint for returning an error. The failed call is now
   matched to its parent by time, only when exactly one request on the pod can contain it.
3. **Abandoned calls.** When the calling program hangs up first, the network path is no longer blamed.

Old and new version on the same windows:

| | before | after |
|---|---|---|
| Second real run, exact pods / exact fault (195 faults) | 93.3% / 86.2% | 95.9% / 92.8% |
| First real run, exact pods / exact fault (156 faults) | 92.3% / 88.5% | 94.2% / 91.0% |
| Flock on the same evidence, exact pods, second / first run | 88.2% / 84.0% | 88.7% / 84.0% |
| Real healthy test windows with an alarm | 0 of 120 | 0 of 120 |
| Simulator, both benchmarks (4,940 windows) | | no diagnosis changed |
| Simulated healthy week, false alarms at α = 10⁻³ / 10⁻² | 23 / 242 of 20,160 | 23 / 242 of 20,160 |

No real window got worse, in pods or in exact fault. **These gains are optimistic**: the errors were found in these
windows. The test on new windows is §5.18. The new rules change no diagnosis of the full method on the simulator, so it shows only
that they do no harm.

**What is left.** Of the 17 misses in 351 faults, 8 left no measurable trace: 6 CPU limits set above what
the pod used, and 2 paths with no failed call in the logs. 3 were CPU faults on a host or a cart pod that were
mild or spread to its neighbour. The other 6 are failure rates of 3–8% on quiet routes and endpoints.
[`results/quiet_routes/`](../results/quiet_routes) has every changed window.

### 5.18 Third run: the comparison with Flock

The second run left two questions open: is Rashomon better than Flock on a real cluster, and do the fixes of §5.15
and §5.17 help on windows they were not made on? A third run answers them: new seed, 234 fault and 50 healthy
test windows, code frozen (tag `run3-frozen`) and [plan](../results/real_run3/PLAN.md) published before it
started. The plan named two comparisons with Flock, corrected together by Holm's method. The machine
collected and analyzed everything by itself, once.

| detector | false alarms | detected | exact pods (95% interval) | exact fault |
|---|---|---|---|---|
| **Rashomon** (pair loci, consolidation) | 1 of 50 | 99.6% | **95.7%** (92–98) | **92.7%** |
| Rashomon, version of the second run | 1 of 50 | 99.6% | 95.3% | 89.3% |
| Rashomon without consolidation | 1 of 50 | 99.6% | 89.7% (85–93) | 70.9% |
| Rashomon without pair loci or consolidation | 1 of 50 | 99.6% | 82.9% (78–87) | 62.8% |
| Flock (same evidence graph) | 1 of 50 | 98.3% | 85.9% (81–90) | 77.4% |
| Peer outlier detection | 4 of 50 | 76.5% | 38.9% (33–45) | – |
| Server-side metrics | 1 of 50 | 85.0% | 36.3% (30–43) | – |
| Deepview (same evidence graph) | 1 of 50 | 43.6% | 25.2% (20–31) | 14.5% |
| Panorama-style voting | 0 of 50 | 20.9% | 15.4% (11–21) | – |
| Kubernetes probes and restarts | 0 of 50 | 9.4% | 9.4% (6–14) | – |
| Envoy outlier detection | 0 of 50 | 6.8% | 5.6% (3–9) | – |

![Real cluster, third run](figures/real.png)

- **Rashomon beats Flock on both planned measures.** Exact pods: right alone in 24 windows against 1, adjusted
  p = 1.6 × 10⁻⁶. Exact fault: 37 against 1, adjusted p = 5.7 × 10⁻¹⁰. No setting of Flock gets above
  85.9%, even chosen in hindsight.
- **The lead comes from faults that hit many pods.** Host CPU 16 against 9 of 18, node packet loss 18 against 12,
  two faults 18 against 12. This is what consolidation (§3 step 8) is for: without it Rashomon gets
  89.7%. On the other ten fault types the two are close (5 windows against 1, p = 0.22).
- **The later fixes are not shown to help with the pods:** 95.7% against 95.3%, 4 windows against 3, p = 1. For the
  exact fault the evidence is weak: 92.7% against 89.3%, p = 0.039, not corrected for the two tests.
- **False alarms:** 1 of 50, within the planned limit of 2. The 95% upper bound is 10.5%.

**An unplanned finding.** That false alarm, and 6 of the 10 misses, name a cart pod nobody had touched. The logs show
it really was frozen: in at least 12 of the 347 windows one cart pod briefly took 0.1–1 s to answer 16–60 calls, with no
injected fault that explains it. No pod of the other six back-end services did so. All of them count as errors in the table, as planned. Not held against either method,
the scores are 98.3% and 89.7%.

The two runs disagree about the size of the lead (4 points, then 10). The version of the second run was new to the windows of both; over
their 429 faults it gets 93.7% against Flock's 86.9%. Every miss is in
[results/real_run3](../results/real_run3/README.md).

### 5.19 Sixty-two real outages

All faults so far were injected, apart from the single outage of §5.16. This study asks whether the method names the culprit in outages that happened by
themselves. The answer key is 79 outages of a network or a country from Cloudflare's quarterly reports. The evidence is something else:
RIPE Atlas probes that ping three root servers every four minutes. The 16 outages before July 2023 set the analysis. Plan, answer key and
code were published before the measurements of the 63 later ones were downloaded; one of them could not be downloaded.

Each probe gives one test per hour (cut off or not) and one per root server. Possible causes are networks, countries, the platform, the
root servers and the paths from a network or country to a root server. On the 39 outages that left a visible mark:

| Method | Exactly right | Right one named | Quiet windows with a name |
|---|---|---|---|
| Rashomon | 22 of 39 (56%, 41–71) | 25 | 5 of 123 |
| Flock, same graph | 20 of 39 (51%, 36–66) | 21 | 1 of 123 |
| Majority of probes | 1 of 39 (3%, 0–13) | 10 | 51 of 123 |

- **Against the majority rule** the lead is clear: 21 outages against 0, Holm-adjusted p = 1.9 × 10⁻⁶.
- **Against Flock** it is not shown: 3 against 1, p = 0.63. This was expected, and written in the plan. Each probe counts once per outage,
  so the in-window dispersion, the part that Flock lacks, has nothing to work on. Looser settings, tried afterwards, raise both methods to 28
  of 39, at the price of more names on quiet days (9 for Flock, 12 for Rashomon).
- **Misses are mostly silence** (12 of 17). With at least 30 points more probes in trouble than normal, 20 of 25 outages are named exactly;
  with fewer, 2 of 14.

Details, every miss and two announced checks: [`results/incidents/`](../results/incidents/README.md).

### 5.20 The correction on other localizers, on measured data only

A reviewer asked whether the in-window correction is justified under dependence, estimated baselines and adaptive search, and whether
other systems can use it. This study answers with measured data only, from four sources: the outages of §5.19 at the level of single
four-minute rounds, two applications measured by the authors of RCAEval, the hardware traces of the Flock authors with their own code, and
the third cluster run. Plan and code were published (tag `measured-frozen`) before the test windows were scored.

**The correction** ([`confirm`](../experiments/measured/clustered.py)) takes the names that a localizer gives and the counts per cluster of
trials. Three changes against §3:

1. *Several groupings.* The dispersion is computed for clusters of time at two or three widths, and for clusters of observers. The largest
   p-value counts. It is valid if the clusters of at least one grouping are independent (intersection–union argument).
2. *Estimated baselines.* A baseline error is the same in all time bins, so time bins cannot see it. Clusters of observers can. With few
   observers, the variance of the baseline is added: one plus window trials over calibration trials.
3. *A gate.* Nothing is named unless a remaining component also passes its single test against the healthy state. A healthy window then
   gets a name only if one of C fixed tests fails at α/C. This bounds the chance by α for any search.

**Results** ([all tables](../results/measured/README.md)):

- The corrected tests stay at or below their nominal level on all four sources (levels 5%, 1%, 0.1%; 173,042 tests in quiet windows).
  Counted as independent, up to 38 times too many reject.
- Quiet windows with a name, of 1,037: Flock 101 → 20, Deepview 312 → 23, 007 38 → 1, Rashomon's search 519 → 41.
- Exact answers, of 552: Flock 424 → 385, Deepview 216 → 219, 007 186 → 295, Rashomon's search 338 → 399. The loss of the tuned Flock on the
  applications (121 → 99) is significant. Most of it is silence.
- A much stricter prior than in the planned grid (10⁻³⁰ to 10⁻⁴⁵) brings Flock alone to a similar trade-off. It has to be found with labelled faults.
- With the same later steps (direct evidence, consolidation), Flock reaches 211 exact pod sets on the cluster instead of 198. A part of
  the lead in §5.18 therefore came from these steps, not from the statistics.

## 6. Deploying it

The library is independent of the simulator: build an `Evidence` from any telemetry, call
`Rashomon().diagnose(evidence.build())`.

**Kubernetes + service mesh + OpenTelemetry (the reference deployment).**
- *Tests.* Use the client- and server-side spans of every RPC attempt (Istio/Linkerd/Envoy
  sidecars, or OpenTelemetry instrumentation), joined by request id or by trace and span id. When
  the caller's proxy retried, its duration spans several attempts plus back-off, so only the
  delivery outcome of the final attempt is a transport test, and each attempt the callee logged is
  a server test. Server test: bad if
  the callee errored locally, refused, hung, or its *self* time (server duration minus child
  durations) exceeded the latency SLO threshold. A server error caused by a failed required
  child is censored, so blame is not double-counted. Transport test: bad if the caller failed
  locally or `client duration − server duration` exceeded the network threshold. Kubelet probe
  results come from kubelet's `prober_probe_total` / probe events. LB checks come from target
  health. Synthetic probes come from a blackbox exporter.
- *Covers* from the Kubernetes API: pod → node (`host`), node → `topology.kubernetes.io/zone`
  (and rack labels if present), Service and route or gRPC method (`ep`), shard from request
  attributes, client identity from the calling pod.
- *Calibration.* Thresholds `τ = max(8 × median, p99)` per endpoint and path class, and
  baselines `β`, are learned on a trailing window of healthy traffic (e.g. the last day,
  excluding incident windows) and refreshed continuously.
- *Loop.* Every 5–10 s, diagnose the last 30 s, and a slower horizon (e.g. 120 s) for short
  outages (Proposition 6, §5.7), each at α/2. Use pair loci (§5.6), 1 s bins, consolidation
  (step 8), and α = 10⁻³ for paging (§5.12). Keep at least four times the longest horizon of
  healthy history for `β`. Emit findings with q, p-value,
  alternatives, and unexplained groups. Route by locus kind: instance → drain or restart;
  `svc:*.ep` → roll back the deploy; `*.cli` / `edge:*` → fix the *caller*, never eject the
  callee; host, NIC, ToR → cordon the node or move traffic; zone link or LB → shift traffic
  between zones.

**AWS.** Target-group health checks (ALB/NLB) are tests with cover `{health, proc, LB path}`.
X-Ray or ADOT traces provide both sides of each call. Availability zones are `zone:*` loci.
AWS's own gray-failure guidance detects zonal gray failures by comparing per-AZ outlier
metrics
([Advanced Multi-AZ Resilience Patterns](https://docs.aws.amazon.com/whitepapers/latest/advanced-multi-az-resilience-patterns/gray-failures.html);
[CloudWatch Contributor Insights outlier detection](https://aws.amazon.com/blogs/mt/detecting-gray-failures-with-outlier-detection-in-amazon-cloudwatch-contributor-insights)).
Rashomon generalizes that comparison to every locus, and separates observer-side from
target-side causes.

**Azure.** Application Insights *request* telemetry (server side) and *dependency* telemetry
(client side) are joined by `operation_Id`. Azure Load Balancer probes and AKS kubelet probes
are probe tests. Azure's SRE team describes the "blame game" between observers and targets as a
central practical problem
([Li & Huang, SREcon24 Americas](https://www.usenix.org/conference/srecon24americas/presentation/li)).
Theorem 3 says why per-subject approaches cannot resolve it, and §5 shows joint inference
does.

**Distributed databases.** Replicas and shards are loci (`X.shard:k`, `svc:db.shard:k`). Client
drivers are observers, and per-shard operations are tests. A bad shard on one replica is then
separable from a bad replica and from a bad client.

## 7. Limitations (what this does not solve)

**Provably out of reach for any method on the same evidence**

1. **A lying observer about a single target** is indistinguishable from a genuine pair-specific
   fault (Theorem 1: identical covers). Both are reported as `pair:A->B`; the target is not
   convicted on one observer's word (§5.6).
2. **One short outage in one window** cannot be certified against a burst-robust null
   (Proposition 6). Longer horizons certify repeated outages (§5.7).
3. **Two independent faults on a host with only two pods** fit exactly as well as one uneven host
   fault. Consolidation picks the single cause and reports the other reading (§5.13).
4. **Silent wrong answers** (HTTP 200, wrong content) lie on a blind column until some test checks
   correctness (Theorem 1).

**Limits of this method**

5. **Vocabulary.** A fault whose footprint matches no locus is detected, not named. Pair loci
   cover the commonest case (98% named); others need a new locus kind.
6. **Little traffic, little evidence.** A component that saw a few dozen calls in the window
   cannot be judged (§5.8). Probes help (§5.9).
7. **Greedy search**, no optimality guarantee; evaluated up to three simultaneous faults. The
   bounds of Theorem 4 assume independent trials and describe the ML rule, not Rashomon.
8. **No redundancy model.** Kaleidoscope and Instana model OR and k-of-N dependencies. Here a
   request that succeeds through a fallback counts as a good test of the path it took.
9. **Calibration** needs healthy history of at least four horizons, and a fault present in that
   history is absorbed into the baseline. The dispersion estimate is approximate: it needs
   enough bins, and bins longer than the common burst or a lag term (§5.4).
10. **No feedback model.** A retry storm is localized to the overloaded component, not to its
    trigger.

**Limits of the evidence**

11. The large-sample results come from a simulator I wrote. The real-cluster study (§5.14, §5.18) uses a
    real mesh, a real application and faults injected with real mechanisms, but it is one small
    cluster on one machine with synthetic load. The study of §5.20 adds two applications and a hardware testbed measured by others. The real outages (§5.16, §5.19) are outages of
    networks and countries, large enough to be reported, and the evidence there has no bursts within a window. They show no advantage over
    Flock. The method is **not** validated on production incidents in a service mesh;
    Kaleidoscope and Instana are.

## 8. Related work

A structured prior-art search (components, closest works, claims that needed repair) is in
[PRIOR_ART.md](PRIOR_ART.md). In short:

- **Gray failure and differential observability:** [Huang et al., HotOS 2017](https://www.microsoft.com/en-us/research/publication/gray-failure-achilles-heel-cloud-scale-systems/).
  The paper already argues that complementary observations from many components should be
  combined, and reports doing so for VM disk failures.
- **Panorama** (observers report evidence about subjects; bounded-look-back majority per
  subject; 15 real gray failures detected in under 7 s):
  [OSDI 2018](https://www.usenix.org/conference/osdi18/presentation/huang). Rashomon keeps
  Panorama's key input, observers' in-band evidence, and shows why per-subject decisions hit
  a limit (Theorem 3). Panorama's in-process evidence carries error context that sidecars do
  not see, and would add tests with new covers.
- **Probabilistic fault localization on bipartite graphs:** Steinder & Sethi
  ([2004](https://www.eecis.udel.edu/~sethi/papers/04/comnet04.pdf); noisy-OR, alternative
  hypotheses), Shrink, SCORE, Sherlock
  ([SIGCOMM 2007](https://microsoft.com/en-us/research/wp-content/uploads/2016/02/sherlock_sigcomm_07.pdf);
  inference graphs, per-client observation nodes, clients among the suspects, leak nodes),
  and [Gestalt](https://www.usenix.org/conference/atc14/technical-sessions/presentation/mysore)
  (a comparison of design choices across this family). Rashomon's model is in this lineage.
  It uses counts and continuous intensities instead of binary symptoms, and calibrated tests
  instead of ranked enumeration.
- **Gray-failure and service localization with product-of-health binomial models:**
  Kaleidoscope ([arXiv 1907.10203](https://arxiv.org/abs/1907.10203), SC20: client
  Store-Pings and server telemetry in a 36 PB Lustre deployment, explicitly framed as temporal
  and spatial differential observability, validated on 843 production incidents) and IBM
  Instana root-cause identification ([arXiv 2502.18240](https://arxiv.org/abs/2502.18240):
  Beta-binomial over dependency sets, minimal explanations, extra pings and health checks for
  ambiguous components). These are the closest works. Both have production validation, which
  this work lacks. Both model OR and k-of-N redundancy, which Rashomon does not. Both assume
  independent attempts, which Rashomon's dispersion correction relaxes.
- **Network tomography and localization:** Deepview ([NSDI 2018](https://homes.cs.washington.edu/~arvind/papers/deepview.pdf);
  Lasso, then hypothesis tests with false-discovery control; deployed at Azure),
  007 ([NSDI 2018](https://usenix.org/conference/nsdi18/presentation/arzani); voting),
  NetBouncer ([NSDI 2019](https://usenix.org/system/files/nsdi19spring_tan_prepub.pdf);
  identifiability-driven probing in Clos networks),
  deTector ([ATC 2017](https://www.usenix.org/system/files/conference/atc17/atc17-peng.pdf);
  greedy probe matrices with a submodular guarantee),
  Flock ([arXiv 2305.03348](https://arxiv.org/abs/2305.03348); greedy Bayesian inference with
  fixed good and bad rates, equivalence classes, a sufficient condition for greedy
  correctness), and NetScope (temporal variance for loss identifiability). Flock is the
  strongest baseline in §5 and runs on Rashomon's evidence graph.
- **Blame between client, network and server:** BlameIt, NetPoirot. These preclude any claim
  that observer-side blame is new.
- **Theory used:** identifiability ([Ma et al.](https://arxiv.org/pdf/1509.06333),
  [Tang et al.](https://people.ece.cornell.edu/atang/pub/11/ToSP11.pdf), group testing),
  system-level diagnosis (the PMC model), noisy group testing bounds
  ([Atia & Saligrama](https://arxiv.org/pdf/0907.1061)), Bhattacharyya-bound input design
  ([Blackmore & Williams](https://skoge.folk.ntnu.no/prost/proceedings/cdc-ecc05/pdffiles/papers/2941.pdf)),
  quasi-likelihood and sandwich inference (Wedderburn; Liang & Zeger; MacKinnon & Webb on few
  clusters), and boundary LRTs (Self & Liang).
- **Microservice RCA** (MonitorRank, MicroRCA, MicroRank, CIRCA, Eadro, BARO, RCD and others;
  [survey](https://arxiv.org/abs/2407.01710), [RCAEval](https://arxiv.org/abs/2412.17015)) mostly
  uses causal graphs, random walks, spectrum scores or learned models on metrics and traces.
  Spectrum-based methods share the input shape (pass/fail coverage matrices).
- **In-process and membership failure detection:** OmegaGen watchdogs
  ([NSDI 2020](https://www.usenix.org/conference/nsdi20/presentation/lou)), Lifeguard local
  health awareness for SWIM ([arXiv 1707.00788](https://arxiv.org/abs/1707.00788)). These are
  complementary: they produce more tests with new covers.
- **Production mechanisms used as baselines:** Kubernetes probes ([docs](https://kubernetes.io/docs/concepts/workloads/pods/probes/);
  defaults `periodSeconds 10`, `failureThreshold 3`), Envoy outlier detection
  ([docs](https://www.envoyproxy.io/docs/envoy/v1.24.6/api-v3/config/cluster/v3/outlier_detection.proto);
  `consecutive_5xx 5`, success-rate ejection at mean − 1.9 σ), LB health checks, server-side
  metrics, peer-relative outlier detection.

## 9. Reproducing

```
pip install -r requirements.txt
python -m pytest -q tests                                            # 22 unit tests, seconds

# main benchmark and stress run (2,470 scenarios each, ~8 min on 8 cores)
python experiments/run_eval.py --per-family 100 --healthy 300 --train-per-family 10 \
    --seed-offset 10000000 --out results/confirm_v4/eval_records.jsonl
python experiments/run_eval.py --per-family 100 --healthy 300 --train-per-family 10 \
    --seed-offset 20000000 --engine gc_rate=0.2,gc_mean_ms=150,gc_max_ms=1500 --out results/stress_v4/eval_records.jsonl
python experiments/evaluate.py --records results/confirm_v4/eval_records.jsonl --out results/confirm_v4
python experiments/alpha_curve.py --records results/confirm_v4/eval_records.jsonl

# false alarms in a simulated healthy week (§5.12)
python experiments/run_eval.py --per-family 0 --healthy 10080 --train-per-family 0 \
    --seed-offset 60000000 --out results/healthy_week/eval_records.jsonl
python experiments/healthy_fpr.py --records results/healthy_week/eval_records.jsonl
python experiments/alpha_curve.py --records results/healthy_week/eval_records.jsonl

# studies: each script's docstring has its exact command
python experiments/exp_shared.py; python experiments/exp_oov.py; python experiments/healthy_fpr.py
python experiments/exp_limits.py; python experiments/exp_planning.py --budget 60; python experiments/exp_scale.py
python experiments/make_figures.py

# real cluster (Ubuntu 24.04, 32 vCPU, Docker; ~4.5 h of collection)
bash testbed/setup.sh
python testbed/run.py --out /data/real --calib 20 --healthy 30 --healthy-test 90 --per-family 15 --train-per-family 1 --seed 12
python testbed/analyze.py --data /data/real --out results/real
python testbed/report.py --records results/real/eval_records.jsonl
# the third run, all of the above without a connection (docs/RUNNING_ON_EC2.md)
bash testbed/unattended.sh run3 run2-frozen --calib 20 --healthy 30 --healthy-test 50 --per-family 18 --train-per-family 1 --seed 13
```

The simulator runs give identical numbers when repeated. The tables in §5.2–§5.13 are from the version at
tag `run2-frozen`; §5.15 and §5.17 list what the later changes move. A real cluster does not: the seed fixes which
faults are injected and in what order, not the traffic. Machine setup:
[RUNNING_ON_EC2.md](RUNNING_ON_EC2.md). What each results directory holds:
[results/README.md](../results/README.md).
