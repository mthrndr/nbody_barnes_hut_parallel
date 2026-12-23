# Command reference

All commands run from the repository root. Every `nbody.py` command asks for
missing values (Enter accepts the default); `-y` accepts all defaults without
asking. `--help` works on every command.

Tuned settings for this machine (12 cores): `-A32m`, chunk 64, depth 3.

## Python driver (`uv run nbody.py ...`)

### Generate inputs (written to `inputs/`)
```bash
uv run nbody.py generate cloud              # random cloud, 5000 bodies (inputs/cloud.txt)
uv run nbody.py generate cloud -y --count 10000 -o inputs/cloud_10000.txt
uv run nbody.py generate galaxy             # one or more disk galaxies
uv run nbody.py generate solar              # the solar system (JPL Horizons data)
```

### Run a simulation (written to `outputs/`)
```bash
uv run nbody.py run barnes-hut              # prompts for everything
uv run nbody.py run barnes-hut -y --cores 12 -A 32m --chunk 64 --depth 3
uv run nbody.py run simple -y               # direct O(n^2) reference
uv run nbody.py run barnes-hut -y --cores 12 -A 32m --eventlog   # + ThreadScope log
uv run nbody.py run barnes-hut -y --cores 1 --profile --snapshots 2 --steps 500  # + .prof
```

### Look at results
```bash
uv run nbody.py visualize                   # animate the newest output
uv run nbody.py visualize outputs/cloud_barnes-hut.txt --save cloud.gif
uv run nbody.py compare outputs/cloud_simple.txt outputs/cloud_barnes-hut.txt
threadscope outputs/cloud_barnes-hut.eventlog
```

### Benchmarks and figures (written to `outputs/bench/<name>/`)
```bash
# Scaling over cores
uv run nbody.py bench -y --vary cores=1..24 -A 32m --chunk 64 --depth 3 --name final/B1_cores_tuned
# Nursery size
uv run nbody.py bench -y --vary A=1m,2m,4m,8m,16m,32m,64m,128m --cores 12 --chunk 64 --depth 3
# Chunk x depth grid (heatmap)
uv run nbody.py bench -y --vary chunk=8..1024*2 --vary depth=0..4 --cores 12 -A 32m
# Runtime against theta, then accuracy against theta
uv run nbody.py bench -y --vary theta=0.2..1.0+0.2 --cores 12 -A 32m --chunk 64 --depth 3 --name final/C1_theta
uv run nbody.py accuracy -y --theta 0,0.2,0.4,0.6,0.8,1.0 --bench outputs/bench/final/C1_theta

uv run nbody.py plot outputs/bench/final/B1_cores_tuned    # saves plot_wall.png in that folder
```

### Figures in `docs/figures/`
```bash
uv run python docs/figures/make_scaling_cores.py           # from final/B1_cores_tuned
uv run python docs/figures/make_default_vs_tuned.py        # from final/B1 and final/B2
```

## Plain cabal

```bash
cabal build
```

Run with every flag (values shown are the tuned ones):
```bash
cabal run nbody -- --implementation barnes-hut --input inputs/cloud.txt --output output_frames.txt --theta 0.5 --eps 1.0 --dt 0.01 --depth 3 --chunk 64 --steps 5 --snapshots 100 +RTS -N12 -A32m -s -RTS
```

Shortest run (all defaults, one core):
```bash
cabal run nbody -- -i inputs/cloud.txt
```

Direct reference implementation:
```bash
cabal run nbody -- --implementation simple -i inputs/cloud.txt -o frames_simple.txt
```

ThreadScope eventlog:
```bash
cabal run nbody -- -i inputs/cloud.txt -o /dev/null --steps 100 --snapshots 2 +RTS -N12 -A32m -l -olnbody_N12.eventlog -RTS
threadscope nbody_N12.eventlog
```

| Flag | Meaning | Default |
|---|---|---|
| `--implementation` | `barnes-hut` or `simple` | barnes-hut |
| `-i`, `--input` | bodies file, one `x y z vx vy vz mass` per line | bodies.txt |
| `-o`, `--output` | frames file, one `frame x y z mass` per line | output_frames.txt |
| `--theta` | opening angle, 0 = exact | 0.5 |
| `--eps` | softening length | 1.0 |
| `--dt` | time step | 0.01 |
| `--depth` | tree levels built in parallel | 2 |
| `--chunk` | bodies per traversal spark | 256 |
| `--steps` | steps between snapshots | 5 |
| `--snapshots` | frames written; runs (snapshots - 1) x steps steps | 100 |
| `+RTS -N12` | cores | 1 |
| `+RTS -A32m` | nursery size per core | GHC default |
| `+RTS -s` | print time, GC and spark statistics | off |
| `+RTS -l -ol<file>` | write a ThreadScope eventlog to `<file>` | off |
