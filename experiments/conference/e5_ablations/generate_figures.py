#!/usr/bin/env python3
"""Generate publication-ready E5 figures from existing output files.

Reads only:
  - ablation_results.csv
  - per_repo_metrics.csv
  - robustness_analysis.json

Outputs to: experiments/conference/e5_ablations/figures/
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

# ── Paths ────────────────────────────────────────────────────────────────────
E5 = Path(__file__).resolve().parent
FIGURES = E5 / "figures"
FIGURES.mkdir(exist_ok=True)

# ── Shared style ─────────────────────────────────────────────────────────────
plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
    "font.size": 10,
    "axes.titlesize": 12,
    "axes.labelsize": 11,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "figure.dpi": 300,
    "savefig.dpi": 300,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.15,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "grid.linewidth": 0.5,
})

PALETTE = {
    "direct": "#94a3b8",      # slate-400
    "full": "#2563eb",        # blue-600
    "ablated": "#7c3aed",     # violet-600
    "move_only": "#0891b2",   # cyan-600
    "accent": "#dc2626",      # red-600
    "ci_fill": "#bfdbfe",     # blue-200
    "bar_edge": "#1e293b",    # slate-800
}


# ══════════════════════════════════════════════════════════════════════════════
# Figure 1: Coverage by Ablation Configuration
# ══════════════════════════════════════════════════════════════════════════════
def fig1_ablation_coverage():
    with open(E5 / "ablation_results.csv", "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    names = [r["configuration"] for r in rows]
    display_names = [
        "Direct\nSTATIC",
        "Full\nLINEAGE→STATIC",
        "MOVE\nonly",
        "Disable\nALIAS",
        "Disable\nRE_EXPORT",
        "Disable\nWRAPPER",
    ]
    coverages = [float(r["lineage_static_resolution_coverage"]) * 100 for r in rows]
    resolved = [int(r["lineage_static_compatible"]) + int(r["lineage_static_incompatible"]) for r in rows]

    colours = [PALETTE["direct"], PALETTE["full"], PALETTE["move_only"],
               PALETTE["ablated"], PALETTE["ablated"], PALETTE["ablated"]]

    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    bars = ax.bar(range(len(names)), coverages, color=colours,
                  edgecolor=PALETTE["bar_edge"], linewidth=0.6, width=0.65, zorder=3)

    for bar, cov, res in zip(bars, coverages, resolved):
        y = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2, y + 0.8,
                f"{cov:.1f}%\n({res})", ha="center", va="bottom",
                fontsize=8, fontweight="bold", color="#1e293b")

    ax.set_xticks(range(len(names)))
    ax.set_xticklabels(display_names, fontsize=8.5)
    ax.set_ylabel("Resolution Coverage (%)")
    ax.set_title("E5: Component Ablation Coverage (N = 1,325)", fontweight="bold")
    ax.set_ylim(0, 105)
    ax.yaxis.set_major_locator(mticker.MultipleLocator(10))
    ax.axhline(y=coverages[1], color=PALETTE["full"], linestyle="--",
               linewidth=0.8, alpha=0.5, zorder=2)

    out = FIGURES / "fig1_ablation_coverage.png"
    fig.savefig(out)
    plt.close(fig)
    print(f"  Saved: {out}")
    return names, coverages


# ══════════════════════════════════════════════════════════════════════════════
# Figure 2: Per-Repository Coverage
# ══════════════════════════════════════════════════════════════════════════════
def fig2_repo_coverage():
    with open(E5 / "per_repo_metrics.csv", "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    repos = [r["repository"] for r in rows]
    cases = [int(r["baseline_case_count"]) for r in rows]
    # Full LINEAGE -> STATIC columns
    full_resolved = [int(r["Full_LINEAGE_to_STATIC_lineage_resolved"]) for r in rows]
    direct_resolved = [int(r["Full_LINEAGE_to_STATIC_direct_resolved"]) for r in rows]
    coverages = [res / tot * 100 if tot > 0 else 0 for res, tot in zip(full_resolved, cases)]

    # Sort by coverage descending
    order = sorted(range(len(repos)), key=lambda i: coverages[i], reverse=True)
    repos = [repos[i] for i in order]
    cases = [cases[i] for i in order]
    full_resolved = [full_resolved[i] for i in order]
    direct_resolved = [direct_resolved[i] for i in order]
    coverages = [coverages[i] for i in order]

    fig, ax = plt.subplots(figsize=(7.5, 4.5))

    # Horizontal bars
    y_pos = range(len(repos))
    bars = ax.barh(y_pos, coverages, color=PALETTE["full"],
                   edgecolor=PALETTE["bar_edge"], linewidth=0.5, height=0.6, zorder=3)

    for i, (bar, cov, n, res) in enumerate(zip(bars, coverages, cases, full_resolved)):
        ax.text(bar.get_width() + 0.5, bar.get_y() + bar.get_height() / 2,
                f"{cov:.1f}%  ({res}/{n})", ha="left", va="center",
                fontsize=8, color="#1e293b")

    ax.set_yticks(y_pos)
    ax.set_yticklabels(repos, fontsize=9)
    ax.set_xlabel("Resolution Coverage (%)")
    ax.set_title("E5: Per-Repository Lineage→Static Coverage", fontweight="bold")
    ax.set_xlim(0, 108)
    ax.invert_yaxis()
    ax.axvline(x=95.09, color=PALETTE["accent"], linestyle="--",
               linewidth=0.8, alpha=0.6, zorder=2, label="Overall (95.1%)")
    ax.legend(loc="lower right", fontsize=8, framealpha=0.8)

    out = FIGURES / "fig2_repo_coverage.png"
    fig.savefig(out)
    plt.close(fig)
    print(f"  Saved: {out}")
    return repos, coverages


# ══════════════════════════════════════════════════════════════════════════════
# Figure 3: LORO Sensitivity with Wilson CIs
# ══════════════════════════════════════════════════════════════════════════════
def fig3_loro_sensitivity():
    with open(E5 / "robustness_analysis.json", "r", encoding="utf-8") as f:
        rob = json.load(f)

    loo = rob["leave_one_out_results"]
    overall_cov = loo["overall_lineage_coverage"] * 100
    folds = loo["folds"]

    repos = sorted(folds.keys())
    covs = [folds[r]["resolution_coverage"] * 100 for r in repos]
    ci_lo = [folds[r]["wilson_95_ci"][0] * 100 for r in repos]
    ci_hi = [folds[r]["wilson_95_ci"][1] * 100 for r in repos]
    held_out = [folds[r]["held_out_cases"] for r in repos]

    # Sort by coverage
    order = sorted(range(len(repos)), key=lambda i: covs[i])
    repos = [repos[i] for i in order]
    covs = [covs[i] for i in order]
    ci_lo = [ci_lo[i] for i in order]
    ci_hi = [ci_hi[i] for i in order]
    held_out = [held_out[i] for i in order]

    err_lo = [c - lo for c, lo in zip(covs, ci_lo)]
    err_hi = [hi - c for c, hi in zip(covs, ci_hi)]

    fig, ax = plt.subplots(figsize=(7.5, 4.5))

    ax.errorbar(range(len(repos)), covs, yerr=[err_lo, err_hi],
                fmt="o", markersize=7, color=PALETTE["full"],
                ecolor=PALETTE["ablated"], elinewidth=1.5, capsize=4,
                capthick=1.2, zorder=4, label="Fold coverage ± Wilson 95% CI")

    # Overall reference line
    ax.axhline(y=overall_cov, color=PALETTE["accent"], linestyle="--",
               linewidth=1.0, alpha=0.7, zorder=2, label=f"Overall ({overall_cov:.1f}%)")

    # Shade the overall CI band
    full_ci = rob["confidence_intervals"]["Full LINEAGE -> STATIC"]["wilson_95_ci"]
    ax.axhspan(full_ci[0] * 100, full_ci[1] * 100, color=PALETTE["ci_fill"],
               alpha=0.35, zorder=1, label=f"Overall Wilson 95% CI [{full_ci[0]*100:.1f}%, {full_ci[1]*100:.1f}%]")

    # Annotations with held-out count
    for i, (r, c, n) in enumerate(zip(repos, covs, held_out)):
        ax.annotate(f"n={n}", (i, c), textcoords="offset points",
                    xytext=(0, 12), ha="center", fontsize=7, color="#475569")

    ax.set_xticks(range(len(repos)))
    ax.set_xticklabels(repos, fontsize=8.5, rotation=30, ha="right")
    ax.set_ylabel("Resolution Coverage (%)")
    ax.set_title("E5: Leave-One-Repository-Out Sensitivity", fontweight="bold")
    ax.set_ylim(92, 98)
    ax.yaxis.set_major_locator(mticker.MultipleLocator(1))
    ax.legend(loc="lower right", fontsize=7.5, framealpha=0.9)

    out = FIGURES / "fig3_loro_sensitivity.png"
    fig.savefig(out)
    plt.close(fig)
    print(f"  Saved: {out}")
    return repos, covs, ci_lo, ci_hi


# ══════════════════════════════════════════════════════════════════════════════
# Main
# ══════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    print("Generating E5 publication figures...")
    fig1_ablation_coverage()
    fig2_repo_coverage()
    fig3_loro_sensitivity()
    print(f"\nAll figures saved to: {FIGURES}")
