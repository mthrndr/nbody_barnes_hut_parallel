# AI-generated (Claude): draws docs/figures/scaling_default_vs_tuned.png from
# outputs/bench/final/B1_cores_tuned and outputs/bench/final/B2_cores_default
# Run from the repository root:  uv run python docs/figures/make_default_vs_tuned.py
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from nbody_tools.plot import style, SERIES, TEXT, TEXT_SECONDARY, AXIS


def load(name):
    rows = list(csv.DictReader(open(ROOT / "outputs/bench/final" / name / "summary.csv")))
    return ([int(r["cores"]) for r in rows], [float(r["wall_median_s"]) for r in rows],
            [float(r["wall_min_s"]) for r in rows], [float(r["wall_max_s"]) for r in rows])


runs = {"default (GHC -A, chunk 256, depth 2)": load("B2_cores_default"),
        "tuned (-A32m, chunk 64, depth 3)": load("B1_cores_tuned")}
colors = [SERIES[1], SERIES[0]]
# One common baseline: the fastest 1-core run of the two
baseline = min(m[0] for _, m, _, _ in runs.values())

fig, (a1, a2) = plt.subplots(1, 2, figsize=(11.5, 4.4))
for ax in (a1, a2):
    style(ax)
    ax.axvspan(12, 24.8, color="#f3f3f3", zorder=0, linewidth=0)
    ax.set_xlim(0.3, 24.8)
    ax.set_xticks([1, 2, 4, 6, 8, 10, 12, 16, 20, 24])
    ax.set_xlabel("cores (+RTS -N)")

for (label, (cores, med, lo, hi)), color in zip(runs.items(), colors):
    a1.fill_between(cores, lo, hi, color=color, alpha=0.15, linewidth=0)
    a1.plot(cores, med, color=color, linewidth=2, marker="o", markersize=6,
            markeredgecolor="white", markeredgewidth=1.5, label=label)
    i12 = cores.index(12)
    a1.annotate(f"{med[i12]:.2f} s", (12, med[i12]), xytext=(6, 6),
                textcoords="offset points", fontsize=8, color=TEXT)
    speed = [baseline / m for m in med]
    a2.plot(cores, speed, color=color, linewidth=2, marker="o", markersize=6,
            markeredgecolor="white", markeredgewidth=1.5, label=label)
    a2.annotate(f"{speed[i12]:.2f}x", (12, speed[i12]), xytext=(0, 8),
                textcoords="offset points", ha="center", fontsize=8, color=TEXT)

a2.plot(range(1, 25), range(1, 25), color=AXIS, linewidth=1.5, linestyle="--")
a2.annotate("linear speedup", (11, 11), xytext=(-6, 4), textcoords="offset points",
            ha="right", fontsize=8, color=TEXT_SECONDARY)

# Amdahl's law with the parallel fraction from the profile
# (docs/profiling/profile_N1_500steps.prof: traverseOctree 91% of the time).
# Hyperthreads are not extra cores, so the curve stays flat beyond 12.
PARALLEL = 0.91
PHYSICAL = 12
amdahl_x = list(range(1, 25))
amdahl_y = [1 / ((1 - PARALLEL) + PARALLEL / min(n, PHYSICAL)) for n in amdahl_x]
a2.plot(amdahl_x, amdahl_y, color=TEXT_SECONDARY, linewidth=1.5, linestyle=":")
a2.annotate(f"Amdahl's law, {PARALLEL:.0%} parallel: {amdahl_y[PHYSICAL - 1]:.2f}x at 12",
            (24, amdahl_y[-1]), xytext=(0, 6), textcoords="offset points", ha="right",
            fontsize=8, color=TEXT_SECONDARY)
a1.text(18.4, 13.2, "hyperthreads\n(2 per core)", ha="center", va="top", fontsize=8,
        color=TEXT_SECONDARY)
a1.set_ylim(0, 14)
a1.set_ylabel("wall time (s), 500 steps")
a1.set_title("Runtime", color=TEXT, fontsize=10, loc="left")
a1.legend(frameon=False, fontsize=8, labelcolor=TEXT_SECONDARY, loc="upper right",
          bbox_to_anchor=(1, 0.82))
a2.set_ylim(0, 13)
a2.set_ylabel(f"speedup vs fastest 1-core run ({baseline:.2f} s)")
a2.set_title("Speedup (common baseline)", color=TEXT, fontsize=10, loc="left")
a2.legend(frameon=False, fontsize=8, labelcolor=TEXT_SECONDARY, loc="lower right")

fig.suptitle("Effect of tuning: 5000-body cloud, theta 0.5", color=TEXT, fontsize=11)
fig.text(0.5, 0.005, "Ryzen AI 9 HX 370: 12 cores / 24 threads; median of 3 runs, "
         "band = min-max; commit 2616fad", ha="center", fontsize=7, color=TEXT_SECONDARY)
fig.tight_layout(rect=(0, 0.03, 1, 1))
fig.savefig(ROOT / "docs/figures/scaling_default_vs_tuned.png", dpi=200,
            bbox_inches="tight", facecolor="white")
print("ok")
