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

import pathlib
import sys
import tempfile

sys.dont_write_bytecode = True

from grammar import ROOT, find_cli, load_grammar, run_query

SAMPLE = ROOT / "tests/sample.tdm"

# Captures each query must produce on the sample.
REQUIRED_CAPTURES = {
    "highlights": (
        "comment",
        "keyword",
        "keyword.operator",
        "type",
        "type.builtin",
        "function",
        "function.method",
        "variable",
        "variable.parameter",
        "string.special",
        "punctuation.special",
    ),
    "brackets": ("open", "close"),
    "indents": ("indent", "end", "start"),
    "folds": ("fold",),
    "outline": ("item", "name", "context"),
}


def main() -> int:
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
            grammar = load_grammar(cli, pathlib.Path(tmp))
        except RuntimeError as error:
            print(f"check_queries: {error}", file=sys.stderr)
            return 2
        rev = grammar.rev

        for name in ("highlights", "brackets", "indents", "folds", "outline"):
            query = ROOT / f"languages/tdm/{name}.scm"
            compiled = run_query(grammar, query)
            if compiled.returncode != 0:
                errors.append(
                    f"{query.relative_to(ROOT)} does not compile against {rev[:7]}: "
                    f"{compiled.stderr.strip()}"
                )
                continue

            matched = run_query(grammar, query, SAMPLE)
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
