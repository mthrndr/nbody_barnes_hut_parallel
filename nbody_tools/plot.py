"""`plot`: charts from a `bench` results folder (its summary.csv).

What gets drawn depends on how many settings the sweep varied:
  1 setting     the metric against that setting, with a min-max band for wall
                time; if the setting is `cores`, also speedup with the ideal
                line and the physical core count marked
  2 settings    a heatmap of the grid, plus lines of the metric against one
                setting (cores if varied), one line per value of the other
  3+ settings   lines against one setting, one line per combination of the rest

The x axis is logarithmic (base 2) when the values grow by multiplying, e.g.
chunk=2..256*2. Charts are saved as PNG in the results folder.
"""

import csv
import json
import math
import re
from pathlib import Path

from .common import OUTPUTS, rel

# Metric name -> (summary.csv column, axis label)
METRICS = {
    "wall": ("wall_median_s", "median wall time (s)"),
    "mut": ("mut_s_median", "median mutator time (s)"),
    "gc": ("gc_s_median", "median GC time (s)"),
    "productivity": ("productivity_pct_median", "median productivity (% of elapsed)"),
    "sparks": ("sparks_median", "median sparks created"),
    "converted": ("sparks_converted_median", "median sparks converted"),
    "fizzled": ("sparks_fizzled_median", "median sparks fizzled"),
}

# Reference palette (dataviz skill): categorical slots in fixed order, the
# blue sequential ramp, and recessive chrome
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600",
          "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SEQUENTIAL = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
TEXT, TEXT_SECONDARY = "#191919", "#666666"
GRID, AXIS = "#e7e7e7", "#c2c2c2"
MAX_SERIES = len(SERIES)
DIRECT_LABEL_LIMIT = 4


def size_value(text):
    """'64m' -> bytes, so allocation-area values sort numerically."""
    match = re.fullmatch(r"([\d.]+)\s*([kmg]?)", str(text).lower())
    if not match:
        return math.inf
    return float(match[1]) * {"": 1, "k": 2**10, "m": 2**20, "g": 2**30}[match[2]]


def to_number(text):
    try:
        number = float(text)
    except (TypeError, ValueError):
        return text
    return int(number) if number.is_integer() else number


def sort_key(name):
    return size_value if name == "A" else (lambda v: (isinstance(v, str), v))


def load(folder):
    folder = Path(folder)
    with open(folder / "settings.json") as f:
        settings = json.load(f)
    with open(folder / "summary.csv", newline="") as f:
        rows = [{k: to_number(v) for k, v in row.items()} for row in csv.DictReader(f)]
    return settings, rows


def is_geometric(values):
    numbers = [v for v in values if isinstance(v, (int, float))]
    if len(numbers) < 3 or len(numbers) != len(values) or min(numbers) <= 0:
        return False
    ratios = [b / a for a, b in zip(numbers, numbers[1:])]
    return min(ratios) > 1.5 and max(ratios) / min(ratios) < 1.01


def style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=TEXT_SECONDARY, labelcolor=TEXT_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.xaxis.label.set_color(TEXT)
    ax.yaxis.label.set_color(TEXT)
    ax.title.set_color(TEXT)


def set_x(ax, name, values):
    """Ticks at the actual values; log2 scale for multiplied ranges."""
    numeric = all(isinstance(v, (int, float)) for v in values)
    if numeric and is_geometric(values):
        ax.set_xscale("log", base=2)
    if numeric:
        # At most about 12 labels, so long sweeps (e.g. cores=1..24) stay readable
        every = math.ceil(len(values) / 12)
        shown = list(values[::every])
        if shown[-1] != values[-1]:
            # Always label the last value; drop the previous label if it would
            # sit too close to it
            if len(values) - 1 - values.index(shown[-1]) < every:
                shown.pop()
            shown.append(values[-1])
        ax.set_xticks(shown)
        ax.set_xticklabels([str(v) for v in shown])
        ax.minorticks_off()
    ax.set_xlabel(name)


def x_positions(name, values):
    """Strings (A sizes, implementation names) are drawn at 0, 1, 2, ..."""
    if all(isinstance(v, (int, float)) for v in values):
        return list(values)
    return list(range(len(values)))


def series_lines(ax, rows, x_name, group_names, column, label, show_band):
    """One line per combination of group_names; returns number of series."""
    groups = {}
    for row in rows:
        groups.setdefault(tuple(row[g] for g in group_names), []).append(row)
    keys = sorted(groups, key=lambda k: tuple(sort_key(g)(v) for g, v in zip(group_names, k)))
    if len(keys) > MAX_SERIES:
        raise SystemExit(f"error: {len(keys)} lines would be drawn (limit {MAX_SERIES}); "
                         f"vary fewer values, or plot the heatmap of a 2-setting sweep")
    all_x = sorted({r[x_name] for r in rows}, key=sort_key(x_name))
    positions = dict(zip(all_x, x_positions(x_name, all_x)))
    ends = []
    for i, key in enumerate(keys):
        group = sorted(groups[key], key=lambda r: sort_key(x_name)(r[x_name]))
        xs = [positions[r[x_name]] for r in group]
        ys = [r[column] for r in group]
        color = SERIES[i]
        name = ", ".join(f"{g}={v}" for g, v in zip(group_names, key)) or None
        if show_band:
            ax.fill_between(xs, [r["wall_min_s"] for r in group],
                            [r["wall_max_s"] for r in group], color=color, alpha=0.15,
                            linewidth=0)
        ax.plot(xs, ys, color=color, linewidth=2, marker="o", markersize=6,
                markeredgecolor="white", markeredgewidth=1.5, label=name)
        if name:
            ends.append((name, xs[-1], ys[-1]))
    # Direct labels at line ends only when the ends sit well apart; the legend
    # names the lines either way
    if 1 < len(ends) <= DIRECT_LABEL_LIMIT:
        low, high = ax.get_ylim()
        gaps = sorted(y for _, _, y in ends)
        if min(b - a for a, b in zip(gaps, gaps[1:])) > 0.06 * (high - low):
            for name, x, y in ends:
                ax.annotate(name, (x, y), xytext=(6, 0), textcoords="offset points",
                            va="center", fontsize=8, color=TEXT_SECONDARY)
    set_x(ax, x_name, all_x)
    if not all(isinstance(v, (int, float)) for v in all_x):
        ax.set_xticks(range(len(all_x)))
        ax.set_xticklabels([str(v) for v in all_x])
    ax.set_ylabel(label)
    if len(keys) > 1:
        ax.legend(frameon=False, fontsize=8, labelcolor=TEXT_SECONDARY)
    return len(keys)


def speedup_panel(ax, rows, group_names, physical):
    if not any(r.get("speedup_vs_1_core") not in ("", None) for r in rows):
        ax.text(0.5, 0.5, "no 1-core runs: speedup needs cores=1 in the sweep",
                ha="center", va="center", transform=ax.transAxes, color=TEXT_SECONDARY)
        ax.set_axis_off()
        return
    rows = [r for r in rows if r.get("speedup_vs_1_core") not in ("", None)]
    cores = sorted({r["cores"] for r in rows})
    ax.plot(cores, cores, color=AXIS, linewidth=1.5, linestyle="--", label="ideal")
    lines = series_lines(ax, rows, "cores", group_names, "speedup_vs_1_core",
                         "speedup vs 1 core", show_band=False)
    if lines == 1:
        # No legend with a single series, so name the ideal line directly
        ax.annotate("ideal", (cores[-1], cores[-1]), xytext=(-4, 6),
                    textcoords="offset points", ha="right", fontsize=8,
                    color=TEXT_SECONDARY)
    ax.set_ylim(bottom=0)
    if physical and cores[-1] > physical:
        ax.axvline(physical, color=AXIS, linewidth=1)
        ax.annotate(f"{physical} physical cores", (physical, 0), xytext=(-4, 6),
                    textcoords="offset points", ha="right", fontsize=8,
                    color=TEXT_SECONDARY)


def heatmap(ax, fig, rows, row_name, col_name, column, label):
    from matplotlib.colors import LinearSegmentedColormap
    row_values = sorted({r[row_name] for r in rows}, key=sort_key(row_name))
    col_values = sorted({r[col_name] for r in rows}, key=sort_key(col_name))
    cell = {(r[row_name], r[col_name]): r[column] for r in rows}
    grid = [[cell.get((rv, cv), math.nan) for cv in col_values] for rv in row_values]
    cmap = LinearSegmentedColormap.from_list("blue", SEQUENTIAL)
    image = ax.imshow(grid, cmap=cmap, aspect="auto", origin="lower")
    finite = [v for line in grid for v in line if not math.isnan(v)]
    lo, hi = min(finite), max(finite)
    for i, line in enumerate(grid):
        for j, value in enumerate(line):
            if math.isnan(value):
                continue
            dark = hi > lo and (value - lo) / (hi - lo) > 0.55
            ax.text(j, i, f"{value:.3g}", ha="center", va="center", fontsize=7,
                    color="white" if dark else TEXT)
    ax.set_xticks(range(len(col_values)))
    ax.set_xticklabels([str(v) for v in col_values])
    ax.set_yticks(range(len(row_values)))
    ax.set_yticklabels([str(v) for v in row_values])
    ax.set_xlabel(col_name)
    ax.set_ylabel(row_name)
    ax.tick_params(colors=TEXT_SECONDARY, labelcolor=TEXT_SECONDARY, length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    bar = fig.colorbar(image, ax=ax, fraction=0.046, pad=0.04)
    bar.set_label(label, color=TEXT)
    bar.outline.set_visible(False)
    bar.ax.tick_params(colors=TEXT_SECONDARY)


def plot(p, args):
    from .bench import physical_cores
    bench_root = OUTPUTS / "bench"
    # Any depth, so grouped sweeps (outputs/bench/final/B1_cores) are found too
    candidates = sorted((f.parent for f in bench_root.rglob("summary.csv")),
                        key=lambda d: (d / "summary.csv").stat().st_mtime) \
        if bench_root.is_dir() else []

    def check_folder(value):
        folder = Path(value)
        if not (folder / "summary.csv").is_file() or not (folder / "settings.json").is_file():
            return "not a bench results folder (needs summary.csv and settings.json)"
        return None

    folder = p.ask(args.folder, "bench results folder",
                   rel(candidates[-1]) if candidates else "", str, check_folder)
    metric = p.ask_choice(args.metric, "metric", list(METRICS), "wall")
    show = p.ask_bool(args.show, "also open a window", False)

    import matplotlib
    if not show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    settings, rows = load(folder)
    varied = list(settings["varied"])
    column, label = METRICS[metric]
    band = metric == "wall"
    fixed = ", ".join(f"{k}={v}" for k, v in settings["fixed"].items() if v != "")
    title = f"{Path(settings['input']).stem}: {' x '.join(varied)}"

    # The setting on the x axis of line charts: cores if it was varied
    x_name = "cores" if "cores" in varied else varied[0]
    groups = [n for n in varied if n != x_name]
    with_speedup = x_name == "cores" and metric == "wall"

    panels = (1 if len(varied) == 2 else 0) + 1 + (1 if with_speedup else 0)
    fig, axes = plt.subplots(1, panels, figsize=(5.2 * panels, 4.2), squeeze=False)
    axes = list(axes[0])
    if len(varied) == 2:
        other = groups[0]
        heatmap(axes.pop(0), fig, rows, x_name, other, column, label)
    ax = axes.pop(0)
    style(ax)
    series_lines(ax, rows, x_name, groups, column, label, band)
    if metric in ("wall", "mut", "gc"):
        ax.set_ylim(bottom=0)
    if with_speedup:
        ax = axes.pop(0)
        style(ax)
        speedup_panel(ax, rows, groups, physical_cores())
    fig.suptitle(title, color=TEXT, fontsize=11)
    fig.text(0.5, 0.005, f"fixed: {fixed}; {settings['repeats']} repeats per point"
             + ("; band = min-max" if band else ""),
             ha="center", fontsize=7, color=TEXT_SECONDARY)
    fig.tight_layout(rect=(0, 0.03, 1, 1))

    save = args.save or str(Path(folder) / f"plot_{metric}.png")
    fig.savefig(save, dpi=150, bbox_inches="tight", facecolor="white")
    print(f"Saved {save}")
    if show:
        plt.show()


def add_arguments(subparsers, common):
    import argparse
    pl = subparsers.add_parser("plot", parents=[common], help="chart a bench results folder",
                               description=__doc__,
                               formatter_class=argparse.RawDescriptionHelpFormatter)
    pl.add_argument("folder", nargs="?",
                    help="outputs/bench/<name> (default: the newest, in any subfolder)")
    pl.add_argument("--metric", choices=list(METRICS), help="what to plot (default: wall)")
    pl.add_argument("--save", help="image path (default: <folder>/plot_<metric>.png)")
    pl.add_argument("--show", action="store_true", default=None, help="also open a window")
    return pl
