#!/usr/bin/env python3
"""Compile every query against the pinned grammar and run it on the sample.

The grammar is checked out at the exact commit extension.toml pins, so a query
that names a node the pinned grammar does not have fails here instead of in
Zed. Each query must also capture something in tests/sample.tdm: a query that
compiles but matches nothing is how the primary_expression change silently
broke the call patterns.

The tree-sitter CLI is read from $TREE_SITTER or PATH. Set
$TANDEM_TREESITTER_DIR to use an existing checkout instead of cloning one.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import tomllib

ROOT = pathlib.Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "tests/sample.tdm"

# Captures each query must produce on the sample. The empty injections query is
# checked for compilation only.
REQUIRED_CAPTURES = {
    "highlights": (
        "comment",
        "keyword",
        "type",
        "function",
        "function.method",
        "variable.parameter",
        "string.special",
        "punctuation.special",
    ),
    "brackets": ("open", "close"),
    "indents": ("indent", "end", "start"),
    "folds": ("fold",),
    "outline": ("item", "name", "context"),
}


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


def run_query(cli: str, grammar: pathlib.Path, query: pathlib.Path, *paths: pathlib.Path):
    return subprocess.run(
        [cli, "query", "-p", str(grammar), str(query), *(str(path) for path in paths)],
        capture_output=True,
        text=True,
        check=False,
    )


def main() -> int:
    extension = tomllib.loads((ROOT / "extension.toml").read_text())
    grammar = extension["grammars"]["tandem"]
    repository = grammar["repository"]
    rev = grammar["rev"]

    cli = find_cli()
    if not cli:
        print(
            "check_queries: no tree-sitter CLI (install tree-sitter-cli, or set TREE_SITTER)",
            file=sys.stderr,
        )
        return 2

    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="zed-tandem-queries-") as tmp:
        try:
            checkout = grammar_checkout(repository, rev, pathlib.Path(tmp))
        except RuntimeError as error:
            print(f"check_queries: {error}", file=sys.stderr)
            return 2

        for name in ("highlights", "brackets", "indents", "folds", "outline", "injections"):
            query = ROOT / f"languages/tdm/{name}.scm"
            compiled = run_query(cli, checkout, query)
            if compiled.returncode != 0:
                errors.append(
                    f"{query.relative_to(ROOT)} does not compile against {rev[:7]}: "
                    f"{compiled.stderr.strip()}"
                )
                continue
            if name == "injections":
                continue

            matched = run_query(cli, checkout, query, SAMPLE)
            if matched.returncode != 0:
                errors.append(
                    f"{query.relative_to(ROOT)} failed on {SAMPLE.relative_to(ROOT)}: "
                    f"{matched.stderr.strip()}"
                )
                continue
            for capture in REQUIRED_CAPTURES[name]:
                if capture not in matched.stdout:
                    errors.append(
                        f"{query.relative_to(ROOT)} produced no {capture} capture on "
                        f"{SAMPLE.relative_to(ROOT)}"
                    )

    if errors:
        for error in errors:
            print(f"check_queries: {error}", file=sys.stderr)
        return 1
    print(f"check_queries: ok (grammar {rev[:7]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
