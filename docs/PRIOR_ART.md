# Prior art review: "Rashomon" gray-failure localization

Reviewed 2026-12-25. Compared against [SOLUTION.md](SOLUTION.md) and `rashomon/`. Research only: no code was run against the project.

**Read this first.** "Not found" means my web searches and reading did not surface it. It does not mean it does not exist. The patent search was shallow (titles and summaries, no claim-level analysis). Section 5 says how deeply each source was read; most papers were read in the relevant sections only.

## 1. Verdict

- **The whole combination:** I found no single paper, patent or tool that does all six components.
- **The core idea exists several times over.** Sparse, likelihood-based localization on a bipartite or layered component-to-observation graph, from pass/fail end-to-end data, is in [Steinder & Sethi 2004](https://www.eecis.udel.edu/~sethi/papers/04/comnet04.pdf), [Sherlock 2007](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/sherlock_sigcomm_07.pdf), [Deepview 2018](https://homes.cs.washington.edu/~arvind/papers/deepview.pdf), [Kaleidoscope 2019/SC20](https://arxiv.org/pdf/1907.10203), [Flock 2023](https://arxiv.org/pdf/2305.03348) and [IBM Instana's RCI 2025](https://arxiv.org/pdf/2502.18240).
- **Joint inference for gray failure is not a new proposal.** The [HotOS 2017 gray failure paper](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf) itself calls for aggregating and inferring over many observers, and reports doing so for VM disk failures.
- **The theory is mostly known results restated:** identifiability (tomography, group testing), the locality barrier (system-level diagnosis), the bounds (union-Bhattacharyya and Fano).
- **Possibly new, all incremental:** (i) a per-candidate, time-bin cluster-robust dispersion inside a fault-localization likelihood-ratio test; (ii) a union-Bhattacharyya objective for choosing synthetic probes in service or network monitoring; (iii) the specific mix of caller-config and edge loci, two-sided RPC tests and kubelet/LB probes in one likelihood.
- **Defensible claim:** "a careful integration with better false-alarm calibration". A "new answer to differential observability" is not defensible.

## 2. Component-by-component

| Component | Closest prior work | Overlap | Precise difference |
|---|---|---|---|
| **1. Evidence graph** (tests ↔ loci) | [Steinder & Sethi](https://www.eecis.udel.edu/~sethi/papers/04/comnet04.pdf) symptom-fault map; [Sherlock](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/sherlock_sigcomm_07.pdf) Inference Graph; [Deepview](https://homes.cs.washington.edu/~arvind/papers/deepview.pdf) | Full | Only the telemetry source and locus vocabulary differ. |
| 1a. Caller and callee sidecar views of one RPC as separate tests | [NetPoirot](https://netdb.cis.upenn.edu/papers/netpoirot.pdf) (client-side signals to assign blame); [client-span use in microservice RCA](https://saurabhjha.one/pubs/CLOUD22/CLOUD22.pdf) | Partial | I found no work that splits one RPC into a server test and a transport test (caller minus callee) inside a tomography likelihood, with censoring of propagated child errors. |
| 1b. Observer/client-side loci | [Sherlock](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/sherlock_sigcomm_07.pdf) (per-client observations, clients among suspects); [Kaleidoscope](https://arxiv.org/pdf/1907.10203) (client node health is a factor in path availability); [BlameIt](https://homes.cs.washington.edu/~arvind/papers/blameit.pdf) (cloud/middle/client); [NetPoirot](https://netdb.cis.upenn.edu/papers/netpoirot.pdf) | Partial to full | The idea is established. Instance, service and caller→callee *config* loci as first-class candidates are a finer vocabulary. |
| 1c. Health checks, LB checks, synthetic probes as tests in the same graph | [Instana RCI](https://arxiv.org/pdf/2502.18240) (adds ping and health-check measurements to disambiguate); [Kaleidoscope](https://arxiv.org/pdf/1907.10203) (Store-Pings) | Partial | Instana proposes them as extra Boolean constraints; Rashomon puts them in one binomial likelihood with their own covers and baselines. |
| **2. Noisy-OR / multiplicative survival** | [Steinder & Sethi](https://www.eecis.udel.edu/~sethi/papers/04/comnet04.pdf) ("we assume a noisy-OR model"); [Sherlock](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/sherlock_sigcomm_07.pdf) noisy-max; [Deepview](https://homes.cs.washington.edu/~arvind/papers/deepview.pdf) and [NetBouncer](https://usenix.org/system/files/nsdi19-tan.pdf) product of success probabilities | Full | None. |
| 2a. Baseline (leak) learned from healthy history | [Flock](https://arxiv.org/pdf/2305.03348) good-path rate; [Sherlock](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/sherlock_sigcomm_07.pdf) "always troubled/down" leak nodes and historical response-time distributions | Full | Per-group baselines, no calibration on labelled faults (Flock calibrates its parameters on simulated faults). |
| 2b. Exact binomial MLE over continuous θ ≥ 0, convex | [Instana](https://arxiv.org/pdf/2502.18240) Beta-Binomial over product of health; [Kaleidoscope](https://arxiv.org/pdf/1907.10203) binomial over product of health; [log-binomial regression](https://researchers.mq.edu.au/en/publications/relative-risk-regression-reliable-and-flexible-methods-for-log-bi/) in statistics | Partial to full | The model is standard. Fitting it as a convex program with non-negativity is textbook GLM material. [Flock](https://arxiv.org/pdf/2305.03348) tried continuous-rate MLE and dropped it as too slow. |
| **3a. Structural equivalence classes** | [Flock](https://arxiv.org/pdf/2305.03348) (link equivalence classes); [Ma et al.](https://arxiv.org/pdf/1509.06333) | Full | None. |
| 3b. Greedy forward selection for MLE | [Flock](https://arxiv.org/pdf/2305.03348) greedy (with faster likelihood updates); SCORE/Shrink lineage (as described in [Sherlock §2](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/sherlock_sigcomm_07.pdf)); [007](https://usenix.org/system/files/conference/nsdi18/nsdi18-arzani.pdf) | Full | Exact convex refit per candidate instead of fixed rates. |
| 3c. Rao screening, boundary LRT, Bonferroni, pruning | [Deepview](https://homes.cs.washington.edu/~arvind/papers/deepview.pdf) (Lasso then p-values, Benjamini-Hochberg) | Partial | Testing calibrated significance for blame is Deepview's idea; this particular test sequence is standard stepwise GLM plus [Self & Liang](https://pages.stat.wisc.edu/~larget/Stat998/Fall2015/Self-Liang-1987.pdf) boundary theory. |
| 3d. Swap-based plausible alternatives | [Steinder & Sethi](https://www.eecis.udel.edu/~sethi/papers/04/comnet04.pdf) ("a set of alternative hypotheses"); [Sherlock](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/sherlock_sigcomm_07.pdf) ranked top-X with confidence | Partial to full | Different construction, same output. |
| 3e. Residual "unexplained" test | [Sherlock](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/sherlock_sigcomm_07.pdf) AT/AD nodes absorb "external factors not part of our model"; goodness-of-fit testing generally | Partial | An explicit per-group lack-of-fit report was not found in the localization papers I read. |
| **4. Per-candidate cluster-robust dispersion over time bins, F(1, T−1)** | General statistics: [GEE/sandwich](https://doi.org/10.1093/biomet/73.1.13), [quasi-likelihood F-tests](https://gksmyth.github.io/pubs/NoCountsNoVarPreprintJuly2017.pdf), [Rao-Scott design effects](http://www.asasrms.org/Proceedings/y2007/Files/JSM2007-000874.pdf) | None found in the domain; full as a statistical tool | [Flock](https://arxiv.org/pdf/2305.03348) assumes packets are affected independently. I found no localization or failure-detection paper applying this correction. **Most novel-looking element.** |
| **5a. Invisibility and identifiability** | [Ma et al.](https://arxiv.org/pdf/1509.06333) k-identifiability; [BNT bounds](https://arxiv.org/pdf/1903.10636); [deTector](https://www.usenix.org/system/files/conference/atc17/atc17-peng.pdf); [NetBouncer](https://usenix.org/system/files/nsdi19-tan.pdf); [unique non-negative solutions, 0/1 matrices](https://people.ece.cornell.edu/atang/pub/11/ToSP11.pdf); [group testing](https://arxiv.org/pdf/1902.06002) | Full | None. Theorem 1 is immediate from the model. |
| 5b. Locality barrier | [PMC-model diagnosability](https://www.inf.ufpr.br/roverli/files/2011-acm-csur-duarte_jr-ziwich-albini_.pdf); [Panorama §7.6](https://www.usenix.org/system/files/osdi18-huang.pdf); [HotOS 2017](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf) | Full in substance | The one-paragraph formalization for service observers is new wording of a known limit. See §4(b). |
| 5c. Sample-complexity bounds (matching/Fano lower, union-Bhattacharyya ML upper) | [Atia & Saligrama](https://arxiv.org/pdf/0907.1061) (ML upper bound + Fano lower bound for noisy group testing); [Scarlett & Cevher](https://arxiv.org/pdf/1602.00875) (converse for arbitrary test matrices) | Partial to full | Evaluating them numerically for a given service cover matrix was not found. The inequalities are standard. |
| 5d. Single-bin outage power bound | [Inference with very few treated clusters](https://ageconsearch.umn.edu/record/274713/files/qed_wp_1387.pdf) | Partial | I found no identical statement. It is a two-line conditioning argument. |
| **6a. Probe selection for diagnosability** | [Rish et al. active probing](https://research.ibm.com/publications/adaptive-diagnosis-in-distributed-systems) (and [patent](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7389347)); [Natu & Sethi](https://www.eecis.udel.edu/~elloyd/papers.d/telcom08.pdf); [Zheng et al.](https://arxiv.org/pdf/1207.1418); [deTector](https://www.usenix.org/system/files/conference/atc17/atc17-peng.pdf); [NetBouncer](https://usenix.org/system/files/nsdi19-tan.pdf); [D-Pingmesh](https://arxiv.org/pdf/2610.29787) | Full for greedy identifiability and information-gain planning | The separating-system planner is classical. |
| 6b. Greedy minimization of a Bhattacharyya error bound | [Blackmore & Williams](https://skoge.folk.ntnu.no/prost/proceedings/cdc-ecc05/pdffiles/papers/2941.pdf) (input design minimizing a Bhattacharyya bound on model-selection error); [Bajović et al.](https://arxiv.org/abs/1011.4910) (Chernoff-distance sensor selection) | Partial | Same criterion family, other domains. Not found for service or network probes. |

## 3. Closest works

### 3.1 Flock (Harsh et al., [arXiv 2305.03348](https://arxiv.org/pdf/2305.03348))
**Does:** Bayesian network over links/devices → paths → flows; greedy MLE with a fast incremental likelihood update; active, passive and INT telemetry.
**Overlap:** binomial bad-packet likelihood, noisy-OR-like path failure, greedy sparse inference, equivalence classes (it reports the theoretical maximum precision they imply).
**Rashomon adds:** continuous fault intensity, significance testing, dispersion correction, software and observer-side loci, probe planning.
**Rashomon lacks:** path uncertainty (ECMP), a sufficient condition for greedy correctness (Theorem 2 there), scale (the paper evaluates 88K links and millions of flows).
**Adopt or cite:** its incremental likelihood update for scaling; its greedy-optimality analysis, since Rashomon's greedy has no guarantee. Note its stated choice: a variable-rate MLE "was too slow".

### 3.2 Sherlock (Bahl et al., [SIGCOMM 2007](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/sherlock_sigcomm_07.pdf); related [patent](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/8443074))
**Does:** multi-level inference graph from client-observed response times over services, hosts, routers and links; three states (up, troubled, down); ranked assignments of at most k faults.
**Overlap:** evidence graph, noisy-max, "a separate observation node for every client", leak nodes, ranked alternatives, and SLO-violation ("troubled") as a failure signal.
**Rashomon adds:** convex continuous intensities instead of enumeration, statistical tests, identifiability analysis.
**Rashomon lacks:** automatic dependency discovery, and explicit failover and load-balancer meta-nodes (OR-type dependencies). Rashomon relies on knowing each attempt's actual cover.
**Adopt or cite:** failover/selector semantics for cases where the replica chosen is unobserved.

### 3.3 Kaleidoscope (Jha et al., [arXiv 1907.10203](https://arxiv.org/pdf/1907.10203), [SC20](https://par.nsf.gov/servlets/purl/10293041))
**Does:** gray-failure and fail-slow localization in a 36 PB Lustre deployment. Client "Store-Pings" plus server-side telemetry; a factor graph in which path availability is the product of component health (client, networks, servers) and successes are binomial, with Beta priors.
**Overlap:** very close to components 1, 2 and 1b, explicitly framed as "temporal and spatial differential observability". Monitor placement follows an identifiability condition.
**Rashomon adds:** calibrated sparse testing, dispersion, error bounds, statistical probe planning, microservice loci.
**Rashomon lacks:** production validation (the paper reports 843 real incidents), redundancy-aware factors, cause diagnosis (overload versus failure).
**Adopt or cite:** must cite. It is missing from SOLUTION.md §8.

### 3.4 IBM Instana root cause identification (Jha et al., [arXiv 2502.18240](https://arxiv.org/pdf/2502.18240))
**Does:** industry RCA for microservices. A request type succeeds only if every component in its dependency set is healthy; Beta priors on health; binomial success counts; a Boolean version picks "the minimal set of atomic components to explain the observed symptoms".
**Overlap:** multiplicative survival, binomial likelihood, sparsest explanation, differential observability tied to distinguishability, extra ping and health-check measurements to separate ambiguous components.
**Rashomon adds:** convex MLE with significance control, baselines, dispersion, quantitative identifiability and probe planning.
**Rashomon lacks:** OR and k-of-N dependencies, informative priors (for example, recently deployed services), a commercial deployment.
**Note:** it assumes independent attempts, the assumption Rashomon's dispersion correction relaxes.

### 3.5 Deepview (Zhang et al., [NSDI 2018](https://homes.cs.washington.edu/~arvind/papers/deepview.pdf))
**Does:** localizes VM disk gray failures at Azure across compute, network and storage using log-linear Lasso, then hypothesis testing with false-discovery control. Deployed.
**Overlap:** the global bipartite view that defeats per-component blame, sparse explanation, principled thresholds.
**Rashomon adds:** binomial weighting by sample size, no log of zero-success paths, many more locus kinds, identifiability.
**Rashomon lacks:** production use; FDR control, which may be better than Bonferroni when several faults are real.

### 3.6 Probabilistic fault localization lineage ([Steinder & Sethi 2004](https://www.eecis.udel.edu/~sethi/papers/04/comnet04.pdf), [2002](https://www.eecis.udel.edu/~sethi/papers/02/noms02.pdf); [Shrink](https://www.microsoft.com/en-us/research/?p=153806); [Gestalt](https://www.usenix.org/conference/atc14/technical-sessions/presentation/mysore))
**Does:** noisy-OR bipartite fault-symptom inference under lost and spurious symptoms, end-to-end service failure diagnosis, alternative hypotheses. Gestalt compares the design choices across this whole family.
**Overlap:** components 1–3 in outline, two decades earlier.
**Rashomon adds:** rates and counts instead of binary symptoms, significance testing, convexity.
**Adopt or cite:** cite the lineage; use Gestalt's taxonomy to position the inference choices.

### 3.7 NetBouncer (Tan et al., [NSDI 2019](https://usenix.org/system/files/nsdi19-tan.pdf))
**Does:** active probing plan with a proof of link identifiability in Clos networks; device detection; regularized least squares on link success probabilities. Run in Azure for three years.
**Overlap:** product-form survival, identifiability-driven probe design.
**Rashomon adds:** likelihood-based testing, non-network loci, statistical (not only structural) probe planning.
**Point to address:** the paper says its non-convex form "has better performance than its corresponding convex representation". Its convex form is a log-transformed least squares, not a binomial MLE, so say so explicitly.

### 3.8 Panorama and the gray failure paper ([OSDI 2018](https://www.usenix.org/system/files/osdi18-huang.pdf), [HotOS 2017](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf), [SREcon24](https://www.usenix.org/system/files/srecon24americas_slides-li.pdf))
**Does:** defines differential observability; turns components into observers; per-subject bounded-look-back majority.
**Overlap:** the problem, and the motivation for joint inference. Panorama reports: "When there were many such overloaded followers, however, the leader was falsely convicted as UNHEALTHY even though the actual issues were within the observers." HotOS: "leveraging the observations from a large number of different components that are complementary to each other can help uncover gray failure rapidly".
**Rashomon adds:** the inference Panorama does not do.
**Rashomon lacks:** in-process evidence with error context, which gives covers that sidecars cannot see. [Lifeguard](https://arxiv.org/pdf/1707.00788) is a further precedent for discounting unhealthy observers.

### 3.9 deTector (Peng et al., [ATC 2017](https://www.usenix.org/system/files/conference/atc17/atc17-peng.pdf))
**Does:** builds a probe matrix with coverage and β-identifiability by greedy selection with an approximation guarantee, then localizes losses.
**Overlap:** component 6a.
**Rashomon adds:** a statistical error objective. **deTector does better:** submodular guarantee and symmetry speed-ups. Rashomon's `U` with the `min(1, ·)` union bound has no stated guarantee.

### 3.10 Blame assignment at scale ([BlameIt](https://homes.cs.washington.edu/~arvind/papers/blameit.pdf), [NetPoirot](https://netdb.cis.upenn.edu/papers/netpoirot.pdf), [007](https://usenix.org/system/files/conference/nsdi18/nsdi18-arzani.pdf))
These assign fault to client, network or server from client-side evidence in production. They do not model software loci, but they preclude any claim that observer-side blame is new.

### Areas with less overlap
- **Microservice RCA** (MonitorRank, CloudRanger, MicroCause, MicroRCA, CauseInfer, MicroHECL, Groot, TraceRCA, MicroRank, Sage, CIRCA, TraceAnomaly, Eadro, Nezha, PDiagnose, BARO, RCD): mostly causal graphs, random walks, spectrum scores or learned models on metrics and traces. See the [2024 survey](https://arxiv.org/pdf/2407.01710) and [RCAEval](https://arxiv.org/pdf/2412.17015). A keyword search of the survey's text found no noisy-OR, tomography, gray failure or observer-side modelling. Spectrum methods (MicroRank, as listed in the survey; [Barinel](https://webarchive.di.uminho.pt/haslab.uminho.pt/ruimaranhao/files/ase09-1.pdf)) use coverage-by-pass/fail matrices, the same input shape. I did not check MicroRCA-era papers individually, and did not verify DejaVu or TraceDiag details.
- **Murphy** ([SIGCOMM 2023](https://sachin.cs.illinois.edu/papers/murphy-harsh-sigcomm23.pdf)), **GrayScope** ([FSE 2024](https://nkcs.iops.ai/wp-content/uploads/2024/09/FSE_24_GrayScope.pdf)), **Gandalf** ([NSDI 2020](https://www.usenix.org/system/files/nsdi20spring_li_prepub.pdf)), **OmegaGen** ([NSDI 2020](https://www.usenix.org/system/files/nsdi20-paper-lou.pdf)), **IASO** ([ATC 2019](https://www.usenix.org/system/files/atc19-panda_0.pdf)): different methods (learned graph, metric causality, rollout correlation, in-process watchdogs, per-peer timeout scores).
- **NetScope / loss tomography** ([Nguyen & Thiran](https://infoscience.epfl.ch/record/110271), [NetScope](https://infoscience.epfl.ch/record/148534)): use variance of loss across snapshots to make link rates identifiable. That is a different use of temporal variance from component 4, but cite it.
- **Group testing COMP/DD** ([monograph](https://arxiv.org/pdf/1902.06002)): Boolean outcomes; Rashomon's count-based model is closer to GLM decoding.
- **Production and open source:** [Envoy outlier detection](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier) separates local-origin from upstream errors; [AWS multi-AZ guidance](https://docs.aws.amazon.com/whitepapers/latest/advanced-multi-az-resilience-patterns/gray-failures.html) compares zones; [NetNORAD](https://engineering.fb.com/2016/02/18/core-infra/netnorad-troubleshooting-networks-via-end-to-end-probing/) probes and tags. My searches found no open-source tool doing Rashomon's inference on service-mesh telemetry.
- **Patents:** nothing found that matches "observer-aware likelihood localization of gray failure". Related: [US7389347 active probing](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7389347), [US8443074 inference graph](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/8443074), [US12277049B2 fault localization](https://patents.google.com/patent/US12277049B2/en). This is not a freedom-to-operate search.

## 4. Claims that are pre-empted, overstated or need repair

**(a) Joint inference as the step beyond Panorama.** SOLUTION.md §8 says Rashomon "replaces per-subject voting with joint inference". HotOS 2017 proposed cross-observer inference, Deepview deployed it, and Sherlock and Flock are instances of it.

**(b) Theorem 3 (locality barrier).**
- It follows from Theorem 1 restricted to per-subject data: identical laws, so no rule can separate them.
- The underlying limit is classical. In the [PMC model](https://www.inf.ufpr.br/roverli/files/2011-acm-csur-duarte_jr-ziwich-albini_.pdf) a faulty tester's result is unreliable, and diagnosability requires enough independent testers. Panorama observed the failure mode empirically.
- **Scope error:** [SOLUTION.md §2](SOLUTION.md) applies it to "peer outlier detection". Peer outlier detection compares the subject with its peers, so it uses observations that are not about the subject. Under H₂ the peers also degrade when the same observers call them, and a relative-outlier rule would not convict. The theorem's premise (observer client sides exercised only by calls to X) does not hold there. Drop that phrase or add the premise.

**(c) Cluster-robust dispersion.** Not found in fault localization or failure detection, so it is the best novelty candidate. Qualifications:
- The tool is standard ([sandwich](https://doi.org/10.1093/biomet/73.1.13), [quasi-likelihood F](https://gksmyth.github.io/pubs/NoCountsNoVarPreprintJuly2017.pdf)).
- "Asymptotically F(1, T′−1) for fixed T′" is an approximation that needs large, comparable bins. Do not present it as a proved property.
- Cluster-robust tests are [known to misbehave with very few informative clusters](https://ageconsearch.umn.edu/record/274713/files/qed_wp_1387.pdf), which is the short-outage case.
- Bursts that straddle 1 s bins (the 400 ms GC example can) break the independent-bins assumption.
- Novelty needs an ablation against simpler alternatives: beta-binomial likelihood, a dispersion learned on healthy history (the code already has this in `calibrate_dispersion` and `history_dispersion`), and persistence filters.

**(d) Bhattacharyya probe planning.** Minimizing a Bhattacharyya bound on the error of choosing among fault models is published for [control input design](https://skoge.folk.ntnu.no/prost/proceedings/cdc-ecc05/pdffiles/papers/2941.pdf). Claim the application to probe catalogs, not the criterion. A [later review](https://arxiv.org/html/2401.05782v1) notes the summed bound can degrade badly when there are clusters of near-identical models, which applies to structural classes.

**(e) Theorem 4 and "order-optimal sample complexity".**
- The ML-upper plus Fano-lower pattern is [published for noisy group testing](https://arxiv.org/pdf/0907.1061).
- The pairwise lower bound for one closest pair is about BC²/(2C). It says nothing when ε ≥ 1/(2C); for C = 277 and ε = 0.01 it is vacuous. A matching with many close pairs is needed for it to bite.
- The bounds assume independent trials, while SOLUTION.md §2 (Proposition 5) argues outcomes are bursty.
- The upper bound is for the ML rule, not for Rashomon's thresholded greedy. Empirical tracking is not a proof that Rashomon attains it.

**(f) Theorems 1–2.** Fully pre-empted by tomography and group-testing identifiability. Present them as background with citations.

**(g) Internal inconsistency.** The summary in SOLUTION.md says Rashomon computes the sparsest calibrated explanation "exactly". §7 item 5 says greedy search is not guaranteed to find the optimum. Only the fit for a fixed support is exact.

**(h) Comparison with NetBouncer and Deepview.** §1 says both lack "either property" (defined at k = 0 and k = n; weighted by sample size). NetBouncer's squared error on success probabilities is defined at both extremes. Deepview's log ratio is defined at k = 0 and fails at k = n. Reword.

**(i) Citations to add:** Sherlock's client modelling, Kaleidoscope, Instana RCI, Steinder & Sethi, Shrink, Gestalt, deTector, Ma et al., BlameIt, NetPoirot, Blackmore & Williams, Atia & Saligrama.

**What would make the contribution stand out:** evaluate on real incidents or a public benchmark against Flock, a Sherlock-style and a Kaleidoscope-style model; show the calibration gain from component 4 in isolation; and state the contribution as calibration plus integration.

## 5. Sources consulted

PDFs were converted to text and read in the sections relevant to each question, not cover to cover.

### A. Read (substantial relevant sections)
- [Flock](https://arxiv.org/pdf/2305.03348)
- [Sherlock](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/sherlock_sigcomm_07.pdf)
- [Deepview](https://homes.cs.washington.edu/~arvind/papers/deepview.pdf)
- [Panorama](https://www.usenix.org/system/files/osdi18-huang.pdf)
- [Gray failure, HotOS 2017](https://www.microsoft.com/en-us/research/wp-content/uploads/2017/06/paper-1.pdf)
- [Steinder & Sethi 2004](https://www.eecis.udel.edu/~sethi/papers/04/comnet04.pdf)
- [NetBouncer](https://usenix.org/system/files/nsdi19-tan.pdf)
- [deTector](https://www.usenix.org/system/files/conference/atc17/atc17-peng.pdf)
- [Kaleidoscope arXiv](https://arxiv.org/pdf/1907.10203)
- [Instana RCI](https://arxiv.org/pdf/2502.18240)

### B. Keyword-searched or short passages only
- [Gestalt](https://files.usenix.org/s3fs-public/cdn/atc14-paper-mysore.pdf)
- [Kaleidoscope SC20](https://par.nsf.gov/servlets/purl/10293041)
- [007](https://usenix.org/system/files/conference/nsdi18/nsdi18-arzani.pdf)
- [SREcon24 slides](https://www.usenix.org/system/files/srecon24americas_slides-li.pdf)
- [Steinder & Sethi 2002](https://www.eecis.udel.edu/~sethi/papers/02/noms02.pdf)
- [IASO](https://www.usenix.org/system/files/atc19-panda_0.pdf)
- [BlameIt](https://homes.cs.washington.edu/~arvind/papers/blameit.pdf)
- [Blackmore & Williams](https://skoge.folk.ntnu.no/prost/proceedings/cdc-ecc05/pdffiles/papers/2941.pdf)
- [Natu et al.](https://www.eecis.udel.edu/~elloyd/papers.d/telcom08.pdf)
- [Zheng et al.](https://arxiv.org/pdf/1207.1418)
- [Ma et al.](https://arxiv.org/pdf/1509.06333)
- [Atia & Saligrama](https://arxiv.org/pdf/0907.1061)
- [Unique non-negative solutions (Tang et al.)](https://people.ece.cornell.edu/atang/pub/11/ToSP11.pdf)
- [Group testing monograph](https://arxiv.org/pdf/1902.06002)
- [Lifeguard](https://arxiv.org/pdf/1707.00788)
- [OmegaGen](https://www.usenix.org/system/files/nsdi20-paper-lou.pdf)
- [Gandalf](https://www.usenix.org/system/files/nsdi20spring_li_prepub.pdf)
- [CIRCA](https://arxiv.org/pdf/2206.05871)
- [GrayScope](https://nkcs.iops.ai/wp-content/uploads/2024/09/FSE_24_GrayScope.pdf)
- [Microservice diagnosis survey](https://arxiv.org/pdf/2407.01710)
- [RCAEval](https://arxiv.org/pdf/2412.17015)
- Abstracts or openings: [D-Pingmesh](https://arxiv.org/pdf/2610.29787), [TA-RCD](https://arxiv.org/pdf/2509.05511), [end-to-end anomaly localization](https://arxiv.org/pdf/2612.15079), [abstention protocol](https://arxiv.org/pdf/2608.21412)

### C. Abstract, landing page or search summary only
[NetPoirot](https://netdb.cis.upenn.edu/papers/netpoirot.pdf), [Shrink](https://www.microsoft.com/en-us/research/?p=153806), SCORE (only as described by Sherlock), [NetScope](https://infoscience.epfl.ch/record/148534), [Nguyen & Thiran](https://infoscience.epfl.ch/record/110271), [Murphy](https://sachin.cs.illinois.edu/papers/murphy-harsh-sigcomm23.pdf), [Pinpoint](https://radlab.cs.berkeley.edu/people/fox/static/pubs/pdf/c21.pdf), [Rish et al.](https://research.ibm.com/publications/adaptive-diagnosis-in-distributed-systems), [PMC survey](https://www.inf.ufpr.br/roverli/files/2011-acm-csur-duarte_jr-ziwich-albini_.pdf), [BNT bounds](https://arxiv.org/pdf/1903.10636), [Scarlett & Cevher](https://arxiv.org/pdf/1602.00875), [Bajović et al.](https://arxiv.org/abs/1011.4910), [active diagnosis review](https://arxiv.org/html/2401.05782v1), [MacKinnon & Webb](https://ageconsearch.umn.edu/record/274713/files/qed_wp_1387.pdf), [Lun & Smyth](https://gksmyth.github.io/pubs/NoCountsNoVarPreprintJuly2017.pdf), [Rao-Scott](http://www.asasrms.org/Proceedings/y2007/Files/JSM2007-000874.pdf), [Marschner & Gillett](https://researchers.mq.edu.au/en/publications/relative-risk-regression-reliable-and-flexible-methods-for-log-bi/), [CLOUD22 tracing RCA](https://saurabhjha.one/pubs/CLOUD22/CLOUD22.pdf), [Perseus](https://www.usenix.org/conference/fast23/presentation/lu), [Envoy docs](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier), [AWS whitepaper](https://docs.aws.amazon.com/whitepapers/latest/advanced-multi-az-resilience-patterns/gray-failures.html), [NetNORAD](https://engineering.fb.com/2016/02/18/core-infra/netnorad-troubleshooting-networks-via-end-to-end-probing/), [US7389347](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7389347), [US8443074](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/8443074), [US12277049B2](https://patents.google.com/patent/US12277049B2/en)

### D. Not accessed
- [Barinel](https://webarchive.di.uminho.pt/haslab.uminho.pt/ruimaranhao/files/ase09-1.pdf): download refused; search summary only.
- [Self & Liang 1987](https://pages.stat.wisc.edu/~larget/Stat998/Fall2015/Self-Liang-1987.pdf) and [Liang & Zeger 1986](https://doi.org/10.1093/biomet/73.1.13): cited as standard references, not opened.
- RCD (NeurIPS 2022): download failed; known only through RCAEval.
- [US11563628](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/11563628): image-only PDF, unreadable.
- SCORE paper and IBM RC23698: links failed.
