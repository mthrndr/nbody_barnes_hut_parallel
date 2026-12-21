.PHONY: all clean run

all:
	cabal build

run:
	cabal run nbody_barnes_hut -- bodies.csv 2 256 5 100 +RTS -N -l

run_simple:
	cabal run nbody_simple -- bodies.csv 5 100

run_solar:
	cabal run nbody_barnes_hut -- solar_bodies.csv 0 4 25 300

clean:
	cabal clean
