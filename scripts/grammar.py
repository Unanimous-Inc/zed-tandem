"""Shared helpers for the checks that run the pinned tree-sitter grammar.

The grammar is checked out at the exact commit extension.toml pins and built
once per check run, so a query or a snippet that names a node the pinned
grammar does not have fails here instead of in Zed. The tree-sitter CLI is read
from $TREE_SITTER or PATH, and $TANDEM_TREESITTER_DIR uses an existing checkout
instead of cloning one.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import tomllib

ROOT = pathlib.Path(__file__).resolve().parent.parent
LANG_NAME = "tandem"


class Grammar:
    def __init__(self, cli: str, lib: pathlib.Path, rev: str, checkout: pathlib.Path):
        self.cli = cli
        self.lib = lib
        self.rev = rev
        self.checkout = checkout


def pinned_grammar() -> tuple[str, str]:
    extension = tomllib.loads((ROOT / "extension.toml").read_text())
    grammar = extension["grammars"]["tandem"]
    return grammar["repository"], grammar["rev"]


def find_cli() -> str | None:
    override = os.environ.get("TREE_SITTER")
    if override:
        return override
    return shutil.which("tree-sitter")


def grammar_checkout(repository: str, rev: str, scratch: pathlib.Path) -> pathlib.Path:
    override = os.environ.get("TANDEM_TREESITTER_DIR")
    if override:
        return pathlib.Path(override).resolve()

    checkout = scratch / "tandem-treesitter"
    clone = subprocess.run(
        ["git", "clone", "--quiet", "--no-checkout", repository, str(checkout)],
        capture_output=True,
        text=True,
        check=False,
    )
    if clone.returncode != 0:
        raise RuntimeError(f"git clone {repository} failed: {clone.stderr.strip()}")
    checkout_rev = subprocess.run(
        ["git", "-C", str(checkout), "checkout", "--quiet", rev],
        capture_output=True,
        text=True,
        check=False,
    )
    if checkout_rev.returncode != 0:
        raise RuntimeError(
            f"grammar commit {rev} is not in {repository}: {checkout_rev.stderr.strip()}"
        )
    return checkout


def load_grammar(cli: str, scratch: pathlib.Path) -> Grammar:
    repository, rev = pinned_grammar()
    checkout = grammar_checkout(repository, rev, scratch)
    lib = scratch / "tandem-grammar.so"
    built = subprocess.run(
        [cli, "build", "-o", str(lib), str(checkout)],
        capture_output=True,
        text=True,
        check=False,
    )
    if built.returncode != 0:
        raise RuntimeError(
            f"building the grammar at {rev[:7]} failed: {(built.stdout + built.stderr).strip()}"
        )
    return Grammar(cli, lib, rev, checkout)


def run_query(grammar: Grammar, query: pathlib.Path, *paths: pathlib.Path):
    return subprocess.run(
        [
            grammar.cli,
            "query",
            "-l",
            str(grammar.lib),
            "--lang-name",
            LANG_NAME,
            str(query),
            *(str(path) for path in paths),
        ],
        capture_output=True,
        text=True,
        check=False,
        stdin=subprocess.DEVNULL,
    )


def parse_files(grammar: Grammar, *paths: pathlib.Path):
    return subprocess.run(
        [
            grammar.cli,
            "parse",
            "-q",
            "-l",
            str(grammar.lib),
            "--lang-name",
            LANG_NAME,
            *(str(path) for path in paths),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
