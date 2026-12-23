# N-Body simulation using the Barnes-Hut approximation algorithm

Class project for COMSW4996-001 Parallel Functional Programming Fall 2026
Kristian Nikolov (kdn2117)

## Overview

This project implements an n-body gravity simulation in Haskell using the
Barnes-Hut approximation, with a parallel octree build and a parallel tree
traversal. A direct O(n^2) implementation is included as a reference for
accuracy checks. A Python driver (`nbody.py`) generates inputs, runs the
simulation, benchmarks it and plots the results.

## Project layout

- `nbody_barnes_hut.cabal`: Cabal configuration (executable `nbody`)
- `src/Nbody.hs`: Entry point: command-line flags, leapfrog integrator, output
- `src/BarnesHut.hs`: Parallel Barnes-Hut implementation (octree build and traversal)
- `src/Simple.hs`: Direct O(n^2) reference implementation
- `src/Common.hs`: Shared types (`Body`, `Triple`, `Settings`) and vector operations
- `nbody.py`: Python driver, the single entry point for all tools
- `nbody_tools/`: The driver's commands (generate, run, visualize, compare, bench, plot, accuracy)
- `inputs/`: Input bodies files (`x y z vx vy vz mass` per line), with `.json` suggested settings
- `outputs/`: Simulation output, benchmark results (`outputs/bench/`); not in git
- `docs/figures/`: Report figures and the scripts that draw them
- `docs/profiling/`: ThreadScope eventlogs (1, 12, 24 cores) and a GHC profile
- `docs/commands.md`: Full command reference

## Requirements

- GHC 9.10 and cabal 3.16 (tested with GHC 9.10.3, cabal 3.16.1.0), e.g. via [GHCup](https://www.haskell.org/ghcup/)
- The `parallel` package (installed automatically by cabal)
- [uv](https://docs.astral.sh/uv/) for the Python tools (tested with uv 0.13.0); uv installs
  Python 3.10+ and the dependencies (numpy, matplotlib) itself
- Optional: [ThreadScope](https://github.com/haskell/ThreadScope) to view eventlogs
- Optional: GHC profiling libraries for `run --profile` (included with GHCup installs)

## Setup

```bash
# Install uv (once), see https://docs.astral.sh/uv/getting-started/installation/
curl -LsSf https://astral.sh/uv/install.sh | sh

# In the repository: create the Python environment from uv.lock
uv sync

# Build the Haskell program
cabal build
```

`uv run` also creates the environment automatically on first use, so `uv sync`
is optional.

## Use

### Python driver

Every command asks for missing values, with defaults (press Enter to accept);
`-y` accepts every default without asking. Each command has `--help`.

```bash
uv run nbody.py generate cloud                # random cloud -> inputs/cloud.txt
uv run nbody.py generate galaxy               # one or more disk galaxies
uv run nbody.py generate solar                # the solar system (JPL Horizons data)

uv run nbody.py run barnes-hut                # builds with cabal, then runs
uv run nbody.py run barnes-hut -y --cores 12 -A 32m --chunk 64 --depth 3
uv run nbody.py run simple                    # direct reference implementation

uv run nbody.py visualize                     # animate the newest output
uv run nbody.py compare                       # Barnes-Hut against the reference

uv run nbody.py bench --vary cores=1..24      # timing sweeps
uv run nbody.py plot                          # chart the newest sweep
uv run nbody.py accuracy --theta 0.2,0.5,1.0  # force error against theta
```

Run options for analysis: `--eventlog` writes a ThreadScope eventlog next to the
output, `--profile` writes a GHC time profile (`.prof`), `--stats` prints GHC
runtime statistics.

### Basic cabal run

```bash
cabal run nbody -- --implementation barnes-hut --input inputs/cloud.txt --output output_frames.txt --theta 0.5 --eps 1.0 --dt 0.01 --depth 3 --chunk 64 --steps 5 --snapshots 100 +RTS -N12 -A32m -s -RTS
```

The values above are the tuned settings for the test machine (12 cores):
nursery `-A32m`, chunk 64, depth 3. The program runs (snapshots - 1) x steps
steps. See `docs/commands.md` for all flags and their defaults.

## Generative AI use disclaimer

Generative AI was used for creating sample inputs,
visualizing, creating a baseline simple sequential version to test against,
the benchmarking and plotting tools, and general feedback, code review and
debugging help during development. The Barnes-Hut algorithm, its
parallelization and the integrator were written by me.

The following were generated entirely using AI:

- `src/Simple.hs`
- `nbody.py` and everything in `nbody_tools/`
- The figure scripts in `docs/figures/`
- `docs/commands.md`

Additionally, the entirety of the flag handling within `src/Nbody.hs` was
generated. This section is marked by comments near the beginning of the file.
