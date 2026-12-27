#!/usr/bin/env python3
"""Compile every query against the pinned grammar and run it on the sample.

The grammar is checked out at the exact commit extension.toml pins, so a query
that names a node the pinned grammar does not have fails here instead of in
Zed. Each query must also capture something in tests/sample.tdm: a query that
compiles but matches nothing is how the primary_expression change silently
broke the call patterns. The sample itself must parse without an ERROR or a
MISSING node, and the captures the 4.13 nodes rely on are checked by the text
they land on, not only by capture name.

The tree-sitter CLI is read from $TREE_SITTER or PATH. Set
$TANDEM_TREESITTER_DIR to use an existing checkout instead of cloning one.
"""

from __future__ import annotations

import pathlib
import re
import sys
import tempfile
from typing import NamedTuple

sys.dont_write_bytecode = True

from grammar import ROOT, find_cli, load_grammar, parse_files, run_query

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
    "runnables": ("run",),
    "textobjects": (
        "function.around",
        "function.inside",
        "class.around",
        "class.inside",
        "comment.around",
    ),
}

# Captures that must land on specific text in the sample. A capture name alone
# proves the query compiles, not that it matches the node the 4.13 grammar
# introduced: `kind`, `is`, `extern`, `unsafe`, a C type, a qualified type and
# a shorthand pattern each have a unique spelling in the sample for this.
REQUIRED_CAPTURE_TEXTS = {
    "highlights": {
        "keyword.operator": ("kind", "is"),
        "keyword": ("extern", "load", "unsafe", "get", "set"),
        "type.builtin": ("f32",),
        "string.special": ('"libz.so.1"',),
        "function": ("zlibVersion",),
        "type": ("LayoutNode",),
        "variable": ("alpha",),
        "variable.parameter": ("radians",),
    },
    "indents": {
        "indent": ("(radians: f64)",),
    },
    "folds": {
        "fold": ("(radians: f64)", "(?x: f64)"),
    },
    "outline": {
        "name": ("zlibVersion",),
        "context": ("extern",),
    },
    "runnables": {
        "run": ("main",),
    },
    "textobjects": {
        "function.around": (
            "fn (): void {}",
            "async fn (): void {}",
            'extern "m" fn cos(radians: f64): f64;',
            "(p: f64): f64 => p * 2",
        ),
        "function.inside": (
            "return a + b;",
            "this.name = v;",
            "p * 2",
        ),
        "class.around": (
            "class {}",
            "abstract class {}",
        ),
        "class.inside": (
            "area(): f64;",
            "Red = 1",
            "static count: f64 = 0;",
        ),
        "comment.around": (
            "//! A sample that exercises the constructs the queries name.",
        ),
    },
}

# Captures that must land on a specific line of the sample, found by a marker
# string on that line. The `?` in `f(?x: f64)` is the interface parameter
# marker and `?.` is optional chaining: both are punctuation, not operators.
# A member named `async` highlights as a property or function; only the
# modifier in `async async()` reads as a keyword.
REQUIRED_CAPTURE_LINES = {
    "highlights": (
        ("punctuation.delimiter", "f(?x: f64)", "?"),
        ("punctuation.delimiter", "g(...?rest: f64)", "?"),
        ("punctuation.delimiter", "obj?.a", "?."),
        ("punctuation.delimiter", 'obj?.["a"]', "?."),
        ("property", "  async: f64;", "async"),
        ("function", "  async() {}", "async"),
        ("keyword", "  async async() {}", "async"),
        ("function", "  async async() {}", "async"),
        ("keyword.operator", "const asserted = !x as T;", "as"),
        ("operator", "const asserted = !x as T;", "!"),
        ("keyword.operator", "const kindAs = kind x as T;", "kind"),
        ("keyword.operator", "const kindAs = kind x as T;", "as"),
        ("keyword", "export default fn (): void {}", "default"),
    ),
    "runnables": (
        ("run", "fn main()", "main"),
    ),
    "textobjects": (
        ("function.inside", "  return a + b;", "return a + b;"),
        ("function.inside", "  this.name = v;", "this.name = v;"),
        ("class.inside", "  area(): f64;", "area(): f64;"),
        (
            "comment.around",
            "//! A sample",
            "//! A sample that exercises the constructs the queries name.",
        ),
    ),
}

# Captures that must not appear on the sample: `?.` is punctuation, not an
# operator, and a class is not a function text object or the other way round.
FORBIDDEN_CAPTURE_TEXTS = {
    "highlights": {
        "operator": ("?.",),
    },
    "runnables": {
        "run": ("add", "dist", "fetchData"),
    },
    "textobjects": {
        "function.around": ("class {}", "abstract class {}"),
        "class.around": ("fn (): void {}", "async fn (): void {}"),
    },
}

CAPTURE_LINE = re.compile(
    r"capture: (?:\d+ - )?([\w.]+), start: \((\d+), (\d+)\), end: \((\d+), (\d+)\)"
    r"(?:, text: `(.*)`)?$"
)


class Capture(NamedTuple):
    name: str
    line: int
    column: int
    text: str | None


def captures(output: str) -> list[Capture]:
    found: list[Capture] = []
    for line in output.splitlines():
        match = CAPTURE_LINE.search(line.strip())
        if not match:
            continue
        name, start_line, start_column, _end_line, _end_column, text = match.groups()
        found.append(Capture(name, int(start_line), int(start_column), text))
    return found


def capture_texts(found: list[Capture]) -> dict[str, set[str]]:
    texts: dict[str, set[str]] = {}
    for capture in found:
        texts.setdefault(capture.name, set())
        if capture.text is not None:
            texts[capture.name].add(capture.text)
    return texts


def marker_line(lines: list[str], marker: str) -> int | None:
    for index, line in enumerate(lines):
        if marker in line:
            return index
    return None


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

        parsed = parse_files(grammar, SAMPLE)
        if parsed.returncode != 0:
            errors.append(
                f"{SAMPLE.relative_to(ROOT)} does not parse against {rev[:7]}: "
                f"{(parsed.stdout + parsed.stderr).strip()}"
            )

        # The grammar's own queries ship with the pin, and Zed replaces ours
        # with them when it finds them in the checkout. A pin whose queries do
        # not compile against its own parser is a grammar nobody can use, so
        # this fails here rather than in Zed.
        for query in sorted((grammar.checkout / "queries").glob("*.scm")):
            compiled = run_query(grammar, query)
            if compiled.returncode != 0:
                errors.append(
                    f"{rev[:7]}'s own queries/{query.name} does not compile against its "
                    f"parser: {compiled.stderr.strip()}"
                )

        sample_lines = SAMPLE.read_text().splitlines()
        for name in (
            "highlights",
            "brackets",
            "indents",
            "folds",
            "outline",
            "runnables",
            "textobjects",
        ):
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
            found = captures(matched.stdout)
            texts = capture_texts(found)
            for capture in REQUIRED_CAPTURES[name]:
                if capture not in texts:
                    errors.append(
                        f"{query.relative_to(ROOT)} produced no {capture} capture on "
                        f"{SAMPLE.relative_to(ROOT)}"
                    )
            for capture, required in REQUIRED_CAPTURE_TEXTS.get(name, {}).items():
                for text in required:
                    if text not in texts.get(capture, set()):
                        errors.append(
                            f"{query.relative_to(ROOT)} did not capture {text!r} as "
                            f"{capture} on {SAMPLE.relative_to(ROOT)}"
                        )
            for capture, marker, text in REQUIRED_CAPTURE_LINES.get(name, ()):
                line = marker_line(sample_lines, marker)
                if line is None:
                    errors.append(
                        f"{SAMPLE.relative_to(ROOT)} has no line containing {marker!r}"
                    )
                    continue
                if not any(
                    found_capture.name == capture
                    and found_capture.line == line
                    and found_capture.text == text
                    for found_capture in found
                ):
                    errors.append(
                        f"{query.relative_to(ROOT)} did not capture {text!r} as "
                        f"{capture} on the {marker!r} line of {SAMPLE.relative_to(ROOT)}"
                    )
            for capture, forbidden in FORBIDDEN_CAPTURE_TEXTS.get(name, {}).items():
                for text in forbidden:
                    if text in texts.get(capture, set()):
                        errors.append(
                            f"{query.relative_to(ROOT)} captured {text!r} as {capture} "
                            f"on {SAMPLE.relative_to(ROOT)}"
                        )

    if errors:
        for error in errors:
            print(f"check_queries: {error}", file=sys.stderr)
        return 1
    print(f"check_queries: ok (grammar {rev[:7]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
