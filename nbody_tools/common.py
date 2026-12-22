"""Shared helpers: prompting with defaults, project paths, sidecar files."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INPUTS = ROOT / "inputs"
OUTPUTS = ROOT / "outputs"


def rel(path):
    """Path shown relative to the current directory, for prompts and messages."""
    return os.path.relpath(path)


class Prompter:
    """Fills in values: a flag the user gave wins, otherwise the user is asked
    (Enter accepts the default), otherwise the default is used silently.

    Prompts are skipped when `assume_defaults` is set (-y) or when stdin is not
    a terminal, so scripted runs never hang waiting for input.
    """

    def __init__(self, assume_defaults):
        self.interactive = not assume_defaults and sys.stdin.isatty()

    def ask(self, given, label, default, convert=str, check=None):
        if given is not None:
            problem = check(given) if check else None
            if problem:
                sys.exit(f"error: {label}: {problem}")
            return given
        if not self.interactive:
            problem = check(default) if check else None
            if problem:
                sys.exit(f"error: {label}: no usable default ({problem}); pass it as a flag")
            return default
        while True:
            raw = input(f"{label} [{default}]: ").strip()
            if raw == "":
                value = default
            else:
                try:
                    value = convert(raw)
                except ValueError:
                    print(f"  not a valid value: {raw}")
                    continue
            problem = check(value) if check else None
            if problem:
                print(f"  {problem}")
                continue
            return value

    def ask_bool(self, given, label, default):
        def convert(raw):
            if raw.lower() in ("y", "yes"):
                return True
            if raw.lower() in ("n", "no"):
                return False
            raise ValueError(raw)
        shown = "y" if default else "n"
        value = self.ask(given, f"{label} (y/n)", shown, convert)
        return value if isinstance(value, bool) else value == "y"

    def ask_choice(self, given, label, choices, default):
        def check(value):
            return None if value in choices else f"choose one of: {', '.join(choices)}"
        return self.ask(given, f"{label} ({'/'.join(choices)})", default, str, check)


# Value checks for prompts and flags: return an error message or None
def positive(value):
    return None if value > 0 else "must be > 0"


def non_negative(value):
    return None if value >= 0 else "must be >= 0"


def existing_file(value):
    return None if Path(value).is_file() else "file not found"


def sidecar_path(data_path):
    """Settings file stored next to a data file: inputs/cloud.txt -> inputs/cloud.json"""
    return Path(data_path).with_suffix(".json")


def write_sidecar(data_path, info):
    with open(sidecar_path(data_path), "w") as f:
        json.dump(info, f, indent=2)
        f.write("\n")


def read_sidecar(data_path):
    path = sidecar_path(data_path)
    if not path.is_file():
        return None
    with open(path) as f:
        return json.load(f)


def newest(folder, pattern="*.txt", contains=None):
    """Most recently modified matching file in a folder, or None."""
    folder = Path(folder)
    if not folder.is_dir():
        return None
    files = [p for p in folder.glob(pattern) if contains is None or contains in p.name]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def git_info():
    """The commit the results were made with, and whether the Haskell sources
    had uncommitted changes (then the commit alone does not identify the code)."""
    import subprocess
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True, check=True).stdout.strip()
        changes = subprocess.run(["git", "status", "--porcelain", "--", "src",
                                  "nbody_barnes_hut.cabal"], cwd=ROOT,
                                 capture_output=True, text=True, check=True).stdout.strip()
    except (FileNotFoundError, subprocess.CalledProcessError):
        return {"commit": None}
    return {"commit": commit, "uncommitted_source_changes": bool(changes)}


def check_results_name(value):
    """Folder names under outputs/bench/; may contain / for groups (final/B1)."""
    parts = Path(value).parts
    if not value or Path(value).is_absolute() or ".." in parts:
        return "use a relative name such as final/B1_cores (no .. or leading /)"
    return None
