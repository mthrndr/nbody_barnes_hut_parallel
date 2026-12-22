"""Single entry point for the n-body project.

    uv run nbody.py generate cloud|solar|galaxy   create an input file
    uv run nbody.py run barnes-hut|simple         run the Haskell simulation
    uv run nbody.py compare [REFERENCE TEST]      compare two runs
    uv run nbody.py visualize [FRAMES]            animate a run
    uv run nbody.py bench --vary NAME=VALUES      timing sweeps (see bench --help)
    uv run nbody.py plot [BENCH_FOLDER]           chart a bench sweep
    uv run nbody.py accuracy --theta VALUES       Barnes-Hut force error per theta

Every value can be given as a flag; anything left out is asked for, with the
default shown in brackets (press Enter to accept it). With -y, or when input
is not a terminal, all defaults are accepted without asking.
`uv run nbody.py <command> [<kind>] --help` lists the flags.
"""

import argparse
import sys

from nbody_tools import accuracy, bench, compare, generate, plot, run, visualize
from nbody_tools.common import Prompter

KINDS = {"generate": list(generate.GENERATORS), "run": ["barnes-hut", "simple"]}


def ask_kind(argv):
    """`generate` and `run` need a kind; if it is missing, ask for it and
    insert it so argparse sees a complete command line."""
    if not argv or argv[0] not in KINDS:
        return argv
    choices = KINDS[argv[0]]
    if len(argv) > 1 and (argv[1] in choices or argv[1] in ("-h", "--help")):
        return argv
    assume_defaults = "-y" in argv or "--yes" in argv
    kind = Prompter(assume_defaults).ask_choice(None, argv[0], choices, choices[0])
    return [argv[0], kind, *argv[1:]]


def main():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-y", "--yes", action="store_true",
                        help="accept every default without asking")

    parser = argparse.ArgumentParser(
        prog="nbody.py", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)
    generate.add_arguments(commands, common)
    run.add_arguments(commands, common)
    compare.add_arguments(commands, common)
    visualize.add_arguments(commands, common)
    bench.add_arguments(commands, common)
    plot.add_arguments(commands, common)
    accuracy.add_arguments(commands, common)

    args = parser.parse_args(ask_kind(sys.argv[1:]))
    p = Prompter(args.yes)
    try:
        if args.command == "generate":
            generate.GENERATORS[args.kind](p, args)
        elif args.command == "run":
            run.run(p, args)
        elif args.command == "compare":
            compare.compare(p, args)
        elif args.command == "visualize":
            visualize.visualize(p, args)
        elif args.command == "bench":
            bench.bench(p, args)
        elif args.command == "plot":
            plot.plot(p, args)
        elif args.command == "accuracy":
            accuracy.accuracy(p, args)
    except (KeyboardInterrupt, EOFError):
        sys.exit("\ncancelled")


if __name__ == "__main__":
    main()
