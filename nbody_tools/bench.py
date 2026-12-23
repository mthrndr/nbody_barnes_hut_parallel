"""`bench`: timing sweeps over one or more settings.

Each `--vary NAME=VALUES` gives a setting and the values to try; with several,
every combination is run (a grid). Every combination is repeated, the runs are
shuffled (so heat and background noise do not always hit the same
configuration), a warm-up run comes first, and there is a pause between runs.

Value syntax:
    1..12           1, 2, ..., 12
    1..12+3         1, 4, 7, 10           (step 3)
    2..256*2        2, 4, 8, ..., 256     (multiply by 2)
    0.2..1.0+0.2    0.2, 0.4, ..., 1.0
    1,2,4,8         an explicit list
    1m,4m,64m       explicit list (used for A, the -A allocation area)

Output is not written during benchmark runs (frames go to /dev/null, and only
2 snapshots are made), so the timings measure the simulation itself. With 2
snapshots the program runs exactly `steps` steps.

Results go to outputs/bench/<name>/. The name may contain / to group sweeps,
e.g. --name final/B1_cores puts it in outputs/bench/final/B1_cores/:
    runs.csv      one row per run (written as it goes, so Ctrl-C keeps data)
    summary.csv   one row per combination: medians, min/max, speedup
    table.csv     with exactly two varied settings: median wall time grid
    settings.json everything needed to repeat the sweep, plus the git commit
                  (and whether src/ had uncommitted changes)
"""

import csv
import itertools
import json
import os
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from . import run as run_module
from .common import (INPUTS, OUTPUTS, check_results_name, existing_file, git_info,
                     non_negative, positive, read_sidecar, rel)

# Settings that can be varied: (type, passed as)
VARIABLES = {
    "cores": (int, "rts"),          # +RTS -N
    "A": (str, "rts"),              # +RTS -A (allocation area), e.g. 64m
    "chunk": (int, "flag"),
    "depth": (int, "flag"),
    "theta": (float, "flag"),
    "eps": (float, "flag"),
    "dt": (float, "flag"),
    "steps": (int, "flag"),
    "implementation": (str, "flag"),
}
BH_ONLY = {"theta", "depth", "chunk", "cores"}


def physical_cores():
    """Logical CPUs divided by hardware threads per core (SMT), if known."""
    logical = os.cpu_count() or 1
    try:
        # e.g. "0,12" or "0-1": the logical CPUs sharing cpu0's physical core
        text = Path("/sys/devices/system/cpu/cpu0/topology/thread_siblings_list").read_text()
        per_core = 0
        for part in text.strip().split(","):
            first, _, last = part.partition("-")
            per_core += int(last) - int(first) + 1 if last else 1
        return max(1, logical // per_core)
    except (OSError, ValueError):
        return logical


def parse_values(name, text):
    """Turns a value spec (see module docstring) into a list of values."""
    kind = VARIABLES[name][0]
    if kind is str and ".." in text:
        raise ValueError(f"{name}: list the values, e.g. {name}=1m,4m,64m")
    if name == "implementation":
        bad = [v for v in text.split(",") if v.strip() not in ("barnes-hut", "simple")]
        if bad:
            raise ValueError(f"implementation: unknown value(s) {', '.join(bad)}")
    if kind is str or ".." not in text:
        try:
            return [kind(v.strip()) for v in text.split(",") if v.strip()]
        except ValueError:
            raise ValueError(f"{name}: cannot read values '{text}'")
    match = re.fullmatch(r"([^.]+(?:\.\d+)?)\.\.([^+*]+)(?:([+*])(.+))?", text)
    if not match:
        raise ValueError(f"{name}: cannot read range '{text}'")
    start, stop = kind(match.group(1)), kind(match.group(2))
    op, amount = match.group(3) or "+", kind(match.group(4) or 1)
    if (op == "+" and amount <= 0) or (op == "*" and amount <= 1) or stop < start:
        raise ValueError(f"{name}: range '{text}' would not finish")
    values, v = [], start
    tolerance = 1e-9 * max(abs(stop), 1)       # float steps like 0.1 drift slightly
    while v <= stop + tolerance:
        values.append(round(v, 12) if kind is float else v)
        v = v + amount if op == "+" else v * amount
    return values


def parse_vary(specs):
    """['chunk=2..256*2', 'cores=1..12'] -> {'chunk': [...], 'cores': [...]}"""
    varied = {}
    for spec in specs:
        name, sep, values = spec.partition("=")
        name = name.strip()
        if not sep or name not in VARIABLES:
            raise ValueError(f"'{spec}': use NAME=VALUES with NAME one of "
                             f"{', '.join(VARIABLES)}")
        if name in varied:
            raise ValueError(f"{name} is varied twice")
        varied[name] = parse_values(name, values.strip())
    return varied


def check_vary(text):
    try:
        parse_vary(text.split())
    except ValueError as e:
        return str(e)
    return None


# Lines of the `+RTS -s` report and what to take from them
STAT_PATTERNS = {
    "alloc_bytes": (r"([\d,]+) bytes allocated in the heap", lambda m: int(m[1].replace(",", ""))),
    "gen0_collections": (r"Gen  0\s+(\d+) colls", lambda m: int(m[1])),
    "gen1_collections": (r"Gen  1\s+(\d+) colls", lambda m: int(m[1])),
    "gc_balance_pct": (r"work balance: ([\d.]+)%", lambda m: float(m[1])),
    "mut_cpu_s": (r"MUT\s+time\s+([\d.]+)s", lambda m: float(m[1])),
    "mut_s": (r"MUT\s+time\s+[\d.]+s\s+\(\s*([\d.]+)s elapsed", lambda m: float(m[1])),
    "gc_s": (r"GC\s+time\s+[\d.]+s\s+\(\s*([\d.]+)s elapsed", lambda m: float(m[1])),
    "total_s": (r"Total\s+time\s+[\d.]+s\s+\(\s*([\d.]+)s elapsed", lambda m: float(m[1])),
    "productivity_pct": (r"([\d.]+)% of total elapsed", lambda m: float(m[1])),
}
SPARK_FIELDS = ["sparks", "sparks_converted", "sparks_overflowed", "sparks_dud",
                "sparks_gcd", "sparks_fizzled"]


def parse_stats(text):
    stats = {}
    for key, (pattern, convert) in STAT_PATTERNS.items():
        match = re.search(pattern, text)
        stats[key] = convert(match) if match else ""
    match = re.search(r"SPARKS: (\d+) \((\d+) converted, (\d+) overflowed, "
                      r"(\d+) dud, (\d+) GC'd, (\d+) fizzled\)", text)
    for i, key in enumerate(SPARK_FIELDS):
        stats[key] = int(match[i + 1]) if match else ""
    return stats


def build_command(binary, config, input_path, stats_file):
    is_bh = config["implementation"] == "barnes-hut"
    command = [binary, "--implementation", config["implementation"],
               "--input", input_path, "--output", os.devnull,
               "--eps", str(config["eps"]), "--dt", str(config["dt"]),
               "--steps", str(config["steps"]), "--snapshots", "2"]
    if is_bh:
        command += ["--theta", str(config["theta"]), "--depth", str(config["depth"]),
                    "--chunk", str(config["chunk"])]
    rts = [f"-N{config['cores'] if is_bh else 1}"]
    if config["A"]:
        rts.append(f"-A{config['A']}")
    rts += config["extra_rts"].split()
    rts.append(f"-s{stats_file}")
    return command + ["+RTS", *rts, "-RTS"]


def order(name):
    """Sort key for a setting's values: sizes such as 64m by size (not as text)."""
    if name != "A":
        return lambda v: v
    from .plot import size_value
    return size_value


def summarize(rows, varied_names):
    """One summary row per combination of the varied settings."""
    groups = {}
    for row in rows:
        groups.setdefault(tuple(row[n] for n in varied_names), []).append(row)

    def median_of(group, key):
        values = [r[key] for r in group if r[key] != ""]
        return round(statistics.median(values), 4) if values else ""

    summary = []
    for key, group in groups.items():
        walls = [r["wall_s"] for r in group]
        entry = dict(zip(varied_names, key))
        entry.update(runs=len(group), wall_median_s=round(statistics.median(walls), 4),
                     wall_min_s=min(walls), wall_max_s=max(walls))
        for stat in ("mut_s", "gc_s", "productivity_pct", "gen0_collections",
                     "sparks", "sparks_converted", "sparks_fizzled"):
            entry[f"{stat}_median"] = median_of(group, stat)
        summary.append(entry)

    # Speedup against the 1-core run with the same other settings
    if "cores" in varied_names:
        others = [n for n in varied_names if n != "cores"]
        base = {tuple(e[n] for n in others): e["wall_median_s"]
                for e in summary if e["cores"] == 1}
        for e in summary:
            reference = base.get(tuple(e[n] for n in others))
            e["speedup_vs_1_core"] = round(reference / e["wall_median_s"], 3) if reference else ""
    summary.sort(key=lambda e: tuple(order(n)(e[n]) for n in varied_names))
    return summary


def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_table(path, summary, row_name, col_name):
    """Grid of median wall times: one row per value of row_name, one column
    per value of col_name."""
    rows = sorted({e[row_name] for e in summary}, key=order(row_name))
    cols = sorted({e[col_name] for e in summary}, key=order(col_name))
    cell = {(e[row_name], e[col_name]): e["wall_median_s"] for e in summary}
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([f"{row_name} \\ {col_name}", *cols])
        for r in rows:
            writer.writerow([r, *(f"{cell[(r, c)]:.3f}" if (r, c) in cell else ""
                                  for c in cols)])
    # Also print it
    width = max(8, *(len(str(c)) + 2 for c in cols))
    print(f"\nmedian wall time (s), rows = {row_name}, columns = {col_name}")
    print(f"{'':>10}" + "".join(f"{str(c):>{width}}" for c in cols))
    for r in rows:
        print(f"{str(r):>10}" + "".join(
            f"{cell[(r, c)]:>{width}.3f}" if (r, c) in cell else " " * width for c in cols))


def bench(p, args):
    default_vary = f"cores=1..{physical_cores()}"
    vary_text = p.ask(" ".join(args.vary) if args.vary else None,
                      "settings to vary (e.g. cores=1..12 chunk=2..256*2)",
                      default_vary, str, check_vary)
    varied = parse_vary(vary_text.split())

    input_path = p.ask(args.input, "input file", run_module.default_input(), str,
                       existing_file)
    suggested = (read_sidecar(input_path) or {}).get("suggested", {})
    defaults = {**run_module.DEFAULTS, **suggested, "steps": 500, "cores": physical_cores(),
                "A": "", "implementation": "barnes-hut"}

    # Every setting that is not varied gets one fixed value
    fixed = {}
    labels = {"implementation": "implementation (barnes-hut/simple)",
              "theta": "theta", "eps": "softening eps", "dt": "time step dt",
              "steps": "steps per run", "depth": "parallel tree build depth",
              "chunk": "bodies per traversal spark", "cores": "cores (+RTS -N)",
              "A": "allocation area +RTS -A (blank = GHC default)"}
    checks = {"theta": non_negative, "eps": non_negative, "dt": positive,
              "steps": positive, "depth": non_negative, "chunk": positive,
              "cores": positive,
              "implementation": lambda v: None if v in ("barnes-hut", "simple")
              else "choose barnes-hut or simple"}
    for name in VARIABLES:
        if name in varied:
            continue
        kind = VARIABLES[name][0]
        fixed[name] = p.ask(getattr(args, name), labels[name], defaults[name], kind,
                            checks.get(name))
    repeats = p.ask(args.repeats, "repeats per combination", 5, int, positive)
    pause = p.ask(args.pause, "pause between runs (seconds)", 2.0, float, non_negative)
    extra_rts = p.ask(args.rts, "extra RTS options (blank = none)", "")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    default_name = "-".join(varied) + "_" + stamp
    name = p.ask(args.name, "results folder name (may contain /, e.g. final/A1)",
                 default_name, str, check_results_name)

    configs = []
    for combo in itertools.product(*varied.values()):
        config = {**fixed, **dict(zip(varied, combo)), "extra_rts": extra_rts}
        configs.append(config)
    total_runs = len(configs) * repeats
    out_dir = OUTPUTS / "bench" / name
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "settings.json", "w") as f:
        json.dump({"input": input_path, "varied": varied, "fixed": fixed,
                   "repeats": repeats, "pause": pause, "extra_rts": extra_rts,
                   "command": "uv run nbody.py " + " ".join(sys.argv[1:]),
                   **git_info()}, f, indent=2)
        f.write("\n")
    print(f"{len(configs)} combinations x {repeats} repeats = {total_runs} runs "
          f"-> {rel(out_dir)}/")
    if any(c["implementation"] == "simple" for c in configs):
        print("  note: simple ignores theta, depth, chunk and cores (runs with -N1)")

    binary = run_module.build()
    stats_file = Path(tempfile.gettempdir()) / f"nbody_bench_{os.getpid()}.txt"

    def run_once(config):
        command = build_command(binary, config, input_path, stats_file)
        start = time.perf_counter()
        result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                text=True)
        wall = time.perf_counter() - start
        if result.returncode != 0:
            sys.exit(f"error: run failed:\n  {' '.join(command)}\n{result.stderr}")
        return wall, parse_stats(stats_file.read_text())

    print("warm-up run...", flush=True)
    run_once(configs[0])

    schedule = [(c, r) for c in configs for r in range(repeats)]
    random.Random(0).shuffle(schedule)
    varied_names = list(varied)
    rows = []
    runs_path = out_dir / "runs.csv"
    started = time.perf_counter()
    try:
        with open(runs_path, "w", newline="") as f:
            writer = None
            for i, (config, repeat) in enumerate(schedule, 1):
                if i > 1 and pause:
                    time.sleep(pause)
                wall, stats = run_once(config)
                row = {**{n: config[n] for n in varied_names}, "repeat": repeat,
                       "wall_s": round(wall, 4), **stats}
                rows.append(row)
                if writer is None:
                    writer = csv.DictWriter(f, fieldnames=list(row))
                    writer.writeheader()
                writer.writerow(row)
                f.flush()
                elapsed = time.perf_counter() - started
                eta = elapsed / i * (total_runs - i)
                shown = " ".join(f"{n}={config[n]}" for n in varied_names)
                print(f"[{i:>{len(str(total_runs))}}/{total_runs}] {shown:<30} "
                      f"{wall:7.3f} s   (about {eta / 60:.1f} min left)", flush=True)
    except KeyboardInterrupt:
        print(f"\nstopped after {len(rows)} runs; summarizing what finished")
    finally:
        stats_file.unlink(missing_ok=True)

    if not rows:
        return
    summary = summarize(rows, varied_names)
    write_csv(out_dir / "summary.csv", summary)
    print(f"\n{'  '.join(f'{n:>8}' for n in varied_names)}  {'median s':>9}  "
          f"{'min':>7}  {'max':>7}  {'GC s':>6}" +
          ("  speedup" if "cores" in varied_names else ""))
    for e in summary:
        line = "  ".join(f"{str(e[n]):>8}" for n in varied_names)
        line += (f"  {e['wall_median_s']:9.3f}  {e['wall_min_s']:7.3f}  "
                 f"{e['wall_max_s']:7.3f}  {e['gc_s_median']:6.3f}")
        if "cores" in varied_names:
            line += f"  {e['speedup_vs_1_core']:>7}"
        print(line)
    if len(varied_names) == 2:
        write_table(out_dir / "table.csv", summary, varied_names[0], varied_names[1])
    print(f"\nSaved runs.csv, summary.csv"
          f"{', table.csv' if len(varied_names) == 2 else ''} in {rel(out_dir)}/")


def add_arguments(subparsers, common):
    b = subparsers.add_parser(
        "bench", parents=[common], help="timing sweeps over settings",
        description=__doc__, formatter_class=__import__("argparse").RawDescriptionHelpFormatter)
    b.add_argument("--vary", action="append", metavar="NAME=VALUES",
                   help=f"setting to sweep; repeat for a grid. NAME: {', '.join(VARIABLES)}")
    b.add_argument("-i", "--input")
    b.add_argument("--implementation", choices=["barnes-hut", "simple"])
    b.add_argument("--theta", type=float)
    b.add_argument("--eps", type=float)
    b.add_argument("--dt", type=float)
    b.add_argument("--steps", type=int, help="steps per run")
    b.add_argument("--depth", type=int)
    b.add_argument("--chunk", type=int)
    b.add_argument("--cores", type=int)
    b.add_argument("-A", dest="A", help="+RTS -A allocation area, e.g. 64m")
    b.add_argument("--repeats", type=int)
    b.add_argument("--pause", type=float, help="seconds between runs")
    b.add_argument("--rts", help="extra RTS options for every run")
    b.add_argument("--name", help="results folder under outputs/bench/; may contain /, "
                   "e.g. final/B1_cores")
    return b
