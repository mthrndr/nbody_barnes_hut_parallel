# N-Body simulation using the Barnes-Hut approximation algorithm

Class project for COMSW4996-001 Parallel Functional Programming Fall 2026
Kristian Nikolov (kdn2117)

## Overview

This project implements an n-body simulation using the barnes-hut approximation
algorithm in haskell. The overall structure of the project is as follows:

- `makefile`: Main commands to run the various programs
- `nbody_barnes_hut.cabal`: Cabal configuration
- `Nbody_common.hs`: Shared functions and constants
- `nbody_barnes_hut.hs`: Parallelized implementation
- `nbody_simple.hs`: Simple sequential implementation
- `make_solar_bodies.py`: Generate a model of the solar system for simulation
- `generate_bodies.py`: Generate randomized bodies for simulation
- `visualize.py`: Visualizer
- `compare_frames.py`: Compares differences between bodies in output files

## Use

Requires cabal. Most commands are ran using make:

- `all` builds the various cabal files
- `run` runs the parallel implementation
- `run_simple` runs the simple implementation
- `run_solar` runs the solar implementation
- `clean` removes artifacts

## Generative AI use disclaimer

The primary use of Gen AI for the project was in creating sample values,
visualizing, creating a baseline simple sequential version to test against,
as well as providing general feedback during development.

The following files were generated entirely using AI:

- `nbody_simple.hs`
- `visualize.py`
- `make_solar_bodies.py`
- `generate_bodies.py`
- `compare_frames.py`

Additionally, the entirety of the flag handling `within Nbody.hs` was also
generated. This section is denoted by comments near the beggining of the file.
