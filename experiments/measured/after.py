"""Questions asked after the planned tests, from their stored answers.  Nothing here was in PLAN.md.

    python experiments/measured/after.py --folder data/revision --out results/measured
"""

import argparse
import csv
import pickle
from collections import Counter
from pathlib import Path

from flock_hw import score
from scipy import stats
from study import SETS, mcnemar, tally, wilson

CURVES = ("outages", "applications", "cluster")
ALONE = {"outages": ("Flock", (0.03, 1e-12), "alone"), "applications": ("Flock", (0.3, 1e-12), "alone"), "hardware": ("authors' code", "tuned", "alone"), "cluster": ("Flock", (0.03, 1e-4), "alone", "later steps")}
WITH = {"outages": ("Flock", (0.3, 1e-12), "corrected"), "applications": ("Flock", (0.1, 1e-4), "corrected"), "hardware": ("authors' code", "tuned", "corrected"), "cluster": ("Flock", (0.03, 1e-9), "corrected", "later steps")}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", type=Path, required=True), ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    test = pickle.load(open(a.folder / "test.pkl", "rb"))
    L = ["# After the plan", "", "These questions came up after the planned tests. The code of the correction did not change.", ""]

    L += ["## What happens to the exact answers that the correction loses (Flock, tuned on the same source)?", "",
          "| data | lost | of these, no name at all | gained | answers with a name: exact, without | exact, with |", "|---|---|---|---|---|---|"]
    get = lambda r, m: r["res"].get(m, (0, 0, 0))
    for s in SETS:
        F, x, y = [r for r in test[s] if r["fault"]], ALONE[s], WITH[s]
        lost = [r for r in F if get(r, x)[0] and not get(r, y)[0]]
        share = lambda m: "{}/{}".format(sum(bool(get(r, m)[0]) for r in F if get(r, m)[2]), sum(get(r, m)[2] > 0 for r in F))
        L.append(f"| {s} | {len(lost)} | {sum(get(r, y)[2] == 0 for r in lost)} | {sum(get(r, y)[0] and not get(r, x)[0] for r in F)} | {share(x)} | {share(y)} |")

    L += ["", "## Flock and Rashomon with the same later steps (cluster, exact pods)", ""]
    rash = ("Rashomon", (), "corrected", "later steps")
    for tag, m in (("Flock alone, its tuned parameters", ALONE["cluster"]), ("Flock with the correction", WITH["cluster"])):
        n1, n2, p = mcnemar(test["cluster"], rash, m, False)
        L.append(f"- Rashomon {tally(test['cluster'], rash)[0]}, {tag} {tally(test['cluster'], m)[0]} of 234; only Rashomon {n1}, only Flock {n2}, p = {p:.2g}")

    L += ["", "## Is a stricter prior enough?", "",
          "Flock (our version) alone with priors down to 1e-300, and with the correction (prior 1e-4) at several levels: exact answers / healthy windows with a name.",
          "The planned grid ended at 1e-12.", ""]
    C = {s: pickle.load(open(a.folder / f"curve_test_{s}.pkl", "rb"))[s] for s in CURVES}

    def t(s, m):
        F, H = [r for q, r in C[s] if q], [r for q, r in C[s] if not q]
        return sum(bool(r.get(m, (0, 0))[0]) for r in F), len(F), sum(r.get(m, (0, 0))[1] > 0 for r in H), len(H)

    ms, rows = list(next(r for _, r in C["cluster"])), []
    head = " | ".join(f"{s} ({t(s, ms[0])[1]} / {t(s, ms[0])[3]})" for s in CURVES)
    L += [f"| variant | bad probability | prior or level | {head} | all |", "|---|---|---|" + "---|" * (len(CURVES) + 1)]
    for m in sorted(ms, key=lambda m: (m[1], m[0] == "corrected", -m[2])):
        T = [t(s, m) for s in CURVES]
        L.append(f"| {m[0]} | {m[1]} | {m[2]:.0e} | " + " | ".join(f"{x[0]} / {x[2]}" for x in T) + f" | {sum(x[0] for x in T)} / {sum(x[2] for x in T)} |")
        rows += [dict(data=s, variant=m[0], p_bad=m[1], setting=m[2], exact=x[0], faults=x[1], named=x[2], healthy=x[3]) for s, x in zip(CURVES, T)]

    L += ["", "## The authors' code over their whole parameter grid (hardware testbed, test half)", "",
          "| fault | correction | settings | exact, smallest to largest | healthy windows with a name | F-score |", "|---|---|---|---|---|---|"]
    grid = []
    for kind, R in pickle.load(open(a.folder / "hw_test.pkl", "rb")).items():
        S = {m: score([(tr, n.get(m, set())) for _, tr, n in R]) for m in R[0][2]}
        f1 = {m: 2 * x[4] * x[5] / max(x[4] + x[5], 1e-9) for m, x in S.items()}
        for v in ("alone", "flow", "corrected"):
            M = [m for m in S if m[2] == v]
            span = lambda f, d="": f"{min(map(f, M)):{d}}-{max(map(f, M)):{d}}"
            L.append(f"| {kind} | {v} | {len(M)} | {span(lambda m: S[m][0])} of {S[M[0]][1]} | {span(lambda m: S[m][2])} of {S[M[0]][3]} | {span(f1.get, '.3f')} |")
            grid += [dict(fault=kind, variant=v, p_bad=m[1][0], p_good=m[1][1], prior=m[1][2], exact=S[m][0], faults=S[m][1], named=S[m][2], healthy=S[m][3], precision=S[m][4], recall=S[m][5]) for m in M]
    with open(a.out / "hardware_grid.csv", "w", newline="") as f:
        w = csv.DictWriter(f, grid[0].keys())
        w.writeheader(), w.writerows(grid)

    L += ["", "## The true service named first, and among the first three (applications; measure 5 of the plan)", "",
          "| system | " + " | ".join(p for p in ("re2ob", "re2tt", "re3ob", "re3tt")) + " | all: first | all: first three |", "|---|" + "---|" * 6]
    F = [r for r in test["applications"] if r["fault"]]
    part = lambda f: " | ".join("{}/{}".format(sum(f(r) == 1 for r in F if r["part"] == p), sum(r["part"] == p for r in F)) for p in ("re2ob", "re2tt", "re3ob", "re3tt"))
    rank = {t: (lambda r, m=m: r["res"].get(m, (0, 0, 0, 0))[3]) for t, m in {"Flock alone": ALONE["applications"], "Flock with the correction": WITH["applications"],
            "Rashomon's search with the correction": ("Rashomon", (), "corrected")}.items()}
    peers = {(r["method"], r["case"]): int(r["rank"]) for r in csv.DictReader(open(a.folder / "peers_test.csv"))}
    rank |= {t: (lambda r, k=k: peers[k, r["id"].split("/")[0]]) for t, k in {"TraceRCA": "tracerca", "MicroRank": "microrank"}.items()}
    for t, f in rank.items():
        L.append(f"| {t} | {part(f)} | {sum(f(r) == 1 for r in F)}/{len(F)} | {sum(1 <= f(r) <= 3 for r in F)}/{len(F)} |")
    for t in ("Flock with the correction", "Rashomon's search with the correction"):
        x, y = sum(rank[t](r) == 1 != rank["TraceRCA"](r) for r in F), sum(rank["TraceRCA"](r) == 1 != rank[t](r) for r in F)
        L.append(f"\n{t} against TraceRCA, first: only the former {x}, only TraceRCA {y}, p = {stats.binomtest(x, x + y).pvalue:.2g}")

    L += ["", "## Quiet outage hours that still get a name (Flock with the correction)", ""]
    H = [r for r in test["outages"] if not r["fault"]]
    per = Counter(r["id"].split("/")[0] for r in H if get(r, WITH["outages"])[2])
    lo, hi = wilson(sum(per.values()), len(H))
    L.append(f"{sum(per.values())} of {len(H)} ({100 * lo:.1f}-{100 * hi:.1f}%): " + ", ".join(f"{k} {v}" for k, v in per.most_common()) + ". Quiet means that no outage was reported, not that nothing happened.")
    (a.out / "after_plan.md").write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    with open(a.out / "curves.csv", "w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader(), w.writerows(rows)
    print("\n".join(L))


if __name__ == "__main__":
    main()
