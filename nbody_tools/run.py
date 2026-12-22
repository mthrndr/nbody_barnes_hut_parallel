"""`run barnes-hut|simple`: builds the Haskell `nbody` executable with cabal
and runs it with flags built from the prompts.

Defaults match the Haskell defaults, except where the input's sidecar file
suggests eps/dt (and other settings) for that input. The settings used are
saved next to the output as a sidecar .json, so `compare` can check that two
runs are comparable.

--profile builds a separate profiling binary (in dist-newstyle/profiling, so the
normal optimized one is untouched) and writes OUTPUT.prof: the share of time
and allocation per function. Cost centres are added after optimization
(-fprof-late), which keeps the overhead low (~1.5x), but profiled runs are
still slower: use them for proportions, not for timings.
"""

import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

from .common import (INPUTS, OUTPUTS, ROOT, existing_file, newest, non_negative,
                     positive, read_sidecar, rel, write_sidecar)

# Must match defaultSettings in src/Nbody.hs
DEFAULTS = {"theta": 0.5, "eps": 1.0, "dt": 0.01, "depth": 2, "chunk": 256,
            "steps": 5, "snapshots": 100}


PROFILING = ["--enable-profiling", "--profiling-detail=late",
             "--builddir=dist-newstyle/profiling"]


def build(profile=False):
    """Builds the executable (quietly) and returns its path. With profile, a
    separate profiling build, so the normal binary is not rebuilt."""
    extra = PROFILING if profile else []
    if profile:
        print("Building the profiling binary (slow the first time)...", flush=True)
    try:
        subprocess.run(["cabal", "build", "-v0", *extra, "exe:nbody"], cwd=ROOT, check=True)
        found = subprocess.run(["cabal", "list-bin", "-v0", *extra, "exe:nbody"], cwd=ROOT,
                               check=True, capture_output=True, text=True)
    except FileNotFoundError:
        sys.exit("error: cabal not found; install GHC and cabal first")
    except subprocess.CalledProcessError:
        sys.exit("error: building the Haskell program failed (see above)")
    return found.stdout.strip()


def rts_size(text):
    """Check for +RTS size values such as 64m; blank means the GHC default."""
    if text and not re.fullmatch(r"\d+(\.\d+)?[kmgKMG]?", text):
        return "expected a size such as 4m or 64m (or blank for the GHC default)"
    return None


def default_input():
    preferred = INPUTS / "cloud.txt"
    if preferred.is_file():
        return rel(preferred)
    found = newest(INPUTS)
    return rel(found) if found else rel(preferred)


def run(p, args):
    implementation = args.implementation
    is_bh = implementation == "barnes-hut"

    input_path = p.ask(args.input, "input file", default_input(), str, existing_file)
    suggested = (read_sidecar(input_path) or {}).get("suggested", {})
    defaults = {**DEFAULTS, **suggested}
    if suggested:
        print(f"  (defaults below include the settings suggested for {input_path})")

    stem = Path(input_path).stem
    output = p.ask(args.output, "output file", rel(OUTPUTS / f"{stem}_{implementation}.txt"))
    settings = {"implementation": implementation, "input": input_path, "output": output}
    if is_bh:
        settings["theta"] = p.ask(args.theta, "theta (0 = exact)", defaults["theta"],
                                  float, non_negative)
    settings["eps"] = p.ask(args.eps, "softening eps", defaults["eps"], float, non_negative)
    settings["dt"] = p.ask(args.dt, "time step dt", defaults["dt"], float, positive)
    settings["steps"] = p.ask(args.steps, "steps per snapshot", defaults["steps"], int, positive)
    settings["snapshots"] = p.ask(args.snapshots, "number of snapshots",
                                  defaults["snapshots"], int, positive)
    if is_bh:
        settings["depth"] = p.ask(args.depth, "parallel tree build depth",
                                  defaults["depth"], int, non_negative)
        settings["chunk"] = p.ask(args.chunk, "bodies per traversal spark",
                                  defaults["chunk"], int, positive)
        settings["cores"] = p.ask(args.cores, "cores (+RTS -N)", min(8, os.cpu_count() or 1),
                                  int, positive)
    settings["A"] = p.ask(args.A, "allocation area per core (+RTS -A, blank = GHC default)",
                          "", str, rts_size)
    stats = p.ask_bool(args.stats, "print runtime statistics (+RTS -s)", False)
    eventlog = p.ask_bool(args.eventlog,
                          "write an eventlog for ThreadScope (slows the run; not for timing)",
                          False)
    profile = p.ask_bool(args.profile,
                         "profile time per function (separate build; slower run)", False)

    command = [build(profile), "--implementation", implementation,
               "--input", input_path, "--output", output,
               "--eps", str(settings["eps"]), "--dt", str(settings["dt"]),
               "--steps", str(settings["steps"]), "--snapshots", str(settings["snapshots"])]
    if is_bh:
        command += ["--theta", str(settings["theta"]), "--depth", str(settings["depth"]),
                    "--chunk", str(settings["chunk"])]
    rts = [f"-N{settings['cores']}"] if is_bh else []
    if settings["A"]:
        rts.append(f"-A{settings['A']}")
    if stats:
        rts.append("-s")
    eventlog_path = str(Path(output).with_suffix(".eventlog"))
    if eventlog:
        # -l: scheduler, GC and spark events; -ol: where to write the log
        rts += ["-l", f"-ol{eventlog_path}"]
    profile_path = str(Path(output).with_suffix(".prof"))
    if profile:
        # -p: time/allocation report; -po: its path without the .prof suffix
        rts += ["-p", f"-po{Path(output).with_suffix('')}"]
    rts += shlex.split(args.rts or "")
    if rts:
        command += ["+RTS", *rts, "-RTS"]

    Path(output).parent.mkdir(parents=True, exist_ok=True)
    # Flush so our lines appear before the program's own output
    print("$ " + shlex.join([rel(command[0]), *command[1:]]), flush=True)
    start = time.perf_counter()
    result = subprocess.run(command)
    elapsed = time.perf_counter() - start
    if result.returncode != 0:
        sys.exit(result.returncode)
    if eventlog:
        settings["eventlog"] = eventlog_path
    if profile:
        settings["profile"] = profile_path
    write_sidecar(output, settings)
    print(f"Wrote {output} in {elapsed:.2f} s (wall clock, including startup and output)"
          + ("; profiled, so slower than normal" if profile else ""))
    if profile:
        print(f"Wrote {profile_path}; the top table lists the costliest functions")
    if eventlog:
        print(f"Wrote {eventlog_path}; open it with: threadscope {eventlog_path}")


def add_arguments(subparsers, common):
    """Registers `run <implementation>` and its options."""
    run_parser = subparsers.add_parser("run", help="run the simulation")
    impls = run_parser.add_subparsers(dest="implementation", metavar="IMPLEMENTATION")
    for name, text in (("barnes-hut", "parallel Barnes-Hut tree code"),
                       ("simple", "direct O(n^2) reference")):
        r = impls.add_parser(name, parents=[common], help=text)
        r.add_argument("-i", "--input")
        r.add_argument("-o", "--output")
        r.add_argument("--eps", type=float, help="softening length")
        r.add_argument("--dt", type=float, help="time step")
        r.add_argument("--steps", type=int, help="steps per snapshot")
        r.add_argument("--snapshots", type=int, help="number of snapshots")
        if name == "barnes-hut":
            r.add_argument("--theta", type=float, help="opening angle, 0 = exact")
            r.add_argument("--depth", type=int, help="parallel tree build depth")
            r.add_argument("--chunk", type=int, help="bodies per traversal spark")
            r.add_argument("--cores", type=int, help="+RTS -N value")
        r.add_argument("-A", "--alloc-area", dest="A",
                       help="+RTS -A allocation area per core, e.g. 64m")
        r.add_argument("--stats", action="store_true", default=None,
                       help="print GHC runtime statistics (+RTS -s)")
        r.add_argument("--eventlog", action="store_true", default=None,
                       help="write OUTPUT.eventlog for ThreadScope (+RTS -l)")
        r.add_argument("--profile", action="store_true", default=None,
                       help="write OUTPUT.prof: time per function (profiling build)")
        r.add_argument("--rts", help='extra RTS options, e.g. --rts "-A64m -qn4"')
    return run_parser
