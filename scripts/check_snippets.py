#!/usr/bin/env python3
"""Check the snippet file Zed loads for Tandem.

Zed reads a snippet file named after the language's lowercase name
(`tandem.json` for the language `Tandem`) and parses it as a VS Code snippet
file: an object of name -> {prefix, body, description}, with no other fields.
Each snippet body is stripped of its tabstops and parsed with the pinned
grammar, so a snippet that would insert invalid Tandem fails here instead of in
the editor.

The tree-sitter CLI is read from $TREE_SITTER or PATH. Set
$TANDEM_TREESITTER_DIR to use an existing checkout instead of cloning one.
"""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import tomllib

sys.dont_write_bytecode = True

from grammar import ROOT, find_cli, load_grammar, parse_files

ALLOWED_FIELDS = {"prefix", "body", "description"}


def as_lines(value, field: str, name: str, errors: list[str]) -> list[str] | None:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return value
    errors.append(f"snippet {name!r}: {field} must be a string or a list of strings")
    return None


def strip_tabstops(source: str) -> str:
    """The text a snippet inserts, with tabstops and choices removed.

    Mirrors the subset of the LSP snippet grammar Zed's parser accepts:
    `$1`, `${1:default}`, `${1|a,b|}`, and the escapes `\\$`, `\\\\`, `\\}`.
    """
    out: list[str] = []
    index = 0

    def parse(stop_at_brace: bool) -> None:
        nonlocal index
        while index < len(source):
            char = source[index]
            if char == "}":
                if stop_at_brace:
                    index += 1
                    return
                out.append(char)
                index += 1
            elif char == "\\":
                index += 1
                if index < len(source) and source[index] in "$\\}":
                    out.append(source[index])
                    index += 1
                else:
                    out.append("\\")
            elif char == "$":
                index += 1
                if index < len(source) and source[index] == "{":
                    index += 1
                    start = index
                    while index < len(source) and source[index].isdigit():
                        index += 1
                    if index == start:
                        raise ValueError("expected a tabstop number after ${")
                    if index < len(source) and source[index] == "|":
                        index += 1
                        choice_start = index
                        while index < len(source) and source[index] != "|":
                            index += 1
                        out.append(source[choice_start:index])
                        if index < len(source):
                            index += 1
                        if index < len(source) and source[index] == "}":
                            index += 1
                    elif index < len(source) and source[index] == ":":
                        index += 1
                        parse(stop_at_brace=True)
                    elif index < len(source) and source[index] == "}":
                        index += 1
                    else:
                        raise ValueError("expected :, | or } in a tabstop")
                else:
                    start = index
                    while index < len(source) and source[index].isdigit():
                        index += 1
                    if index == start:
                        raise ValueError("expected a tabstop number after $")
            else:
                out.append(char)
                index += 1

    parse(stop_at_brace=False)
    return "".join(out)


def main() -> int:
    errors: list[str] = []

    extension = tomllib.loads((ROOT / "extension.toml").read_text())
    config = tomllib.loads((ROOT / "languages/tdm/config.toml").read_text())
    language = config.get("name", "")
    snippets_field = extension.get("snippets")
    if snippets_field is None:
        print("check_snippets: extension.toml has no snippets field", file=sys.stderr)
        return 1
    paths = [snippets_field] if isinstance(snippets_field, str) else snippets_field
    if not isinstance(paths, list) or not paths:
        print("check_snippets: extension.toml snippets must name a file", file=sys.stderr)
        return 1

    cli = find_cli()
    if not cli:
        print(
            "check_snippets: no tree-sitter CLI (install tree-sitter-cli, or set TREE_SITTER)",
            file=sys.stderr,
        )
        return 2

    with tempfile.TemporaryDirectory(prefix="zed-tandem-snippets-") as tmp:
        scratch = pathlib.Path(tmp)
        try:
            grammar = load_grammar(cli, scratch)
        except RuntimeError as error:
            print(f"check_snippets: {error}", file=sys.stderr)
            return 2
        rev = grammar.rev

        samples: list[tuple[pathlib.Path, str, str]] = []
        for relative in paths:
            path = (ROOT / relative).resolve()
            if not path.is_file():
                errors.append(f"snippets file {relative} does not exist")
                continue
            if path.stem != language.lower():
                errors.append(
                    f"snippets file {relative} has stem {path.stem!r}, but Zed matches "
                    f"the language name {language!r} lowercased ({language.lower()!r})"
                )
            try:
                snippets = json.loads(path.read_text())
            except json.JSONDecodeError as error:
                errors.append(f"{relative} is not valid JSON: {error}")
                continue
            if not isinstance(snippets, dict) or not snippets:
                errors.append(f"{relative} must be a non-empty object of snippets")
                continue

            seen_prefixes: dict[str, str] = {}
            for name, snippet in snippets.items():
                if not isinstance(name, str) or not name.strip():
                    errors.append(f"{relative}: a snippet has an empty name")
                    continue
                if not isinstance(snippet, dict):
                    errors.append(f"{relative}: snippet {name!r} is not an object")
                    continue
                unknown = set(snippet) - ALLOWED_FIELDS
                if unknown:
                    errors.append(
                        f"{relative}: snippet {name!r} has unknown fields {sorted(unknown)}"
                    )
                if "body" not in snippet:
                    errors.append(f"{relative}: snippet {name!r} has no body")
                    continue
                body = as_lines(snippet["body"], "body", name, errors)
                if body is None:
                    continue
                prefixes = (
                    as_lines(snippet["prefix"], "prefix", name, errors)
                    if "prefix" in snippet
                    else [name]
                )
                if prefixes is not None:
                    for prefix in prefixes:
                        if not prefix:
                            errors.append(f"{relative}: snippet {name!r} has an empty prefix")
                        elif prefix in seen_prefixes:
                            errors.append(
                                f"{relative}: prefix {prefix!r} is used by both "
                                f"{seen_prefixes[prefix]!r} and {name!r}"
                            )
                        else:
                            seen_prefixes[prefix] = name
                if "description" in snippet:
                    as_lines(snippet["description"], "description", name, errors)

                source = "\n".join(body)
                try:
                    text = strip_tabstops(source)
                except ValueError as error:
                    errors.append(f"{relative}: snippet {name!r}: {error}")
                    continue
                if not text.strip():
                    errors.append(f"{relative}: snippet {name!r} inserts nothing")
                    continue
                sample = scratch / f"snippet-{len(samples)}.tdm"
                sample.write_text(text + "\n")
                samples.append((sample, relative, name))

        if samples:
            parsed = parse_files(grammar, *(sample for sample, _, _ in samples))
            failed = {
                line.split("\t", 1)[0]
                for line in parsed.stdout.splitlines()
                if line.strip()
            }
            for sample, relative, name in samples:
                if str(sample) in failed:
                    errors.append(
                        f"{relative}: snippet {name!r} does not parse against {rev[:7]}"
                    )
            if parsed.returncode != 0 and not failed:
                errors.append(
                    f"snippet parse failed against {rev[:7]}: "
                    f"{(parsed.stdout + parsed.stderr).strip()}"
                )

    if errors:
        for error in errors:
            print(f"check_snippets: {error}", file=sys.stderr)
        return 1
    print(f"check_snippets: ok (grammar {rev[:7]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
