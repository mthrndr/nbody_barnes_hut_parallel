.PHONY: all clean run

all:
	cabal build

run:
	cabal run nbody_barnes_hut -- bodies.csv 2 256 +RTS -N

clean:
	cabal clean
