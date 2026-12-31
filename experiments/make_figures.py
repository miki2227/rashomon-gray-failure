"""Figures for docs/SOLUTION.md from the result JSONs (static PNGs, light surface).

    python experiments/make_figures.py --out docs/figures
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT  # noqa: E402

# reference palette (validated categorical order), text inks, recessive structure
S1, S2, S3, S4 = "#257de0", "#f47230", "#00b894", "#f2a600"
INK, INK2, GRID, REF = "#191919", "#666666", "#e6e6e6", "#8c8c8c"
NAMES = {
    "rashomon": "Rashomon (this work)", "rashomon_window_only": "Rashomon, window tier only",
    "flock": "Flock (same evidence graph)", "deepview": "Deepview", "vote007": "007 voting",
    "panorama": "Panorama-style voting", "peer_outlier": "Peer outlier", "envoy_outlier": "Envoy outlier detection",
    "server_metrics": "Server-side metrics", "lb_health": "LB health checks", "k8s_probe": "Kubernetes probes",
    "rashomon_binomial": "Binomial (independence)", "rashomon_family_phi": "Fixed per-family dispersion",
    "rashomon_global_dispersion": "Fixed global dispersion",
}


def style(ax, xgrid=False):
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#bdbdbd")
    ax.tick_params(colors=INK2, labelsize=9)
    ax.grid(axis="x" if xgrid else "y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def load(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as fh:
        return json.load(fh)


def fig_main(out):
    s = load("results/confirm_v4/summary.json")["overall"]
    order = ["rashomon", "flock", "deepview", "peer_outlier", "server_metrics", "panorama", "envoy_outlier",
             "k8s_probe", "vote007", "lb_health"]
    order = [n for n in order if n in s]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.6), sharey=True, gridspec_kw=dict(width_ratios=[2.2, 1]))
    y = list(range(len(order)))[::-1]
    for ax, key, title in ((axes[0], "inst_exact", "Fault windows localized exactly (instances to act on)"),
                           (axes[1], "fpr", "Healthy windows with a false alarm")):
        vals = [100 * (s[n][key] or 0) for n in order]
        ax.barh(y, vals, height=0.62, color=S1, edgecolor="white", linewidth=2)
        for yy, v in zip(y, vals):
            ax.text(v + 1, yy, f"{v:.1f}%", va="center", fontsize=8.5, color=INK)
        ax.set_title(title, fontsize=10, color=INK, loc="left")
        ax.set_xlim(0, 112 if key == "inst_exact" else max(vals) * 1.35 + 1)
        style(ax, xgrid=True)
    axes[0].set_yticks(y)
    axes[0].set_yticklabels([NAMES.get(n, n) for n in order], fontsize=9, color=INK)
    for lab in axes[0].get_yticklabels():
        if lab.get_text().startswith("Rashomon"):
            lab.set_fontweight("bold")
    fig.suptitle("Gray-failure benchmark, confirmation seeds: 1,700 fault windows, 300 healthy windows",
                 fontsize=11, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "main_benchmark.png"), dpi=160)
    plt.close(fig)


def fig_limits(out):
    rows = load("results/limits/limits.json")["rows"]
    qs = [0.03, 0.1]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for ax, q in zip(axes, qs):
        r = sorted([x for x in rows if abs(x["q"] - q) < 1e-9], key=lambda x: x["lam"])
        lam = [x["lam"] for x in r]
        ax.fill_between(lam, [100 * x["lower"] for x in r], [100 * x["union_upper"] for x in r], color="#f2f2f2")
        ax.plot(lam, [100 * x["lower"] for x in r], color=REF, linestyle="--", linewidth=1.5)
        ax.plot(lam, [100 * x["union_upper"] for x in r], color=REF, linestyle="--", linewidth=1.5)
        ax.plot(lam, [100 * x["oracle"] for x in r], color=S1, linewidth=2, marker="o", markersize=5)
        ax.plot(lam, [100 * x["rashomon"] for x in r], color=S2, linewidth=2, marker="o", markersize=5)
        ax.set_xscale("log")
        ax.set_title(f"Fault intensity q = {q:g}", fontsize=10, color=INK, loc="left")
        ax.set_xlabel("traffic multiplier (1 = 200 req/s for 30 s)", fontsize=9, color=INK2)
        style(ax)
        x = lam[-1]
        ax.annotate("any method: lower bound", (lam[1], 100 * r[1]["lower"]), xytext=(0, -12),
                    textcoords="offset points", fontsize=8, color=INK2)
        ax.annotate("ML: upper bound", (lam[-3], 100 * r[-3]["union_upper"]), xytext=(0, 6),
                    textcoords="offset points", fontsize=8, color=INK2)
        ax.text(x * 1.08, 100 * r[-1]["oracle"], "oracle MLE\n(knows q)", fontsize=8, color=INK, va="center")
        ax.text(x * 1.08, 100 * r[-1]["rashomon"] + 3, "Rashomon", fontsize=8, color=INK, va="center")
        ax.set_xlim(lam[0] * 0.8, x * 3.5)
    axes[0].set_ylabel("single-fault localization error (%)", fontsize=9, color=INK2)
    axes[0].set_ylim(0, 102)
    fig.suptitle("Fundamental limits on the benchmark's evidence graph (249 classes): bounds vs. achieved error",
                 fontsize=11, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "limits.png"), dpi=160)
    plt.close(fig)


def fig_planning(out):
    pts = {"stat": [], "structural": [], "random": []}
    base = None
    for b, p in ((12, "results/planning/planning.json"), (30, "results/planning_b30/planning.json"),
                 (60, "results/planning_b60/planning.json")):
        if not os.path.exists(os.path.join(ROOT, p)):
            continue
        for r in load(p)["rows"]:
            if abs(r["q"] - 0.1) > 1e-9:
                continue
            if r["plan"] == "none":
                base = r["rashomon"]
            elif r["plan"] in pts:
                n = b if r["plan"] != "structural" else len(load(p)["plans"]["structural"])
                pts[r["plan"]].append((n, r["rashomon"]))
    fig, ax = plt.subplots(figsize=(7, 4))
    labels = {"stat": "statistical planner (error bound)", "structural": "structural planner (separating system)",
              "random": "random probes"}
    for (k, c) in (("stat", S1), ("structural", S2), ("random", S3)):
        xs = [0] + [x for x, _ in sorted(set(pts[k]))]
        ys = [100 * base] + [100 * y for _, y in sorted(set(pts[k]))]
        ax.plot(xs, ys, color=c, linewidth=2, marker="o", markersize=5, label=labels[k])
        ax.text(xs[-1] + 1.5, ys[-1], labels[k].split(" (")[0], fontsize=8, color=INK, va="center")
    ax.set_xlabel("synthetic probes added (each 1/s)", fontsize=9, color=INK2)
    ax.set_ylabel("Rashomon localization error (%)", fontsize=9, color=INK2)
    ax.set_xlim(-2, 85)
    ax.set_ylim(0, None)
    ax.legend(frameon=False, fontsize=8, loc="lower left")
    ax.set_title("Probe planning (single faults, q = 0.1, uniform over loci)", fontsize=10, color=INK, loc="left")
    style(ax)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "planning.png"), dpi=160)
    plt.close(fig)


def fig_noise(out):
    a = load("results/confirm_v4/summary.json")["overall"]
    b = load("results/stress_v4/summary.json")["overall"]
    names = ["rashomon_binomial", "binomial_persist", "rashomon_global_dispersion", "rashomon_family_phi",
             "rashomon_two_tier", "rashomon_hac", "rashomon"]
    names = [n for n in names if n in a and n in b]
    fig, axes = plt.subplots(1, 2, figsize=(10, 5.6), sharey=True)
    import numpy as np
    y = np.arange(len(names))[::-1]
    for ax, key, title in ((axes[0], "fpr", "False-alarm rate (healthy windows)"),
                           (axes[1], "inst_exact", "Exact localization (fault windows)")):
        ax.barh(y + 0.19, [100 * a[n][key] for n in names], height=0.36, color=S1, edgecolor="white", linewidth=2,
                label="normal noise")
        ax.barh(y - 0.19, [100 * b[n][key] for n in names], height=0.36, color=S2, edgecolor="white", linewidth=2,
                label="heavy GC noise (stress)")
        for yy, n in zip(y, names):
            ax.text(100 * a[n][key] + 1, yy + 0.19, f"{100 * a[n][key]:.1f}%", va="center", fontsize=8, color=INK)
            ax.text(100 * b[n][key] + 1, yy - 0.19, f"{100 * b[n][key]:.1f}%", va="center", fontsize=8, color=INK)
        ax.set_title(title, fontsize=10, color=INK, loc="left")
        ax.set_xlim(0, 118)
        style(ax, xgrid=True)
    axes[0].set_yticks(y)
    labels = {"rashomon": "In-window sandwich (Rashomon)",
              "rashomon_hac": "In-window sandwich, lag 1",
              "binomial_persist": "Binomial + persistence (2 of 3)",
              "rashomon_two_tier": "+ per-locus history tier (failed)"}
    axes[0].set_yticklabels([labels.get(n, NAMES.get(n, n)) for n in names], fontsize=9, color=INK)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, frameon=False, fontsize=8, loc="lower center", ncol=2, bbox_to_anchor=(0.5, 0.0))
    fig.suptitle("Noise model ablation: same engine, different treatment of dependent (bursty) outcomes",
                 fontsize=11, color=INK, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(os.path.join(out, "noise_ablation.png"), dpi=160)
    plt.close(fig)


FAMILY = {"host_het": "Host fault, uneven impact", "host_contention": "Host fault, even impact",
          "nic_loss": "NIC loss", "multi_2": "Two random faults", "same_host_2": "Two faults on one host (control)"}


def fig_shared(out):
    d = load("results/shared_dense/shared.json")["families"]
    fam = [f for f in FAMILY if f in d]
    y = list(range(len(fam)))[::-1]
    fig, ax = plt.subplots(figsize=(8.2, 4))
    for off, key, c, lab in ((0.19, "rashomon_locus", S2, "before"), (-0.19, "rashomon_shared_locus", S1,
                                                                    "with shared-resource consolidation")):
        v = [100 * d[f][key] / d[f]["n"] for f in fam]
        ax.barh([i + off for i in y], v, height=0.36, color=c, edgecolor="white", linewidth=2, label=lab)
        for i, x in zip(y, v):
            ax.text(x + 1, i + off, f"{x:.1f}%", va="center", fontsize=8.5, color=INK)
    ax.set_yticks(y)
    ax.set_yticklabels([FAMILY[f] for f in fam], fontsize=9, color=INK)
    ax.set_xlim(0, 112)
    style(ax, xgrid=True)
    ax.set_title("Exact fault named (4-5 pods per host, 150 windows per row)", fontsize=10, color=INK, loc="left")
    fig.legend(*ax.get_legend_handles_labels(), frameon=False, fontsize=8.5, loc="lower center", ncol=2)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(os.path.join(out, "shared.png"), dpi=160)
    plt.close(fig)


def fig_real(out):
    _fig_real(out, "real_run2", "real_run2.png", "second run, 195 faults")
    _fig_real(out, "real_run3", "real.png", "third run, 234 faults")


def _fig_real(out, run, name, which):
    s = load(f"results/{run}/summary.json")["overall"]
    order = [n for n in ("rashomon_shared", "flock", "deepview", "peer_outlier", "server_metrics", "panorama",
                         "envoy_outlier", "k8s_probe", "vote007") if n in s]
    y = list(range(len(order)))[::-1]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.4), sharey=True, gridspec_kw=dict(width_ratios=[2.2, 1]))
    for ax, key, title in ((axes[0], "inst_exact", "Fault windows localized exactly (pods to act on)"),
                           (axes[1], "fpr", "Healthy windows with a false alarm")):
        v = [100 * (s[n][key] or 0) for n in order]
        ax.barh(y, v, height=0.62, color=S1, edgecolor="white", linewidth=2)
        for i, x in zip(y, v):
            ax.text(x + 1, i, f"{x:.1f}%", va="center", fontsize=8.5, color=INK)
        ax.set_xlim(0, 112 if key == "inst_exact" else max(max(v) * 1.35 + 1, 12))
        ax.set_title(title, fontsize=10, color=INK, loc="left")
        style(ax, xgrid=True)
    axes[0].set_yticks(y)
    axes[0].set_yticklabels([{"rashomon_shared": "Rashomon (this work)"}.get(n, NAMES.get(n, n)) for n in order],
                            fontsize=9, color=INK)
    fig.suptitle(f"Real cluster ({which}): Kubernetes, Istio and Online Boutique with injected faults", fontsize=11, color=INK,
                 x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(os.path.join(out, name), dpi=160)
    plt.close(fig)


def fig_scale(out):
    p = "results/scale/scale.json"
    if not os.path.exists(os.path.join(ROOT, p)):
        return
    rows = load(p)
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    for kf, c in ((1, S1), (2, S2), (3, S3)):
        r = sorted([x for x in rows if x["faults"] == kf], key=lambda x: x["m"])
        ax.plot([x["m"] for x in r], [x["seconds_median"] for x in r], color=c, linewidth=2, marker="o",
                markersize=5, label=f"{kf} simultaneous fault{'s' if kf > 1 else ''}")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("fault loci in the vocabulary (groups = 5x)", fontsize=9, color=INK2)
    ax.set_ylabel("diagnosis time per window (s)", fontsize=9, color=INK2)
    ax.legend(frameon=False, fontsize=8)
    ax.set_title("Scalability (one core, 30 time bins)", fontsize=10, color=INK, loc="left")
    style(ax)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "scale.png"), dpi=160)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "figures"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for f in (fig_main, fig_limits, fig_planning, fig_noise, fig_shared, fig_real, fig_scale):
        try:
            f(a.out)
            print("ok", f.__name__)
        except FileNotFoundError as e:
            print("skip", f.__name__, e)


if __name__ == "__main__":
    main()
