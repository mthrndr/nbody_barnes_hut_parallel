# AI-generated (Claude): draws docs/figures/scaling_cores.png from outputs/bench/final/B1_cores_tuned
# Run from the repository root:  uv run python docs/figures/make_scaling_cores.py
import csv, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from nbody_tools.plot import style, SERIES, TEXT, TEXT_SECONDARY, AXIS

root = str(ROOT) + "/"
rows = list(csv.DictReader(open(root + "outputs/bench/final/B1_cores_tuned/summary.csv")))
cores = [int(r["cores"]) for r in rows]
med = [float(r["wall_median_s"]) for r in rows]
lo = [float(r["wall_min_s"]) for r in rows]
hi = [float(r["wall_max_s"]) for r in rows]
speed = [float(r["speedup_vs_1_core"]) for r in rows]

xs = list(range(1, 25))

fig, (a1, a2) = plt.subplots(1, 2, figsize=(11.5, 4.4))
for ax in (a1, a2):
    style(ax)
    ax.axvspan(12, 24.8, color="#f3f3f3", zorder=0, linewidth=0)
    ax.set_xlim(0.3, 24.8)
    ax.set_xticks([1, 2, 4, 6, 8, 10, 12, 16, 20, 24])
    ax.set_xlabel("cores (+RTS -N)")

a1.fill_between(cores, lo, hi, color=SERIES[0], alpha=0.15, linewidth=0)
a1.plot(cores, med, color=SERIES[0], linewidth=2, marker="o", markersize=6,
        markeredgecolor="white", markeredgewidth=1.5)
a1.set_ylim(0, 14)
a1.set_ylabel("wall time (s), 500 steps")
a1.set_title("Runtime", color=TEXT, fontsize=10, loc="left")
for c, m in zip(cores, med):
    if c in (1, 12):
        a1.annotate(f"{m:.2f} s", (c, m), xytext=(8, 6), textcoords="offset points",
                    fontsize=8, color=TEXT)
a1.text(18.4, 13.2, "hyperthreads\n(2 per core)", ha="center", va="top", fontsize=8,
        color=TEXT_SECONDARY)

a2.plot(xs, [min(x, 24) for x in xs], color=AXIS, linewidth=1.5, linestyle="--")
a2.plot(cores, speed, color=SERIES[0], linewidth=2, marker="o", markersize=6,
        markeredgecolor="white", markeredgewidth=1.5)
a2.annotate("linear speedup", (11, 11), xytext=(-6, 4), textcoords="offset points",
            ha="right", fontsize=8, color=TEXT_SECONDARY)
a2.annotate(f"measured: {speed[cores.index(12)]:.2f}x at 12", (12, speed[cores.index(12)]),
            xytext=(0, -16), textcoords="offset points", ha="center", fontsize=8, color=TEXT)
a2.set_ylim(0, 13)
a2.set_ylabel("speedup vs 1 core")
a2.set_title("Speedup", color=TEXT, fontsize=10, loc="left")

fig.suptitle("Barnes-Hut scaling: 5000-body cloud, tuned (-A32m, chunk 64, depth 3)",
             color=TEXT, fontsize=11)
fig.text(0.5, 0.005, "Ryzen AI 9 HX 370: 12 cores / 24 threads; theta 0.5; median of 3 runs, "
         "band = min-max; commit 2616fad", ha="center", fontsize=7, color=TEXT_SECONDARY)
fig.tight_layout(rect=(0, 0.03, 1, 1))
fig.savefig(root + "docs/figures/scaling_cores.png", dpi=200, bbox_inches="tight",
            facecolor="white")
print("ok")
