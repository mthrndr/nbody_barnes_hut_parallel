"""`accuracy`: how wrong the Barnes-Hut accelerations are for each theta,
compared with exact summation.

For every theta the simulation runs exactly one step. The output only holds
positions, but one leapfrog step gives
    x1 = x0 + v0*dt + a0*dt^2/2
so the initial accelerations follow exactly from the input (x0, v0) and the
positions after the step:
    a0 = 2 * (x1 - x0 - v0*dt) / dt^2
No change to the Haskell program is needed. dt only scales the step, not a0;
the default dt = 1 makes the a0*dt^2/2 term large compared with rounding
error in the positions, so the recovered a0 is accurate to about 1e-12.

The reference is the direct O(n^2) code (`simple`), or Barnes-Hut at theta = 0.

Per body, the relative error is |a_theta - a_ref| / |a_ref|. For each theta it
reports the median, 90th and 99th percentile and maximum over all bodies.
Include theta = 0 as a check: its error should be ~1e-15 (it is left out of
the chart, which would otherwise span 14 decades).

Results go to outputs/bench/<name>/ (default theta-accuracy_<time>):
    accuracy.csv       one row per theta
    settings.json      settings, git commit
    plot_accuracy.png  error against theta; with --bench FOLDER (a bench sweep
                       over theta with the same input), also error against
                       median runtime
"""

import csv
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np

from . import plot as plot_module
from . import run as run_module
from .bench import parse_values, physical_cores
from .common import (OUTPUTS, check_results_name, existing_file, git_info, non_negative,
                     positive, read_sidecar, rel)

PERCENTILES = {"median": 50, "p90": 90, "p99": 99, "max": 100}


def recovered_accelerations(path, x0, v0, dt):
    data = np.loadtxt(path)
    x1 = data[data[:, 0] == 1][:, 1:4]
    if len(x1) != len(x0):
        sys.exit(f"error: {path}: expected {len(x0)} bodies in frame 1, found {len(x1)}")
    return 2 * (x1 - x0 - v0 * dt) / dt**2


def run_one(binary, implementation, theta, config, input_path, out_path):
    import subprocess
    command = [binary, "--implementation", implementation, "--input", input_path,
               "--output", str(out_path), "--eps", str(config["eps"]),
               "--dt", str(config["dt"]), "--steps", "1", "--snapshots", "2"]
    rts = ["-N1"]
    if implementation == "barnes-hut":
        command += ["--theta", str(theta), "--depth", str(config["depth"]),
                    "--chunk", str(config["chunk"])]
        rts = [f"-N{config['cores']}"]
    result = subprocess.run([*command, "+RTS", *rts, "-RTS"], stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True)
    if result.returncode != 0:
        sys.exit(f"error: run failed:\n  {' '.join(command)}\n{result.stderr}")


def check_theta_values(text):
    try:
        values = parse_values("theta", text)
    except ValueError as e:
        return str(e)
    return None if all(v >= 0 for v in values) else "theta values must be >= 0"


def check_bench(value):
    if value and not (Path(value) / "summary.csv").is_file():
        return "not a bench results folder (needs summary.csv)"
    return None


def accuracy(p, args):
    input_path = p.ask(args.input, "input file", run_module.default_input(), str,
                       existing_file)
    suggested = (read_sidecar(input_path) or {}).get("suggested", {})
    defaults = {**run_module.DEFAULTS, **suggested}
    theta_text = p.ask(args.theta, "theta values", "0.1..1.0+0.1", str, check_theta_values)
    thetas = parse_values("theta", theta_text)
    reference = p.ask_choice(args.reference, "reference", ["simple", "theta0"], "simple")
    config = {
        "eps": p.ask(args.eps, "softening eps", defaults["eps"], float, non_negative),
        "dt": p.ask(args.dt, "time step dt (only scales the step; 1 is most precise)",
                    1.0, float, positive),
        "depth": p.ask(args.depth, "parallel tree build depth", defaults["depth"], int,
                       non_negative),
        "chunk": p.ask(args.chunk, "bodies per traversal spark", defaults["chunk"], int,
                       positive),
        "cores": p.ask(args.cores, "cores (+RTS -N)", physical_cores(), int, positive),
    }
    bench_folder = p.ask(args.bench, "bench sweep over theta for error vs runtime "
                         "(blank = none)", "", str, check_bench)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = p.ask(args.name, "results folder name (may contain /, e.g. final/C2)",
                 f"theta-accuracy_{stamp}", str, check_results_name)

    out_dir = OUTPUTS / "bench" / name
    out_dir.mkdir(parents=True, exist_ok=True)
    initial = np.loadtxt(input_path)
    x0, v0 = initial[:, 0:3], initial[:, 3:6]
    binary = run_module.build()

    with tempfile.TemporaryDirectory() as tmp:
        frames = Path(tmp) / "frames.txt"
        print(f"reference ({reference})...", flush=True)
        if reference == "simple":
            run_one(binary, "simple", 0, config, input_path, frames)
        else:
            run_one(binary, "barnes-hut", 0.0, config, input_path, frames)
        a_ref = recovered_accelerations(frames, x0, v0, config["dt"])
        ref_norm = np.linalg.norm(a_ref, axis=1)
        if np.any(ref_norm == 0):
            sys.exit("error: a body has zero reference acceleration; relative error undefined")

        rows = []
        for theta in thetas:
            run_one(binary, "barnes-hut", theta, config, input_path, frames)
            a = recovered_accelerations(frames, x0, v0, config["dt"])
            rel_err = np.linalg.norm(a - a_ref, axis=1) / ref_norm
            row = {"theta": theta,
                   **{k: float(np.percentile(rel_err, q)) for k, q in PERCENTILES.items()}}
            rows.append(row)
            print(f"  theta={theta:<5} median {row['median']:.2e}  p99 {row['p99']:.2e}  "
                  f"max {row['max']:.2e}", flush=True)

    with open(out_dir / "accuracy.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with open(out_dir / "settings.json", "w") as f:
        json.dump({"input": input_path, "theta": thetas, "reference": reference, **config,
                   "bench": bench_folder or None,
                   "command": "uv run nbody.py " + " ".join(sys.argv[1:]), **git_info()},
                  f, indent=2)
        f.write("\n")

    image = draw(rows, input_path, reference, config, bench_folder, out_dir)
    print(f"\nSaved accuracy.csv, settings.json, {image.name} in {rel(out_dir)}/")


def draw(rows, input_path, reference, config, bench_folder, out_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    timings = {}
    if bench_folder:
        _, summary = plot_module.load(bench_folder)
        if "theta" not in summary[0]:
            print("warning: the bench sweep did not vary theta; skipping error vs runtime",
                  file=sys.stderr)
        else:
            timings = {float(r["theta"]): r["wall_median_s"] for r in summary}

    panels = 2 if timings else 1
    fig, axes = plt.subplots(1, panels, figsize=(5.6 * panels, 4.2), squeeze=False)
    ax = axes[0][0]
    plot_module.style(ax)
    # theta = 0 is only a check that the recovery is exact (error ~1e-15); it
    # stays in accuracy.csv but would stretch the axis over 14 decades
    rows = [r for r in rows if r["theta"] > 0] or rows
    thetas = [r["theta"] for r in rows]
    shown = ["median", "p99", "max"]
    names = {"median": "median", "p99": "99th percentile", "max": "maximum"}
    for i, key in enumerate(shown):
        ys = [r[key] for r in rows]
        ax.plot(thetas, ys, color=plot_module.SERIES[i], linewidth=2, marker="o",
                markersize=6, markeredgecolor="white", markeredgewidth=1.5, label=names[key])
        ax.annotate(names[key], (thetas[-1], ys[-1]), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=8,
                    color=plot_module.TEXT_SECONDARY)
    ax.set_yscale("log")
    ax.set_xlabel("theta")
    ax.set_ylabel("relative acceleration error per body")
    ax.legend(frameon=False, fontsize=8, labelcolor=plot_module.TEXT_SECONDARY)
    ax.set_xlim(right=thetas[-1] + (thetas[-1] - thetas[0]) * 0.18 if len(thetas) > 1
                else None)

    if timings:
        ax = axes[0][1]
        plot_module.style(ax)
        both = [r for r in rows if r["theta"] in timings]
        xs = [timings[r["theta"]] for r in both]
        ys = [r["p99"] for r in both]
        ax.plot(xs, ys, color=plot_module.SERIES[1], linewidth=2, marker="o", markersize=6,
                markeredgecolor="white", markeredgewidth=1.5)
        for r, x, y in zip(both, xs, ys):
            ax.annotate(f"θ={r['theta']:g}", (x, y), xytext=(5, 4), textcoords="offset points",
                        fontsize=7, color=plot_module.TEXT_SECONDARY)
        ax.set_yscale("log")
        ax.set_xlabel(f"median wall time (s), from {Path(bench_folder).name}")
        ax.set_ylabel("99th percentile relative error")
        ax.set_xlim(left=0)

    fig.suptitle(f"{Path(input_path).stem}: Barnes-Hut acceleration error vs {reference}",
                 color=plot_module.TEXT, fontsize=11)
    fig.text(0.5, 0.005, f"one step from the initial state; eps={config['eps']}, "
             f"{len(np.loadtxt(input_path))} bodies", ha="center", fontsize=7,
             color=plot_module.TEXT_SECONDARY)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    image = out_dir / "plot_accuracy.png"
    fig.savefig(image, dpi=150, bbox_inches="tight", facecolor="white")
    return image


def add_arguments(subparsers, common):
    import argparse
    a = subparsers.add_parser("accuracy", parents=[common],
                              help="Barnes-Hut acceleration error for each theta",
                              description=__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("-i", "--input")
    a.add_argument("--theta", help="values, e.g. 0.1..1.0+0.1 or 0.2,0.5,0.8")
    a.add_argument("--reference", choices=["simple", "theta0"])
    a.add_argument("--eps", type=float)
    a.add_argument("--dt", type=float, help="step used to recover accelerations (default 1)")
    a.add_argument("--depth", type=int)
    a.add_argument("--chunk", type=int)
    a.add_argument("--cores", type=int)
    a.add_argument("--bench", help="bench folder that varied theta, for error vs runtime")
    a.add_argument("--name", help="results folder under outputs/bench/")
    return a
