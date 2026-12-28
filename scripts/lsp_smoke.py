#!/usr/bin/env python3
"""Smoke-test tdm-lsp over stdio, the way the extension launches it.

The extension only finds the server, passes it the user's `lsp.tdm-lsp`
settings and runs it; everything else is the server's contract. This script
speaks the same LSP handshake Zed does and checks the answers the extension
depends on:

- initialize advertises formatting, the quickfix code actions, hover,
  definition, references, document symbols, signature help, inlay hints, rename,
  document highlights, completion and document links, with the
  `initializationOptions` the extension forwards from
  `lsp.tdm-lsp.initialization_options`;
- `workspace/didChangeConfiguration`, which Zed sends with the workspace
  configuration the extension returns from `lsp.tdm-lsp.settings`, does not
  disturb the server;
- didOpen publishes a compiler error and a lint warning;
- the format-on-save sequence Zed runs with `languages.Tandem.format_on_save`:
  didOpen, didChange to the buffer text, didSave (which refreshes diagnostics)
  and textDocument/formatting, which formats the buffer text Zed sends rather
  than the copy on disk;
- formatting an already-formatted buffer returns no edit;
- textDocument/codeAction returns the unused-binding rename and the
  missing-semicolon insert, a refactor-only request returns nothing, and
  applying each edit and saving clears the diagnostic;
- textDocument/hover shows the declaration of the name under the cursor and
  textDocument/definition returns its location, in the same file and across
  named and default imports, and after a `.` both resolve the member on the
  receiver's type, with nothing for a member the type does not declare;
- textDocument/references returns the declaration and every use of the name
  under the cursor — a local binding, a function parameter, a function or a
  constant — in the same file and across imports, and nothing for an unknown
  name;
- textDocument/documentSymbol lists the file's functions, classes, interfaces,
  enums, type aliases, `extern` functions and `let`/`const` bindings with their
  kinds, declaration and name ranges and function parameters as children, an
  empty list for an empty file and nothing for a missing file;
- textDocument/signatureHelp shows the callee's signature and the active
  parameter inside a call — a local function, the innermost nested call, an
  imported function, an `extern` function and a function with no parameters —
  and returns nothing outside a call or for a name that is not a function;
- textDocument/inlayHint returns parameter-name hints before each argument of
  a call — a local function, nested calls, an imported function and an `extern`
  function — skips a hint when the argument is already the parameter's name,
  adds none to a declaration, an unknown callee or a non-function, and returns
  only the hints in the requested range;
- textDocument/prepareRename returns the identifier's range and placeholder, or
  nothing for an unknown name, and textDocument/rename returns a workspace edit
  for a local binding, a function parameter, a named import in both files, an
  alias or default import only in the current file, and nothing for an invalid
  new name or an unknown name;
- textDocument/documentHighlight marks the declaration of the name under the
  cursor as a write and each use as a read — a local binding, a function
  parameter, a function and its call, a named import and an alias — in the
  current file only, and returns nothing for an unknown name or a namespace
  import;
- textDocument/completion returns the declarations in scope — top-level
  declarations and the enclosing function's parameters and locals — imported
  bindings and Tandem keywords, each with its completion kind and a detail
  line (the declaration signature, the import source or `keyword`); a scoped
  declaration wins on a name collision, items are filtered by the identifier
  prefix before the cursor, a missing file returns nothing and an unmatched
  prefix returns an empty list; inside an import source string it lists the
  `.tdm` files of the directory the string names, filtered by the typed
  prefix, with an empty list for a directory that does not exist; inside an
  import's braces it lists the names the module exports, with an empty list
  for a module that cannot be found;
- textDocument/semanticTokens/full classifies the identifiers of the document
  from a legend that names nine token types and the `declaration` and
  `readonly` modifiers: a function's name at its declaration and at its call,
  a parameter's name at its declaration and at its use, a `const` as a
  readonly variable;
- textDocument/documentLink links each import source string to the imported
  file — resolving a missing `.tdm` extension and a directory `index.tdm` —
  with one link shared by several names imported from the same statement; an
  import whose target cannot be found keeps its range and tooltip without a
  target, a file with no imports returns an empty list and a missing file
  returns nothing.

tdm-lsp is read from $TDM_LSP or PATH, and tandem from $TANDEM_BIN or PATH.
"""

from __future__ import annotations

import json
import os
import pathlib
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time

BROKEN = 'fn main() {\n  let x: number = 1;\n  println(x)\n}\n'
UNFORMATTED = 'fn main() {\nlet x:number=1;\nif(x>0){println(x);}\n}\n'
FORMATTED = (
    'fn main() {\n'
    '  let x: number = 1;\n'
    '  if (x > 0) {\n'
    '    println(x);\n'
    '  }\n'
    '}\n'
)
SAVED_ON_DISK = 'fn main() {\nlet a:number=1;\n}\n'
CHANGED_BUFFER = 'fn main() {\nlet b:number=2;\nif(b>0){println(b);}\n}\n'
FORMATTED_CHANGED = (
    'fn main() {\n'
    '  let b: number = 2;\n'
    '  if (b > 0) {\n'
    '    println(b);\n'
    '  }\n'
    '}\n'
)
UNUSED_BINDING = 'const unused = 1;\nprintln(2);\n'
FIXED_UNUSED_BINDING = 'const _unused = 1;\nprintln(2);\n'
MISSING_SEMICOLON = 'let x: number = 1\nprintln(x);\n'
FIXED_MISSING_SEMICOLON = 'let x: number = 1;\nprintln(x);\n'
HOVER_SOURCE = (
    'fn add(a: number, b: number): number {\n'
    '  const total = a + b;\n'
    '  return total;\n'
    '}\n'
    'const value = add(1, 2);\n'
    'println(missing);\n'
)
IMPORTED_SOURCE = (
    'export const PI: number = 3.14159;\n'
    'export fn area(r: number): number { return PI * r * r; }\n'
    'export default fn version(): string { return "1.0"; }\n'
)
IMPORTING_SOURCE = (
    'import version from "./lib/geometry.tdm";\n'
    'import { area, PI } from "./lib/geometry.tdm";\n'
    'println(area(2) + PI);\n'
    'println(version());\n'
)
SYMBOLS_SOURCE = (
    'fn add(a: number, b: number): number {\n'
    '  const total = a + b;\n'
    '  return total;\n'
    '}\n'
    'class Vec {\n'
    '  x: number;\n'
    '}\n'
    'interface Shape {\n'
    '  area(): number;\n'
    '}\n'
    'enum Color {\n'
    '  Red,\n'
    '}\n'
    'type Point = { x: number, y: number };\n'
    'extern fn puts(s: string): void;\n'
    'const PI: number = 3.14;\n'
    'let count: number = 0;\n'
)
RANGES_SOURCE = (
    'fn add(a: number): number {\n'
    '  return a;\n'
    '}\n'
    'class Vec {\n'
    '  x: number;\n'
    '}\n'
    'const PI: number = 3.14;\n'
)
PARAMETERS_SOURCE = (
    'fn add(a: number, b: number): number {\n'
    '  return a + b;\n'
    '}\n'
)
EMPTY_SOURCE = ''
SIGNATURE_SOURCE = (
    'fn add(a: number, b: number): number {\n'
    '  return a + b;\n'
    '}\n'
    'const value = add(1, 2);\n'
)
NESTED_SIGNATURE_SOURCE = (
    'fn inner(x: number, y: number): number { return x + y; }\n'
    'fn outer(a: number, b: number): number { return a + b; }\n'
    'const value = outer(inner(1, 2), 3);\n'
)
IMPORTED_SIGNATURE_SOURCE = (
    'export fn scale(value: number, factor: number): number { return value * factor; }\n'
)
IMPORTING_SIGNATURE_SOURCE = (
    'import { scale } from "./lib/signatures.tdm";\n'
    'println(scale(2, 3));\n'
)
EXTERN_SIGNATURE_SOURCE = (
    'extern fn puts(s: string): void;\n'
    'fn main(): void {\n'
    '  puts("hi");\n'
    '}\n'
)
NO_PARAMETERS_SIGNATURE_SOURCE = (
    'fn greet(): void {\n'
    '  return;\n'
    '}\n'
    'fn main(): void {\n'
    '  greet();\n'
    '}\n'
)
UNKNOWN_CALLEE_SIGNATURE_SOURCE = (
    'fn main(): void {\n'
    '  missing(1);\n'
    '}\n'
)
NON_FUNCTION_SIGNATURE_SOURCE = (
    'const value = 1;\n'
    'fn main(): void {\n'
    '  value(1);\n'
    '}\n'
)
FULL_RANGE = {
    "start": {"line": 0, "character": 0},
    "end": {"line": 100, "character": 0},
}
INLAY_SOURCE = (
    'fn add(a: number, b: number): number { return a + b; }\n'
    'const value = add(1, 2);\n'
)
INLAY_SAME_NAME_SOURCE = (
    'fn add(a: number, b: number): number { return a + b; }\n'
    'const a = 1;\n'
    'const value = add(a, 2);\n'
)
INLAY_NESTED_SOURCE = (
    'fn inner(x: number, y: number): number { return x + y; }\n'
    'fn outer(a: number, b: number): number { return a + b; }\n'
    'const value = outer(inner(1, 2), 3);\n'
)
INLAY_IMPORTED_SOURCE = (
    'export fn area(r: number, scale: number): number { return r * scale; }\n'
)
INLAY_IMPORTING_SOURCE = (
    'import { area } from "./lib/inlay_geometry.tdm";\n'
    'println(area(2, 3));\n'
)
INLAY_EXTERN_SOURCE = (
    'extern fn puts(s: string): void;\n'
    'fn main(): void {\n'
    '  puts("hi");\n'
    '}\n'
)
INLAY_DECLARATION_SOURCE = (
    'fn add(a: number, b: number): number { return a + b; }\n'
)
INLAY_UNKNOWN_SOURCE = (
    'fn main(): void {\n'
    '  missing(1);\n'
    '}\n'
)
INLAY_NON_FUNCTION_SOURCE = (
    'const value = 1;\n'
    'fn main(): void {\n'
    '  value(1);\n'
    '}\n'
)
RENAME_SOURCE = (
    'fn add(a: number, b: number): number { return a + b; }\n'
    'const value = add(1, 2);\n'
    'println(value);\n'
)
RENAME_UNKNOWN_SOURCE = 'fn main(): void { println(missing); }\n'
RENAME_PARAMETER_SOURCE = (
    'fn add(a: number, b: number): number {\n'
    '  return a + b;\n'
    '}\n'
)
RENAME_IMPORTED_SOURCE = 'export fn area(r: number): number { return r * r; }\n'
RENAME_IMPORTING_SOURCE = (
    'import { area } from "./lib/rename_geometry.tdm";\n'
    'println(area(2));\n'
)
RENAME_ALIAS_SOURCE = (
    'import { area as shape } from "./lib/rename_geometry.tdm";\n'
    'println(shape(2));\n'
)
RENAME_DEFAULT_SOURCE = 'export default fn version(): string { return "1"; }\n'
RENAME_DEFAULT_IMPORT_SOURCE = (
    'import version from "./lib/rename_version.tdm";\n'
    'println(version());\n'
)
RENAME_INVALID_SOURCE = 'const value = 1;\nprintln(value);\n'
RENAME_UNKNOWN_NAME_SOURCE = 'println(missing);\n'
HIGHLIGHT_SOURCE = (
    'fn add(a: number, b: number): number { return a + b; }\n'
    'const value = add(1, 2);\n'
    'println(value);\n'
)
HIGHLIGHT_PARAMETER_SOURCE = (
    'fn add(a: number, b: number): number {\n'
    '  return a + b;\n'
    '}\n'
)
HIGHLIGHT_IMPORTED_SOURCE = 'export fn area(r: number): number { return r * r; }\n'
HIGHLIGHT_IMPORTING_SOURCE = (
    'import { area } from "./lib/highlight_geometry.tdm";\n'
    'println(area(2));\n'
)
HIGHLIGHT_ALIAS_SOURCE = (
    'import { area as shape } from "./lib/highlight_geometry.tdm";\n'
    'println(shape(2));\n'
)
HIGHLIGHT_USE_SOURCE = 'const value = 1;\nprintln(value);\n'
HIGHLIGHT_DECLARATION_SOURCE = (
    'fn add(a: number, b: number): number { return a + b; }\n'
    'const total = add(1, 2);\n'
)
HIGHLIGHT_UNKNOWN_SOURCE = 'println(missing);\n'
HIGHLIGHT_NAMESPACE_SOURCE = (
    'import * as geo from "./lib/highlight_geometry.tdm";\n'
    'println(geo);\n'
)
COMPLETION_SOURCE = (
    'fn add(a: number, b: number): number { return a + b; }\n'
    'const value = add(1, 2);\n'
)
COMPLETION_IMPORTED_SOURCE = 'export fn area(r: number): number { return r * r; }\n'
COMPLETION_DEFAULT_SOURCE = 'export default fn version(): string { return "1"; }\n'
COMPLETION_IMPORTING_SOURCE = (
    'import { area as shape } from "./lib/completion_geometry.tdm";\n'
    'import version from "./lib/completion_version.tdm";\n'
    'println(shape(2));\n'
)
COMPLETION_EMPTY_SOURCE = ""
COMPLETION_PREFIX_SOURCE = 'const value = 1;\n'
COMPLETION_COLLISION_SOURCE = (
    'fn f(value: number): number { return value; }\n'
    'const value = 2;\n'
)
COMPLETION_NAMESPACE_SOURCE = (
    'import * as geo from "./lib/completion_geometry.tdm";\n'
    'println(geo);\n'
)
COMPLETION_EXTERN_SOURCE = 'extern fn puts(s: string);\n'
COMPLETION_NO_MATCH_SOURCE = 'const value = 1; // zz\n'
LINK_SOURCE = (
    'import { area } from "./lib/link_geometry.tdm";\n'
    'println(area(2));\n'
)
LINK_IMPORTED_SOURCE = (
    'export fn area(r: number): number { return r * r; }\n'
    'export fn perimeter(r: number): number { return r * 2; }\n'
)
LINK_DEFAULT_SOURCE = 'export default fn version(): string { return "1"; }\n'
LINK_SEVERAL_SOURCE = (
    'import { area } from "./lib/link_geometry.tdm";\n'
    'import version from "./lib/link_version.tdm";\n'
    'import * as geo from "./lib/link_geometry.tdm";\n'
)
LINK_MISSING_SOURCE = 'import { x } from "./missing.tdm";\n'
LINK_SHARED_SOURCE = 'import { area, perimeter } from "./lib/link_geometry.tdm";\n'
LINK_NONE_SOURCE = 'fn main(): void {}\n'
LINK_EXTENSIONLESS_SOURCE = 'import { area } from "./lib/link_geometry";\n'
LINK_DIRECTORY_SOURCE = 'import { area } from "./lib/link_pkg";\n'
LINK_INDEX_SOURCE = 'export fn area(r: number): number { return r * r; }\n'
LINK_SINGLE_SOURCE = "import { area } from './lib/link_geometry.tdm';\n"
TYPE_IMPORT_LIB_SOURCE = (
    'export class Circle {\n'
    '  radius: f64;\n'
    '}\n'
)
TYPE_IMPORT_SOURCE = (
    'import { Circle } from "./lib/type_import_lib.tdm";\n'
    'fn main(): void {\n'
    '  const c: Circle = new Circle();\n'
    '  println(c);\n'
    '}\n'
)
IMPLEMENTATION_SOURCE = (
    'interface Shape {\n'
    '  area(): f64;\n'
    '}\n'
    'class Square implements Shape {\n'
    '  side: f64;\n'
    '  area(): f64 { return 0; }\n'
    '}\n'
    'class Circle implements Shape {\n'
    '  radius: f64;\n'
    '  area(): f64 { return 0; }\n'
    '}\n'
)
TYPE_SOURCE = (
    'class Vec {\n'
    '  x: f64;\n'
    '}\n'
    'interface Shape {\n'
    '  area(): f64;\n'
    '}\n'
    'fn show(s: Shape): void {\n'
    '  println(s);\n'
    '}\n'
    'fn main(): void {\n'
    '  const v: Vec = new Vec();\n'
    '  println(v);\n'
    '}\n'
)
MEMBER_ENUM_SOURCE = (
    'enum Color {\n'
    '  Red = 1,\n'
    '  Green,\n'
    '}\n'
    'fn main(): void {\n'
    '  const c: Color = Color.Red;\n'
    '  c.\n'
    '}\n'
)
MEMBER_SOURCE = (
    'class Vec {\n'
    '  x: f64;\n'
    '  y: f64;\n'
    '  add(o: Vec): Vec { return this; }\n'
    '}\n'
    'fn main(): void {\n'
    '  const v: Vec = new Vec();\n'
    '  v.\n'
    '}\n'
)
MEMBER_PREFIX_SOURCE = (
    'class Vec {\n'
    '  x: f64;\n'
    '  add(o: Vec): Vec { return this; }\n'
    '}\n'
    'fn main(): void {\n'
    '  const v: Vec = new Vec();\n'
    '  v.a\n'
    '}\n'
)
MEMBER_ACCESS_SOURCE = (
    'class Vec {\n'
    '  x: f64;\n'
    '  add(o: Vec): Vec { return this; }\n'
    '}\n'
    'fn main(): void {\n'
    '  const v: Vec = new Vec();\n'
    '  println(v.add(v));\n'
    '}\n'
)
MEMBER_UNKNOWN_SOURCE = (
    'class Vec {\n'
    '  x: f64;\n'
    '}\n'
    'fn main(): void {\n'
    '  const v: Vec = new Vec();\n'
    '  println(v.missing);\n'
    '}\n'
)
IMPORT_PATH_SOURCE = (
    'import { Circle } from "./lib/paths/\n'
    'fn main(): void {}\n'
)
IMPORT_PATH_PREFIX_SOURCE = (
    'import { Circle } from "./lib/paths/ge\n'
    'fn main(): void {}\n'
)
IMPORT_PATH_MISSING_SOURCE = (
    'import { Circle } from "./lib/nope/\n'
    'fn main(): void {}\n'
)
IMPORT_NAMES_SOURCE = (
    'import { } from "./lib/exports.tdm";\n'
    'fn main(): void {}\n'
)
IMPORT_NAMES_LIB_SOURCE = (
    'export class Circle {\n'
    '  radius: f64;\n'
    '}\n'
    'export const PI: f64 = 3.14;\n'
    'export fn perimeter(r: f64): f64 { return 0.0; }\n'
    'const hidden: f64 = 1.0;\n'
)
IMPORT_NAMES_PREFIX_SOURCE = (
    'import { Ci } from "./lib/exports.tdm";\n'
    'fn main(): void {}\n'
)
IMPORT_NAMES_MISSING_SOURCE = (
    'import { } from "./lib/nope.tdm";\n'
    'fn main(): void {}\n'
)
SEMANTIC_SOURCE = (
    'fn add(a: number, b: number): number {\n'
    '  return a + b;\n'
    '}\n'
    'const PI: number = 3.14;\n'
    'println(add(PI, PI));\n'
)
WORKSPACE_SYMBOLS_LIB_SOURCE = (
    'export fn perimeter(a: f64, b: f64): f64 {\n'
    '  return a + b;\n'
    '}\n'
    'export const SCALE: f64 = 2.0;\n'
)
WORKSPACE_SYMBOLS_APP_SOURCE = (
    'import { perimeter } from "./lib/workspace_symbols_lib.tdm";\n'
    'fn run(): void {\n'
    '  const local = perimeter(1.0, 2.0);\n'
    '}\n'
    'class Widget { x: f64; }\n'
)
INITIALIZATION_OPTIONS = {"format_on_save": True}
WORKSPACE_SETTINGS = {"tandem": {"lint": True}}


class Client:
    def __init__(self, command: str) -> None:
        self.process = subprocess.Popen(
            [command],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.messages: queue.Queue[dict] = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        stream = self.process.stdout
        while True:
            headers: dict[str, str] = {}
            while True:
                line = stream.readline()
                if not line:
                    return
                if line in (b"\r\n", b"\n"):
                    break
                key, _, value = line.decode("utf-8").partition(":")
                headers[key.strip().lower()] = value.strip()
            length = int(headers.get("content-length", "0"))
            body = stream.read(length)
            if len(body) < length:
                return
            try:
                self.messages.put(json.loads(body))
            except json.JSONDecodeError:
                continue

    def send(self, message: dict) -> None:
        assert self.process.stdin is not None
        body = json.dumps({"jsonrpc": "2.0", **message}).encode("utf-8")
        self.process.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
        self.process.stdin.flush()

    def wait_for(self, predicate, timeout: float = 15.0) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("timed out waiting for a language server message")
            try:
                message = self.messages.get(timeout=remaining)
            except queue.Empty as error:
                raise TimeoutError("timed out waiting for a language server message") from error
            if predicate(message):
                return message

    def close(self) -> None:
        try:
            self.send({"id": 3, "method": "shutdown", "params": None})
            self.wait_for(lambda m: m.get("id") == 3, timeout=5)
            self.send({"method": "exit", "params": None})
            self.process.wait(timeout=5)
        except Exception:
            self.process.kill()
        finally:
            if self.process.stdin:
                self.process.stdin.close()


def open_document(client: Client, uri: str, text: str) -> list[dict]:
    """Sends didOpen and returns the diagnostics the server publishes."""
    client.send(
        {
            "method": "textDocument/didOpen",
            "params": {
                "textDocument": {
                    "uri": uri,
                    "languageId": "tandem",
                    "version": 1,
                    "text": text,
                }
            },
        }
    )
    published = client.wait_for(
        lambda m: m.get("method") == "textDocument/publishDiagnostics"
        and m.get("params", {}).get("uri") == uri
    )
    return published["params"]["diagnostics"]


def format_document(client: Client, request_id: int, uri: str) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/formatting",
            "params": {
                "textDocument": {"uri": uri},
                "options": {"tabSize": 2, "insertSpaces": True},
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def code_actions(
    client: Client,
    request_id: int,
    uri: str,
    diagnostic: dict,
    only: list[str] | None = None,
) -> dict:
    context: dict = {"diagnostics": [diagnostic]}
    if only is not None:
        context["only"] = only
    client.send(
        {
            "id": request_id,
            "method": "textDocument/codeAction",
            "params": {
                "textDocument": {"uri": uri},
                "range": diagnostic["range"],
                "context": context,
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def hover(client: Client, request_id: int, uri: str, line: int, character: int) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/hover",
            "params": {
                "textDocument": {"uri": uri},
                "position": {"line": line, "character": character},
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def definition(client: Client, request_id: int, uri: str, line: int, character: int) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/definition",
            "params": {
                "textDocument": {"uri": uri},
                "position": {"line": line, "character": character},
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def references(
    client: Client,
    request_id: int,
    uri: str,
    line: int,
    character: int,
    include_declaration: bool = True,
) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/references",
            "params": {
                "textDocument": {"uri": uri},
                "position": {"line": line, "character": character},
                "context": {"includeDeclaration": include_declaration},
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def document_symbols(client: Client, request_id: int, uri: str) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/documentSymbol",
            "params": {"textDocument": {"uri": uri}},
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def signature_help(
    client: Client, request_id: int, uri: str, line: int, character: int
) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/signatureHelp",
            "params": {
                "textDocument": {"uri": uri},
                "position": {"line": line, "character": character},
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def implementation(
    client: Client, request_id: int, uri: str, line: int, character: int
) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/implementation",
            "params": {
                "textDocument": {"uri": uri},
                "position": {"line": line, "character": character},
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def type_definition(
    client: Client, request_id: int, uri: str, line: int, character: int
) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/typeDefinition",
            "params": {
                "textDocument": {"uri": uri},
                "position": {"line": line, "character": character},
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def workspace_symbols(client: Client, request_id: int, query: str) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "workspace/symbol",
            "params": {"query": query},
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def inlay_hints(client: Client, request_id: int, uri: str, range: dict) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/inlayHint",
            "params": {
                "textDocument": {"uri": uri},
                "range": range,
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def prepare_rename(
    client: Client, request_id: int, uri: str, line: int, character: int
) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/prepareRename",
            "params": {
                "textDocument": {"uri": uri},
                "position": {"line": line, "character": character},
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def rename(
    client: Client,
    request_id: int,
    uri: str,
    line: int,
    character: int,
    new_name: str,
) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/rename",
            "params": {
                "textDocument": {"uri": uri},
                "position": {"line": line, "character": character},
                "newName": new_name,
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def document_highlights(
    client: Client, request_id: int, uri: str, line: int, character: int
) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/documentHighlight",
            "params": {
                "textDocument": {"uri": uri},
                "position": {"line": line, "character": character},
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def completion(
    client: Client, request_id: int, uri: str, line: int, character: int
) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/completion",
            "params": {
                "textDocument": {"uri": uri},
                "position": {"line": line, "character": character},
            },
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def document_links(client: Client, request_id: int, uri: str) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/documentLink",
            "params": {"textDocument": {"uri": uri}},
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def semantic_tokens(client: Client, request_id: int, uri: str) -> dict:
    client.send(
        {
            "id": request_id,
            "method": "textDocument/semanticTokens/full",
            "params": {"textDocument": {"uri": uri}},
        }
    )
    return client.wait_for(lambda m: m.get("id") == request_id)


def decode_semantic_tokens(data: list[int], types: list[str]) -> dict:
    tokens = {}
    line = 0
    character = 0
    for index in range(0, len(data), 5):
        delta_line, delta_start, length, token_type, modifiers = data[
            index : index + 5
        ]
        line += delta_line
        character = character + delta_start if delta_line == 0 else delta_start
        name = types[token_type] if token_type < len(types) else str(token_type)
        tokens[(line, character)] = {
            "length": length,
            "type": name,
            "modifiers": modifiers,
        }
    return tokens


def completion_item(items: list[dict], label: str) -> dict | None:
    for item in items or []:
        if item.get("label") == label:
            return item
    return None


def apply_edit(text: str, edit: dict) -> str:
    lines = text.split("\n")
    start = edit["range"]["start"]
    end = edit["range"]["end"]
    start_offset = sum(len(line) + 1 for line in lines[: start["line"]]) + start["character"]
    end_offset = sum(len(line) + 1 for line in lines[: end["line"]]) + end["character"]
    return text[:start_offset] + edit["newText"] + text[end_offset:]


def main() -> int:
    lsp = os.environ.get("TDM_LSP") or shutil.which("tdm-lsp")
    if not lsp:
        print("lsp_smoke: no tdm-lsp (install tandem.nvim, or set TDM_LSP)", file=sys.stderr)
        return 2
    if not (os.environ.get("TANDEM_BIN") or shutil.which("tandem")):
        print("lsp_smoke: no tandem binary (put it on PATH, or set TANDEM_BIN)", file=sys.stderr)
        return 2

    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="zed-tandem-lsp-") as tmp:
        root = pathlib.Path(tmp)
        broken = root / "broken.tdm"
        unformatted = root / "unformatted.tdm"
        saved = root / "save.tdm"
        formatted = root / "formatted.tdm"
        unused = root / "unused.tdm"
        semicolon = root / "semicolon.tdm"
        hover_file = root / "hover.tdm"
        geometry = root / "lib" / "geometry.tdm"
        importing = root / "importing.tdm"
        symbols_file = root / "symbols.tdm"
        ranges_file = root / "ranges.tdm"
        parameters_file = root / "parameters.tdm"
        empty_file = root / "empty.tdm"
        signature_file = root / "signature.tdm"
        nested_signature_file = root / "nested_signature.tdm"
        signatures_lib = root / "lib" / "signatures.tdm"
        importing_signature_file = root / "importing_signature.tdm"
        extern_signature_file = root / "extern_signature.tdm"
        no_parameters_signature_file = root / "no_parameters_signature.tdm"
        unknown_callee_file = root / "unknown_callee.tdm"
        non_function_file = root / "non_function.tdm"
        inlay_file = root / "inlay.tdm"
        inlay_same_name_file = root / "inlay_same_name.tdm"
        inlay_nested_file = root / "inlay_nested.tdm"
        inlay_geometry = root / "lib" / "inlay_geometry.tdm"
        inlay_importing_file = root / "inlay_importing.tdm"
        inlay_extern_file = root / "inlay_extern.tdm"
        inlay_declaration_file = root / "inlay_declaration.tdm"
        inlay_unknown_file = root / "inlay_unknown.tdm"
        inlay_non_function_file = root / "inlay_non_function.tdm"
        rename_file = root / "rename.tdm"
        rename_unknown_file = root / "rename_unknown.tdm"
        rename_parameter_file = root / "rename_parameter.tdm"
        rename_geometry = root / "lib" / "rename_geometry.tdm"
        rename_importing_file = root / "rename_importing.tdm"
        rename_alias_file = root / "rename_alias.tdm"
        rename_version = root / "lib" / "rename_version.tdm"
        rename_default_file = root / "rename_default.tdm"
        rename_invalid_file = root / "rename_invalid.tdm"
        rename_unknown_name_file = root / "rename_unknown_name.tdm"
        highlight_file = root / "highlight.tdm"
        highlight_parameter_file = root / "highlight_parameter.tdm"
        highlight_geometry = root / "lib" / "highlight_geometry.tdm"
        highlight_importing_file = root / "highlight_importing.tdm"
        highlight_alias_file = root / "highlight_alias.tdm"
        highlight_use_file = root / "highlight_use.tdm"
        highlight_declaration_file = root / "highlight_declaration.tdm"
        highlight_unknown_file = root / "highlight_unknown.tdm"
        highlight_namespace_file = root / "highlight_namespace.tdm"
        completion_file = root / "completion.tdm"
        completion_geometry = root / "lib" / "completion_geometry.tdm"
        completion_version = root / "lib" / "completion_version.tdm"
        completion_importing_file = root / "completion_importing.tdm"
        completion_empty_file = root / "completion_empty.tdm"
        completion_prefix_file = root / "completion_prefix.tdm"
        completion_collision_file = root / "completion_collision.tdm"
        completion_namespace_file = root / "completion_namespace.tdm"
        completion_extern_file = root / "completion_extern.tdm"
        completion_no_match_file = root / "completion_no_match.tdm"
        link_file = root / "link.tdm"
        link_geometry = root / "lib" / "link_geometry.tdm"
        link_version = root / "lib" / "link_version.tdm"
        link_several_file = root / "link_several.tdm"
        link_missing_file = root / "link_missing.tdm"
        link_shared_file = root / "link_shared.tdm"
        link_none_file = root / "link_none.tdm"
        link_extensionless_file = root / "link_extensionless.tdm"
        link_pkg = root / "lib" / "link_pkg" / "index.tdm"
        link_directory_file = root / "link_directory.tdm"
        link_single_file = root / "link_single.tdm"
        implementation_file = root / "implementation.tdm"
        type_import_lib = root / "lib" / "type_import_lib.tdm"
        type_import_file = root / "type_import.tdm"
        type_file = root / "type_definition.tdm"
        member_enum_file = root / "member_enum.tdm"
        member_file = root / "member.tdm"
        member_prefix_file = root / "member_prefix.tdm"
        member_access_file = root / "member_access.tdm"
        member_unknown_file = root / "member_unknown.tdm"
        import_path_file = root / "import_path.tdm"
        import_path_prefix_file = root / "import_path_prefix.tdm"
        import_path_missing_file = root / "import_path_missing.tdm"
        import_names_file = root / "import_names.tdm"
        import_names_prefix_file = root / "import_names_prefix.tdm"
        import_names_missing_file = root / "import_names_missing.tdm"
        semantic_file = root / "semantic.tdm"
        import_names_lib = root / "lib" / "exports.tdm"
        import_path_lib = root / "lib" / "paths"
        import_path_geometry = import_path_lib / "geometry.tdm"
        import_path_colors = import_path_lib / "colors.tdm"
        workspace_symbols_lib = root / "lib" / "workspace_symbols_lib.tdm"
        workspace_symbols_app = root / "workspace_symbols.tdm"
        broken.write_text(BROKEN)
        unformatted.write_text(UNFORMATTED)
        saved.write_text(SAVED_ON_DISK)
        formatted.write_text(FORMATTED)
        unused.write_text(UNUSED_BINDING)
        semicolon.write_text(MISSING_SEMICOLON)
        hover_file.write_text(HOVER_SOURCE)
        geometry.parent.mkdir(parents=True, exist_ok=True)
        geometry.write_text(IMPORTED_SOURCE)
        importing.write_text(IMPORTING_SOURCE)
        symbols_file.write_text(SYMBOLS_SOURCE)
        ranges_file.write_text(RANGES_SOURCE)
        parameters_file.write_text(PARAMETERS_SOURCE)
        empty_file.write_text(EMPTY_SOURCE)
        signature_file.write_text(SIGNATURE_SOURCE)
        nested_signature_file.write_text(NESTED_SIGNATURE_SOURCE)
        signatures_lib.write_text(IMPORTED_SIGNATURE_SOURCE)
        importing_signature_file.write_text(IMPORTING_SIGNATURE_SOURCE)
        extern_signature_file.write_text(EXTERN_SIGNATURE_SOURCE)
        no_parameters_signature_file.write_text(NO_PARAMETERS_SIGNATURE_SOURCE)
        unknown_callee_file.write_text(UNKNOWN_CALLEE_SIGNATURE_SOURCE)
        non_function_file.write_text(NON_FUNCTION_SIGNATURE_SOURCE)
        inlay_file.write_text(INLAY_SOURCE)
        inlay_same_name_file.write_text(INLAY_SAME_NAME_SOURCE)
        inlay_nested_file.write_text(INLAY_NESTED_SOURCE)
        inlay_geometry.write_text(INLAY_IMPORTED_SOURCE)
        inlay_importing_file.write_text(INLAY_IMPORTING_SOURCE)
        inlay_extern_file.write_text(INLAY_EXTERN_SOURCE)
        inlay_declaration_file.write_text(INLAY_DECLARATION_SOURCE)
        inlay_unknown_file.write_text(INLAY_UNKNOWN_SOURCE)
        inlay_non_function_file.write_text(INLAY_NON_FUNCTION_SOURCE)
        rename_file.write_text(RENAME_SOURCE)
        rename_unknown_file.write_text(RENAME_UNKNOWN_SOURCE)
        rename_parameter_file.write_text(RENAME_PARAMETER_SOURCE)
        rename_geometry.write_text(RENAME_IMPORTED_SOURCE)
        rename_importing_file.write_text(RENAME_IMPORTING_SOURCE)
        rename_alias_file.write_text(RENAME_ALIAS_SOURCE)
        rename_version.write_text(RENAME_DEFAULT_SOURCE)
        rename_default_file.write_text(RENAME_DEFAULT_IMPORT_SOURCE)
        rename_invalid_file.write_text(RENAME_INVALID_SOURCE)
        rename_unknown_name_file.write_text(RENAME_UNKNOWN_NAME_SOURCE)
        highlight_file.write_text(HIGHLIGHT_SOURCE)
        highlight_parameter_file.write_text(HIGHLIGHT_PARAMETER_SOURCE)
        highlight_geometry.write_text(HIGHLIGHT_IMPORTED_SOURCE)
        highlight_importing_file.write_text(HIGHLIGHT_IMPORTING_SOURCE)
        highlight_alias_file.write_text(HIGHLIGHT_ALIAS_SOURCE)
        highlight_use_file.write_text(HIGHLIGHT_USE_SOURCE)
        highlight_declaration_file.write_text(HIGHLIGHT_DECLARATION_SOURCE)
        highlight_unknown_file.write_text(HIGHLIGHT_UNKNOWN_SOURCE)
        highlight_namespace_file.write_text(HIGHLIGHT_NAMESPACE_SOURCE)
        completion_file.write_text(COMPLETION_SOURCE)
        completion_geometry.write_text(COMPLETION_IMPORTED_SOURCE)
        completion_version.write_text(COMPLETION_DEFAULT_SOURCE)
        completion_importing_file.write_text(COMPLETION_IMPORTING_SOURCE)
        completion_empty_file.write_text(COMPLETION_EMPTY_SOURCE)
        completion_prefix_file.write_text(COMPLETION_PREFIX_SOURCE)
        completion_collision_file.write_text(COMPLETION_COLLISION_SOURCE)
        completion_namespace_file.write_text(COMPLETION_NAMESPACE_SOURCE)
        completion_extern_file.write_text(COMPLETION_EXTERN_SOURCE)
        completion_no_match_file.write_text(COMPLETION_NO_MATCH_SOURCE)
        link_file.write_text(LINK_SOURCE)
        link_geometry.write_text(LINK_IMPORTED_SOURCE)
        link_version.write_text(LINK_DEFAULT_SOURCE)
        link_several_file.write_text(LINK_SEVERAL_SOURCE)
        link_missing_file.write_text(LINK_MISSING_SOURCE)
        link_shared_file.write_text(LINK_SHARED_SOURCE)
        link_none_file.write_text(LINK_NONE_SOURCE)
        link_extensionless_file.write_text(LINK_EXTENSIONLESS_SOURCE)
        link_pkg.parent.mkdir(parents=True, exist_ok=True)
        link_pkg.write_text(LINK_INDEX_SOURCE)
        link_directory_file.write_text(LINK_DIRECTORY_SOURCE)
        link_single_file.write_text(LINK_SINGLE_SOURCE)
        implementation_file.write_text(IMPLEMENTATION_SOURCE)
        type_import_lib.write_text(TYPE_IMPORT_LIB_SOURCE)
        type_import_file.write_text(TYPE_IMPORT_SOURCE)
        type_file.write_text(TYPE_SOURCE)
        member_enum_file.write_text(MEMBER_ENUM_SOURCE)
        member_file.write_text(MEMBER_SOURCE)
        member_prefix_file.write_text(MEMBER_PREFIX_SOURCE)
        member_access_file.write_text(MEMBER_ACCESS_SOURCE)
        member_unknown_file.write_text(MEMBER_UNKNOWN_SOURCE)
        import_path_file.write_text(IMPORT_PATH_SOURCE)
        import_path_prefix_file.write_text(IMPORT_PATH_PREFIX_SOURCE)
        import_path_missing_file.write_text(IMPORT_PATH_MISSING_SOURCE)
        import_names_file.write_text(IMPORT_NAMES_SOURCE)
        import_names_prefix_file.write_text(IMPORT_NAMES_PREFIX_SOURCE)
        import_names_missing_file.write_text(IMPORT_NAMES_MISSING_SOURCE)
        semantic_file.write_text(SEMANTIC_SOURCE)
        import_names_lib.write_text(IMPORT_NAMES_LIB_SOURCE)
        import_path_lib.mkdir(parents=True, exist_ok=True)
        import_path_geometry.write_text(IMPORTED_SOURCE)
        import_path_colors.write_text('export const RED: number = 1;\n')
        workspace_symbols_lib.write_text(WORKSPACE_SYMBOLS_LIB_SOURCE)
        workspace_symbols_app.write_text(WORKSPACE_SYMBOLS_APP_SOURCE)

        client = Client(lsp)
        try:
            client.send(
                {
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "processId": os.getpid(),
                        "rootUri": root.as_uri(),
                        "capabilities": {
                            "workspace": {
                                "didChangeWatchedFiles": {
                                    "dynamicRegistration": True,
                                }
                            }
                        },
                        "initializationOptions": INITIALIZATION_OPTIONS,
                    },
                }
            )
            initialized = client.wait_for(lambda m: m.get("id") == 1)
            capabilities = initialized.get("result", {}).get("capabilities", {})
            semantic_token_types = (
                capabilities.get("semanticTokensProvider", {})
                .get("legend", {})
                .get("tokenTypes", [])
            )
            if not capabilities.get("documentFormattingProvider"):
                errors.append(
                    "initialize did not advertise documentFormattingProvider with "
                    "initializationOptions forwarded from lsp.tdm-lsp"
                )
            code_action_provider = capabilities.get("codeActionProvider")
            if not code_action_provider:
                errors.append("initialize did not advertise codeActionProvider")
            elif isinstance(code_action_provider, dict) and "quickfix" not in code_action_provider.get(
                "codeActionKinds", []
            ):
                errors.append(
                    "codeActionProvider does not offer the quickfix kind: "
                    f"{code_action_provider}"
                )
            if not capabilities.get("hoverProvider"):
                errors.append("initialize did not advertise hoverProvider")
            if not capabilities.get("definitionProvider"):
                errors.append("initialize did not advertise definitionProvider")
            if not capabilities.get("typeDefinitionProvider"):
                errors.append("initialize did not advertise typeDefinitionProvider")
            if not capabilities.get("implementationProvider"):
                errors.append("initialize did not advertise implementationProvider")
            if not capabilities.get("referencesProvider"):
                errors.append("initialize did not advertise referencesProvider")
            if not capabilities.get("documentSymbolProvider"):
                errors.append("initialize did not advertise documentSymbolProvider")
            if not capabilities.get("workspaceSymbolProvider"):
                errors.append("initialize did not advertise workspaceSymbolProvider")
            signature_help_provider = capabilities.get("signatureHelpProvider")
            if not signature_help_provider:
                errors.append("initialize did not advertise signatureHelpProvider")
            else:
                triggers = (
                    signature_help_provider.get("triggerCharacters", [])
                    if isinstance(signature_help_provider, dict)
                    else []
                )
                for trigger in ("(", ","):
                    if trigger not in triggers:
                        errors.append(
                            "signatureHelpProvider does not trigger on "
                            f"{trigger!r}: {signature_help_provider}"
                        )
            if not capabilities.get("inlayHintProvider"):
                errors.append("initialize did not advertise inlayHintProvider")
            rename_provider = capabilities.get("renameProvider")
            if not rename_provider:
                errors.append("initialize did not advertise renameProvider")
            elif isinstance(rename_provider, dict) and not rename_provider.get(
                "prepareProvider"
            ):
                errors.append(
                    "renameProvider does not offer prepareRename: "
                    f"{rename_provider}"
                )
            if not capabilities.get("documentHighlightProvider"):
                errors.append(
                    "initialize did not advertise documentHighlightProvider"
                )
            semantic_tokens_provider = capabilities.get("semanticTokensProvider")
            if not semantic_tokens_provider:
                errors.append("initialize did not advertise semanticTokensProvider")
            else:
                legend = semantic_tokens_provider.get("legend", {})
                token_types = legend.get("tokenTypes", [])
                token_modifiers = legend.get("tokenModifiers", [])
                for name in (
                    "namespace",
                    "class",
                    "enum",
                    "interface",
                    "type",
                    "function",
                    "property",
                    "parameter",
                    "variable",
                ):
                    if name not in token_types:
                        errors.append(
                            "semanticTokensProvider legend is missing "
                            f"{name}: {semantic_tokens_provider}"
                        )
                for name in ("declaration", "readonly"):
                    if name not in token_modifiers:
                        errors.append(
                            "semanticTokensProvider legend is missing the "
                            f"{name} modifier: {semantic_tokens_provider}"
                        )
                if semantic_tokens_provider.get("full") is not True:
                    errors.append(
                        "semanticTokensProvider does not answer a full "
                        f"request: {semantic_tokens_provider}"
                    )
            completion_provider = capabilities.get("completionProvider")
            if not completion_provider:
                errors.append("initialize did not advertise completionProvider")
            elif isinstance(completion_provider, dict) and "." not in completion_provider.get(
                "triggerCharacters", []
            ):
                errors.append(
                    "completionProvider does not trigger on a dot: "
                    f"{completion_provider}"
                )
            elif isinstance(completion_provider, dict) and "/" not in completion_provider.get(
                "triggerCharacters", []
            ):
                errors.append(
                    "completionProvider does not trigger on a slash: "
                    f"{completion_provider}"
                )
            document_link_provider = capabilities.get("documentLinkProvider")
            if not document_link_provider:
                errors.append("initialize did not advertise documentLinkProvider")
            elif isinstance(document_link_provider, dict) and document_link_provider.get(
                "resolveProvider"
            ):
                errors.append(
                    "documentLinkProvider advertises resolveProvider, which the "
                    f"server does not answer: {document_link_provider}"
                )
            client.send({"method": "initialized", "params": {}})
            registered = client.wait_for(
                lambda m: m.get("method") == "client/registerCapability"
            )
            registrations = registered.get("params", {}).get("registrations", [])
            watcher = None
            for registration in registrations:
                if registration.get("method") != "workspace/didChangeWatchedFiles":
                    continue
                options = registration.get("registerOptions", {})
                for entry in options.get("watchers", []):
                    if entry.get("globPattern") == "**/*.tdm":
                        watcher = entry
            if watcher is None:
                errors.append(
                    "initialize did not register a .tdm file watcher: "
                    f"{registered}"
                )
            client.send(
                {
                    "method": "workspace/didChangeConfiguration",
                    "params": {"settings": WORKSPACE_SETTINGS},
                }
            )

            broken_uri = broken.as_uri()
            diagnostics = open_document(client, broken_uri, BROKEN)
            if not any(
                diagnostic.get("severity") == 1 and "Expected ';'" in diagnostic.get("message", "")
                for diagnostic in diagnostics
            ):
                errors.append(f"broken.tdm did not publish the compiler error: {diagnostics}")

            unformatted_uri = unformatted.as_uri()
            diagnostics = open_document(client, unformatted_uri, UNFORMATTED)
            if not any(diagnostic.get("severity") == 2 for diagnostic in diagnostics):
                errors.append(f"unformatted.tdm did not publish the lint warning: {diagnostics}")

            formatted_reply = format_document(client, 2, unformatted_uri)
            edits = formatted_reply.get("result") or []
            if not edits or edits[0].get("newText") != FORMATTED:
                errors.append(f"formatting did not return the canonical layout: {edits}")

            saved_uri = saved.as_uri()
            open_document(client, saved_uri, SAVED_ON_DISK)
            client.send(
                {
                    "method": "textDocument/didChange",
                    "params": {
                        "textDocument": {"uri": saved_uri, "version": 2},
                        "contentChanges": [{"text": CHANGED_BUFFER}],
                    },
                }
            )
            client.send(
                {
                    "method": "textDocument/didSave",
                    "params": {"textDocument": {"uri": saved_uri}},
                }
            )
            saved_diagnostics = client.wait_for(
                lambda m: m.get("method") == "textDocument/publishDiagnostics"
                and m.get("params", {}).get("uri") == saved_uri
            )["params"]["diagnostics"]
            if not any(diagnostic.get("severity") == 2 for diagnostic in saved_diagnostics):
                errors.append(
                    "didSave did not refresh diagnostics for the file on disk: "
                    f"{saved_diagnostics}"
                )

            formatted_reply = format_document(client, 4, saved_uri)
            edits = formatted_reply.get("result") or []
            if not edits or edits[0].get("newText") != FORMATTED_CHANGED:
                errors.append(
                    "formatting after didSave did not format the buffer text from didChange "
                    f"(the disk copy is {SAVED_ON_DISK!r}): {edits}"
                )

            formatted_uri = formatted.as_uri()
            open_document(client, formatted_uri, FORMATTED)
            formatted_reply = format_document(client, 5, formatted_uri)
            if formatted_reply.get("result") is not None:
                errors.append(
                    "formatting an already-formatted buffer returned an edit: "
                    f"{formatted_reply.get('result')}"
                )

            unused_uri = unused.as_uri()
            unused_diagnostics = open_document(client, unused_uri, UNUSED_BINDING)
            unused_warning = next(
                (
                    diagnostic
                    for diagnostic in unused_diagnostics
                    if diagnostic.get("code") == "unused-binding"
                    and "'unused'" in diagnostic.get("message", "")
                ),
                None,
            )
            if unused_warning is None:
                errors.append(
                    "unused.tdm did not publish the unused-binding warning: "
                    f"{unused_diagnostics}"
                )
            else:
                refactor = code_actions(client, 6, unused_uri, unused_warning, only=["refactor"])
                if refactor.get("result"):
                    errors.append(
                        "a refactor-only request returned quick fixes: "
                        f"{refactor.get('result')}"
                    )
                reply = code_actions(client, 7, unused_uri, unused_warning)
                actions = reply.get("result") or []
                if len(actions) != 1:
                    errors.append(f"expected one quick fix for the unused binding: {actions}")
                else:
                    action = actions[0]
                    if action.get("title") != "Rename 'unused' to '_unused'":
                        errors.append(
                            f"unexpected unused-binding quick fix title: {action.get('title')}"
                        )
                    edits = action.get("edit", {}).get("changes", {}).get(unused_uri, [])
                    if len(edits) != 1 or edits[0].get("newText") != "_unused":
                        errors.append(f"unexpected unused-binding edit: {edits}")
                    else:
                        fixed = apply_edit(UNUSED_BINDING, edits[0])
                        if fixed != FIXED_UNUSED_BINDING:
                            errors.append(f"applying the unused-binding fix gave {fixed!r}")
                        unused.write_text(fixed)
                        client.send(
                            {
                                "method": "textDocument/didChange",
                                "params": {
                                    "textDocument": {"uri": unused_uri, "version": 2},
                                    "contentChanges": [{"text": fixed}],
                                },
                            }
                        )
                        client.send(
                            {
                                "method": "textDocument/didSave",
                                "params": {"textDocument": {"uri": unused_uri}},
                            }
                        )
                        cleared = client.wait_for(
                            lambda m: m.get("method") == "textDocument/publishDiagnostics"
                            and m.get("params", {}).get("uri") == unused_uri
                            and not any(
                                diagnostic.get("code") == "unused-binding"
                                for diagnostic in m.get("params", {}).get("diagnostics", [])
                            )
                        )
                        if cleared["params"]["diagnostics"]:
                            errors.append(
                                "diagnostics remained after the unused-binding fix: "
                                f"{cleared['params']['diagnostics']}"
                            )

            semicolon_uri = semicolon.as_uri()
            semicolon_diagnostics = open_document(client, semicolon_uri, MISSING_SEMICOLON)
            semicolon_error = next(
                (
                    diagnostic
                    for diagnostic in semicolon_diagnostics
                    if "Expected ';'" in diagnostic.get("message", "")
                ),
                None,
            )
            if semicolon_error is None:
                errors.append(
                    "semicolon.tdm did not publish the missing-semicolon error: "
                    f"{semicolon_diagnostics}"
                )
            else:
                reply = code_actions(client, 8, semicolon_uri, semicolon_error)
                actions = reply.get("result") or []
                if len(actions) != 1:
                    errors.append(f"expected one quick fix for the missing semicolon: {actions}")
                else:
                    action = actions[0]
                    if action.get("title") != "Insert ';' at the end of line 1":
                        errors.append(
                            f"unexpected semicolon quick fix title: {action.get('title')}"
                        )
                    edits = action.get("edit", {}).get("changes", {}).get(semicolon_uri, [])
                    if len(edits) != 1 or edits[0].get("newText") != ";":
                        errors.append(f"unexpected semicolon edit: {edits}")
                    else:
                        fixed = apply_edit(MISSING_SEMICOLON, edits[0])
                        if fixed != FIXED_MISSING_SEMICOLON:
                            errors.append(f"applying the semicolon fix gave {fixed!r}")
                        semicolon.write_text(fixed)
                        client.send(
                            {
                                "method": "textDocument/didChange",
                                "params": {
                                    "textDocument": {"uri": semicolon_uri, "version": 2},
                                    "contentChanges": [{"text": fixed}],
                                },
                            }
                        )
                        client.send(
                            {
                                "method": "textDocument/didSave",
                                "params": {"textDocument": {"uri": semicolon_uri}},
                            }
                        )
                        cleared = client.wait_for(
                            lambda m: m.get("method") == "textDocument/publishDiagnostics"
                            and m.get("params", {}).get("uri") == semicolon_uri
                            and not m.get("params", {}).get("diagnostics")
                        )
                        if cleared["params"]["diagnostics"]:
                            errors.append(
                                "diagnostics remained after the semicolon fix: "
                                f"{cleared['params']['diagnostics']}"
                            )

            hover_uri = hover_file.as_uri()
            open_document(client, hover_uri, HOVER_SOURCE)
            call_hover = hover(client, 9, hover_uri, 4, 15).get("result")
            if not call_hover or "fn add(a: number, b: number): number" not in call_hover.get(
                "contents", {}
            ).get("value", ""):
                errors.append(f"hover on the call did not show the signature: {call_hover}")
            parameter_hover = hover(client, 10, hover_uri, 1, 16).get("result")
            if not parameter_hover or "a: number" not in parameter_hover.get("contents", {}).get(
                "value", ""
            ):
                errors.append(f"hover on the parameter did not show its type: {parameter_hover}")
            unknown_hover = hover(client, 11, hover_uri, 5, 9).get("result")
            if unknown_hover is not None:
                errors.append(f"hover on an unknown name returned {unknown_hover}")
            call_definition = definition(client, 15, hover_uri, 4, 15).get("result")
            if (
                not call_definition
                or call_definition.get("uri") != hover_uri
                or call_definition.get("range", {}).get("start") != {"line": 0, "character": 3}
            ):
                errors.append(
                    f"definition on the call did not return the declaration: {call_definition}"
                )
            parameter_definition = definition(client, 16, hover_uri, 1, 16).get("result")
            if (
                not parameter_definition
                or parameter_definition.get("uri") != hover_uri
                or parameter_definition.get("range", {}).get("start")
                != {"line": 0, "character": 7}
            ):
                errors.append(
                    "definition on the parameter did not return the parameter: "
                    f"{parameter_definition}"
                )
            unknown_definition = definition(client, 17, hover_uri, 5, 9).get("result")
            if unknown_definition is not None:
                errors.append(f"definition on an unknown name returned {unknown_definition}")

            local_references = references(client, 20, hover_uri, 2, 9).get("result")
            if (
                not local_references
                or len(local_references) != 2
                or local_references[0].get("uri") != hover_uri
                or local_references[0].get("range", {}).get("start")
                != {"line": 1, "character": 8}
                or local_references[1].get("uri") != hover_uri
                or local_references[1].get("range", {}).get("start")
                != {"line": 2, "character": 9}
            ):
                errors.append(
                    "references on the local binding did not return the declaration and use: "
                    f"{local_references}"
                )
            local_uses = references(
                client, 21, hover_uri, 2, 9, include_declaration=False
            ).get("result")
            if (
                not local_uses
                or len(local_uses) != 1
                or local_uses[0].get("uri") != hover_uri
                or local_uses[0].get("range", {}).get("start") != {"line": 2, "character": 9}
            ):
                errors.append(
                    "references on the local binding without the declaration did not return "
                    f"only the use: {local_uses}"
                )

            parameter_references = references(client, 22, hover_uri, 1, 16).get("result")
            if (
                not parameter_references
                or len(parameter_references) != 2
                or parameter_references[0].get("uri") != hover_uri
                or parameter_references[0].get("range", {}).get("start")
                != {"line": 0, "character": 7}
                or parameter_references[1].get("uri") != hover_uri
                or parameter_references[1].get("range", {}).get("start")
                != {"line": 1, "character": 16}
            ):
                errors.append(
                    "references on the parameter did not return the declaration and use: "
                    f"{parameter_references}"
                )

            unknown_references = references(client, 23, hover_uri, 5, 9).get("result")
            if unknown_references is not None:
                errors.append(
                    f"references on an unknown name returned {unknown_references}"
                )

            importing_uri = importing.as_uri()
            open_document(client, importing_uri, IMPORTING_SOURCE)
            area_hover = hover(client, 12, importing_uri, 2, 9).get("result")
            area_value = (area_hover or {}).get("contents", {}).get("value", "")
            if "fn area(r: number): number" not in area_value or (
                "from `./lib/geometry.tdm`" not in area_value
            ):
                errors.append(f"hover on the imported function did not name its file: {area_hover}")
            pi_hover = hover(client, 13, importing_uri, 2, 18).get("result")
            if "const PI: number = 3.14159;" not in (pi_hover or {}).get("contents", {}).get(
                "value", ""
            ):
                errors.append(f"hover on the imported constant did not show it: {pi_hover}")
            version_hover = hover(client, 14, importing_uri, 3, 9).get("result")
            if "fn version(): string" not in (version_hover or {}).get("contents", {}).get(
                "value", ""
            ):
                errors.append(f"hover on the default import did not show it: {version_hover}")
            geometry_uri = geometry.as_uri()
            area_definition = definition(client, 18, importing_uri, 2, 9).get("result")
            if (
                not area_definition
                or area_definition.get("uri") != geometry_uri
                or area_definition.get("range", {}).get("start") != {"line": 1, "character": 10}
            ):
                errors.append(
                    "definition on the imported function did not reach its file: "
                    f"{area_definition}"
                )
            version_definition = definition(client, 19, importing_uri, 3, 9).get("result")
            if (
                not version_definition
                or version_definition.get("uri") != geometry_uri
                or version_definition.get("range", {}).get("start") != {"line": 2, "character": 18}
            ):
                errors.append(
                    "definition on the default import did not reach its file: "
                    f"{version_definition}"
                )

            area_references = references(client, 24, importing_uri, 2, 9).get("result")
            if (
                not area_references
                or len(area_references) != 3
                or area_references[0].get("uri") != importing_uri
                or area_references[0].get("range", {}).get("start")
                != {"line": 1, "character": 9}
                or area_references[1].get("uri") != importing_uri
                or area_references[1].get("range", {}).get("start")
                != {"line": 2, "character": 8}
                or area_references[2].get("uri") != geometry_uri
                or area_references[2].get("range", {}).get("start")
                != {"line": 1, "character": 10}
            ):
                errors.append(
                    "references on the imported function did not return the import, the use "
                    f"and the declaration: {area_references}"
                )
            area_uses = references(
                client, 25, importing_uri, 2, 9, include_declaration=False
            ).get("result")
            if (
                not area_uses
                or len(area_uses) != 2
                or area_uses[0].get("uri") != importing_uri
                or area_uses[0].get("range", {}).get("start")
                != {"line": 1, "character": 9}
                or area_uses[1].get("uri") != importing_uri
                or area_uses[1].get("range", {}).get("start")
                != {"line": 2, "character": 8}
            ):
                errors.append(
                    "references on the imported function without the declaration did not "
                    f"return the import and the use: {area_uses}"
                )
            pi_references = references(client, 26, importing_uri, 2, 18).get("result")
            if (
                not pi_references
                or len(pi_references) != 4
                or pi_references[0].get("uri") != importing_uri
                or pi_references[0].get("range", {}).get("start")
                != {"line": 1, "character": 15}
                or pi_references[1].get("uri") != importing_uri
                or pi_references[1].get("range", {}).get("start")
                != {"line": 2, "character": 18}
                or pi_references[2].get("uri") != geometry_uri
                or pi_references[2].get("range", {}).get("start")
                != {"line": 0, "character": 13}
                or pi_references[3].get("uri") != geometry_uri
                or pi_references[3].get("range", {}).get("start")
                != {"line": 1, "character": 43}
            ):
                errors.append(
                    "references on the imported constant did not return the import, the use, "
                    f"the declaration and the imported use: {pi_references}"
                )

            symbols_uri = symbols_file.as_uri()
            open_document(client, symbols_uri, SYMBOLS_SOURCE)
            symbols = document_symbols(client, 27, symbols_uri).get("result")
            if not symbols or len(symbols) != 8:
                errors.append(
                    f"document symbols did not list the eight top-level symbols: {symbols}"
                )
            else:
                by_name = {symbol.get("name"): symbol for symbol in symbols}
                for name, kind in (
                    ("add", 12),
                    ("Vec", 5),
                    ("Shape", 11),
                    ("Color", 10),
                    ("Point", 26),
                    ("puts", 12),
                    ("PI", 14),
                    ("count", 13),
                ):
                    symbol = by_name.get(name)
                    if symbol is None:
                        errors.append(
                            f"document symbols did not include {name}: {symbols}"
                        )
                    elif symbol.get("kind") != kind:
                        errors.append(
                            f"document symbol {name} has kind {symbol.get('kind')}, "
                            f"expected {kind}"
                        )

            ranges_uri = ranges_file.as_uri()
            open_document(client, ranges_uri, RANGES_SOURCE)
            range_symbols = document_symbols(client, 28, ranges_uri).get("result") or []
            range_by_name = {symbol.get("name"): symbol for symbol in range_symbols}
            add_symbol = range_by_name.get("add")
            if (
                not add_symbol
                or add_symbol.get("range", {}).get("start") != {"line": 0, "character": 0}
                or add_symbol.get("range", {}).get("end") != {"line": 2, "character": 1}
                or add_symbol.get("selectionRange", {}).get("start")
                != {"line": 0, "character": 3}
                or add_symbol.get("selectionRange", {}).get("end")
                != {"line": 0, "character": 6}
            ):
                errors.append(
                    f"document symbol add has the wrong ranges: {add_symbol}"
                )
            vec_symbol = range_by_name.get("Vec")
            if (
                not vec_symbol
                or vec_symbol.get("range", {}).get("start") != {"line": 3, "character": 0}
                or vec_symbol.get("range", {}).get("end") != {"line": 5, "character": 1}
                or vec_symbol.get("selectionRange", {}).get("start")
                != {"line": 3, "character": 6}
            ):
                errors.append(
                    f"document symbol Vec has the wrong ranges: {vec_symbol}"
                )
            pi_symbol = range_by_name.get("PI")
            if (
                not pi_symbol
                or pi_symbol.get("range", {}).get("start") != {"line": 6, "character": 6}
                or pi_symbol.get("selectionRange", {}).get("start")
                != {"line": 6, "character": 6}
            ):
                errors.append(
                    f"document symbol PI has the wrong ranges: {pi_symbol}"
                )

            parameters_uri = parameters_file.as_uri()
            open_document(client, parameters_uri, PARAMETERS_SOURCE)
            parameter_symbols = (
                document_symbols(client, 29, parameters_uri).get("result") or []
            )
            if len(parameter_symbols) != 1:
                errors.append(
                    "expected one top-level symbol for the parameters file: "
                    f"{parameter_symbols}"
                )
            else:
                add_children = parameter_symbols[0].get("children") or []
                if len(add_children) != 2:
                    errors.append(
                        f"expected two parameter children on add: {parameter_symbols[0]}"
                    )
                else:
                    first, second = add_children
                    if (
                        first.get("name") != "a"
                        or first.get("kind") != 13
                        or first.get("selectionRange", {}).get("start")
                        != {"line": 0, "character": 7}
                    ):
                        errors.append(f"unexpected first parameter child: {first}")
                    if (
                        second.get("name") != "b"
                        or second.get("selectionRange", {}).get("start")
                        != {"line": 0, "character": 18}
                    ):
                        errors.append(f"unexpected second parameter child: {second}")

            empty_uri = empty_file.as_uri()
            open_document(client, empty_uri, EMPTY_SOURCE)
            empty_symbols = document_symbols(client, 30, empty_uri).get("result")
            if empty_symbols != []:
                errors.append(
                    f"document symbols of an empty file returned {empty_symbols}"
                )
            missing_symbols = document_symbols(
                client, 31, (root / "missing.tdm").as_uri()
            ).get("result")
            if missing_symbols is not None:
                errors.append(
                    f"document symbols of a missing file returned {missing_symbols}"
                )

            signature_uri = signature_file.as_uri()
            open_document(client, signature_uri, SIGNATURE_SOURCE)
            first_signature = signature_help(client, 32, signature_uri, 3, 18).get(
                "result"
            )
            if (
                not first_signature
                or len(first_signature.get("signatures", [])) != 1
                or first_signature["signatures"][0].get("label")
                != "fn add(a: number, b: number): number"
                or [
                    parameter.get("label")
                    for parameter in first_signature["signatures"][0].get(
                        "parameters", []
                    )
                ]
                != ["a: number", "b: number"]
                or first_signature.get("activeSignature") != 0
                or first_signature.get("activeParameter") != 0
            ):
                errors.append(
                    "signature help on the first argument did not show the signature: "
                    f"{first_signature}"
                )
            second_signature = signature_help(client, 33, signature_uri, 3, 21).get(
                "result"
            )
            if not second_signature or second_signature.get("activeParameter") != 1:
                errors.append(
                    "signature help on the second argument did not advance the active "
                    f"parameter: {second_signature}"
                )

            nested_uri = nested_signature_file.as_uri()
            open_document(client, nested_uri, NESTED_SIGNATURE_SOURCE)
            inner_signature = signature_help(client, 34, nested_uri, 2, 29).get(
                "result"
            )
            if (
                not inner_signature
                or inner_signature["signatures"][0].get("label")
                != "fn inner(x: number, y: number): number"
                or inner_signature.get("activeParameter") != 1
            ):
                errors.append(
                    "signature help inside the nested call did not show the inner "
                    f"signature: {inner_signature}"
                )
            outer_signature = signature_help(client, 35, nested_uri, 2, 33).get(
                "result"
            )
            if (
                not outer_signature
                or outer_signature["signatures"][0].get("label")
                != "fn outer(a: number, b: number): number"
                or outer_signature.get("activeParameter") != 1
            ):
                errors.append(
                    "signature help after the nested call did not show the outer "
                    f"signature: {outer_signature}"
                )

            importing_signature_uri = importing_signature_file.as_uri()
            open_document(
                client, importing_signature_uri, IMPORTING_SIGNATURE_SOURCE
            )
            imported_signature = signature_help(
                client, 36, importing_signature_uri, 1, 16
            ).get("result")
            if (
                not imported_signature
                or imported_signature["signatures"][0].get("label")
                != "fn scale(value: number, factor: number): number"
                or [
                    parameter.get("label")
                    for parameter in imported_signature["signatures"][0].get(
                        "parameters", []
                    )
                ]
                != ["value: number", "factor: number"]
                or imported_signature.get("activeParameter") != 1
            ):
                errors.append(
                    "signature help on the imported function did not show its "
                    f"signature: {imported_signature}"
                )

            extern_signature_uri = extern_signature_file.as_uri()
            open_document(client, extern_signature_uri, EXTERN_SIGNATURE_SOURCE)
            extern_signature = signature_help(
                client, 37, extern_signature_uri, 2, 8
            ).get("result")
            if (
                not extern_signature
                or extern_signature["signatures"][0].get("label")
                != "extern fn puts(s: string): void"
                or [
                    parameter.get("label")
                    for parameter in extern_signature["signatures"][0].get(
                        "parameters", []
                    )
                ]
                != ["s: string"]
                or extern_signature.get("activeParameter") != 0
            ):
                errors.append(
                    "signature help on the extern function did not show its "
                    f"signature: {extern_signature}"
                )

            no_parameters_uri = no_parameters_signature_file.as_uri()
            open_document(
                client, no_parameters_uri, NO_PARAMETERS_SIGNATURE_SOURCE
            )
            no_parameters_signature = signature_help(
                client, 38, no_parameters_uri, 4, 8
            ).get("result")
            if (
                not no_parameters_signature
                or no_parameters_signature["signatures"][0].get("label")
                != "fn greet(): void"
                or no_parameters_signature["signatures"][0].get("parameters") != []
                or no_parameters_signature.get("activeParameter") != 0
            ):
                errors.append(
                    "signature help on the no-parameter function did not show its "
                    f"signature: {no_parameters_signature}"
                )

            outside_signature = signature_help(
                client, 39, signature_uri, 1, 14
            ).get("result")
            if outside_signature is not None:
                errors.append(
                    f"signature help outside a call returned {outside_signature}"
                )
            closed_signature = signature_help(
                client, 40, signature_uri, 1, 23
            ).get("result")
            if closed_signature is not None:
                errors.append(
                    "signature help after the call closed returned "
                    f"{closed_signature}"
                )
            unknown_callee_uri = unknown_callee_file.as_uri()
            open_document(
                client, unknown_callee_uri, UNKNOWN_CALLEE_SIGNATURE_SOURCE
            )
            unknown_callee_signature = signature_help(
                client, 41, unknown_callee_uri, 1, 10
            ).get("result")
            if unknown_callee_signature is not None:
                errors.append(
                    "signature help on an unknown callee returned "
                    f"{unknown_callee_signature}"
                )
            non_function_uri = non_function_file.as_uri()
            open_document(client, non_function_uri, NON_FUNCTION_SIGNATURE_SOURCE)
            non_function_signature = signature_help(
                client, 42, non_function_uri, 2, 8
            ).get("result")
            if non_function_signature is not None:
                errors.append(
                    "signature help on a non-function callee returned "
                    f"{non_function_signature}"
                )

            inlay_uri = inlay_file.as_uri()
            open_document(client, inlay_uri, INLAY_SOURCE)
            local_hints = inlay_hints(client, 43, inlay_uri, FULL_RANGE).get(
                "result"
            )
            if (
                not local_hints
                or len(local_hints) != 2
                or local_hints[0].get("position") != {"line": 1, "character": 18}
                or local_hints[0].get("label") != "a:"
                or local_hints[0].get("kind") != 2
                or local_hints[1].get("position") != {"line": 1, "character": 21}
                or local_hints[1].get("label") != "b:"
                or local_hints[1].get("kind") != 2
            ):
                errors.append(
                    "inlay hints on the local call did not show the parameter names: "
                    f"{local_hints}"
                )

            same_name_uri = inlay_same_name_file.as_uri()
            open_document(client, same_name_uri, INLAY_SAME_NAME_SOURCE)
            same_name_hints = inlay_hints(
                client, 44, same_name_uri, FULL_RANGE
            ).get("result")
            if (
                not same_name_hints
                or len(same_name_hints) != 1
                or same_name_hints[0].get("position")
                != {"line": 2, "character": 21}
                or same_name_hints[0].get("label") != "b:"
            ):
                errors.append(
                    "inlay hints did not skip the argument that is already the "
                    f"parameter name: {same_name_hints}"
                )

            nested_inlay_uri = inlay_nested_file.as_uri()
            open_document(client, nested_inlay_uri, INLAY_NESTED_SOURCE)
            nested_hints = inlay_hints(
                client, 45, nested_inlay_uri, FULL_RANGE
            ).get("result")
            expected_nested = [
                ({"line": 2, "character": 20}, "a:"),
                ({"line": 2, "character": 26}, "x:"),
                ({"line": 2, "character": 29}, "y:"),
                ({"line": 2, "character": 33}, "b:"),
            ]
            if not nested_hints or [
                (hint.get("position"), hint.get("label")) for hint in nested_hints
            ] != expected_nested:
                errors.append(
                    "inlay hints on the nested calls did not show the parameter names: "
                    f"{nested_hints}"
                )

            inlay_importing_uri = inlay_importing_file.as_uri()
            open_document(
                client, inlay_importing_uri, INLAY_IMPORTING_SOURCE
            )
            imported_hints = inlay_hints(
                client, 46, inlay_importing_uri, FULL_RANGE
            ).get("result")
            expected_imported = [
                ({"line": 1, "character": 13}, "r:"),
                ({"line": 1, "character": 16}, "scale:"),
            ]
            if not imported_hints or [
                (hint.get("position"), hint.get("label")) for hint in imported_hints
            ] != expected_imported:
                errors.append(
                    "inlay hints on the imported function did not show the parameter "
                    f"names: {imported_hints}"
                )

            inlay_extern_uri = inlay_extern_file.as_uri()
            open_document(client, inlay_extern_uri, INLAY_EXTERN_SOURCE)
            extern_hints = inlay_hints(
                client, 47, inlay_extern_uri, FULL_RANGE
            ).get("result")
            if (
                not extern_hints
                or len(extern_hints) != 1
                or extern_hints[0].get("position") != {"line": 2, "character": 7}
                or extern_hints[0].get("label") != "s:"
            ):
                errors.append(
                    "inlay hints on the extern function did not show the parameter "
                    f"name: {extern_hints}"
                )

            inlay_declaration_uri = inlay_declaration_file.as_uri()
            open_document(
                client, inlay_declaration_uri, INLAY_DECLARATION_SOURCE
            )
            declaration_hints = inlay_hints(
                client, 48, inlay_declaration_uri, FULL_RANGE
            ).get("result")
            if declaration_hints != []:
                errors.append(
                    "inlay hints on a function declaration returned "
                    f"{declaration_hints}"
                )
            inlay_unknown_uri = inlay_unknown_file.as_uri()
            open_document(client, inlay_unknown_uri, INLAY_UNKNOWN_SOURCE)
            unknown_hints = inlay_hints(
                client, 49, inlay_unknown_uri, FULL_RANGE
            ).get("result")
            if unknown_hints != []:
                errors.append(
                    f"inlay hints on an unknown callee returned {unknown_hints}"
                )
            inlay_non_function_uri = inlay_non_function_file.as_uri()
            open_document(
                client, inlay_non_function_uri, INLAY_NON_FUNCTION_SOURCE
            )
            non_function_hints = inlay_hints(
                client, 50, inlay_non_function_uri, FULL_RANGE
            ).get("result")
            if non_function_hints != []:
                errors.append(
                    "inlay hints on a non-function callee returned "
                    f"{non_function_hints}"
                )

            range_hints = inlay_hints(
                client,
                51,
                inlay_uri,
                {
                    "start": {"line": 1, "character": 20},
                    "end": {"line": 1, "character": 23},
                },
            ).get("result")
            if (
                not range_hints
                or len(range_hints) != 1
                or range_hints[0].get("position") != {"line": 1, "character": 21}
                or range_hints[0].get("label") != "b:"
            ):
                errors.append(
                    "inlay hints were not filtered to the requested range: "
                    f"{range_hints}"
                )

            rename_uri = rename_file.as_uri()
            open_document(client, rename_uri, RENAME_SOURCE)
            prepared = prepare_rename(client, 52, rename_uri, 1, 6).get("result")
            if (
                not prepared
                or prepared.get("placeholder") != "value"
                or prepared.get("range", {}).get("start")
                != {"line": 1, "character": 6}
                or prepared.get("range", {}).get("end")
                != {"line": 1, "character": 11}
            ):
                errors.append(
                    "prepareRename on the local binding did not return its range and "
                    f"placeholder: {prepared}"
                )
            rename_unknown_uri = rename_unknown_file.as_uri()
            open_document(client, rename_unknown_uri, RENAME_UNKNOWN_SOURCE)
            unknown_prepared = prepare_rename(
                client, 53, rename_unknown_uri, 0, 26
            ).get("result")
            if unknown_prepared is not None:
                errors.append(
                    f"prepareRename on an unknown name returned {unknown_prepared}"
                )

            local_rename = rename(client, 54, rename_uri, 1, 6, "total").get(
                "result"
            )
            local_edits = (local_rename or {}).get("changes", {}).get(
                rename_uri, []
            )
            if [
                (
                    edit.get("range", {}).get("start"),
                    edit.get("range", {}).get("end"),
                    edit.get("newText"),
                )
                for edit in local_edits
            ] != [
                (
                    {"line": 1, "character": 6},
                    {"line": 1, "character": 11},
                    "total",
                ),
                (
                    {"line": 2, "character": 8},
                    {"line": 2, "character": 13},
                    "total",
                ),
            ]:
                errors.append(
                    "rename on the local binding did not return the declaration and "
                    f"use edits: {local_rename}"
                )

            rename_parameter_uri = rename_parameter_file.as_uri()
            open_document(
                client, rename_parameter_uri, RENAME_PARAMETER_SOURCE
            )
            parameter_rename = rename(
                client, 55, rename_parameter_uri, 1, 9, "left"
            ).get("result")
            parameter_edits = (parameter_rename or {}).get("changes", {}).get(
                rename_parameter_uri, []
            )
            if [
                (
                    edit.get("range", {}).get("start"),
                    edit.get("range", {}).get("end"),
                    edit.get("newText"),
                )
                for edit in parameter_edits
            ] != [
                (
                    {"line": 0, "character": 7},
                    {"line": 0, "character": 8},
                    "left",
                ),
                (
                    {"line": 1, "character": 9},
                    {"line": 1, "character": 10},
                    "left",
                ),
            ]:
                errors.append(
                    "rename on the parameter did not return the declaration and use "
                    f"edits: {parameter_rename}"
                )

            rename_importing_uri = rename_importing_file.as_uri()
            rename_geometry_uri = rename_geometry.as_uri()
            open_document(
                client, rename_importing_uri, RENAME_IMPORTING_SOURCE
            )
            imported_rename = rename(
                client, 56, rename_importing_uri, 1, 8, "surface"
            ).get("result")
            imported_changes = (imported_rename or {}).get("changes", {})
            imported_app_edits = imported_changes.get(rename_importing_uri, [])
            imported_lib_edits = imported_changes.get(rename_geometry_uri, [])
            if [
                (
                    edit.get("range", {}).get("start"),
                    edit.get("range", {}).get("end"),
                    edit.get("newText"),
                )
                for edit in imported_app_edits
            ] != [
                (
                    {"line": 0, "character": 9},
                    {"line": 0, "character": 13},
                    "surface",
                ),
                (
                    {"line": 1, "character": 8},
                    {"line": 1, "character": 12},
                    "surface",
                ),
            ] or [
                (
                    edit.get("range", {}).get("start"),
                    edit.get("range", {}).get("end"),
                    edit.get("newText"),
                )
                for edit in imported_lib_edits
            ] != [
                (
                    {"line": 0, "character": 10},
                    {"line": 0, "character": 14},
                    "surface",
                ),
            ]:
                errors.append(
                    "rename on the imported function did not return the import, the "
                    f"use and the declaration edits: {imported_rename}"
                )

            rename_alias_uri = rename_alias_file.as_uri()
            open_document(client, rename_alias_uri, RENAME_ALIAS_SOURCE)
            alias_rename = rename(
                client, 57, rename_alias_uri, 1, 8, "form"
            ).get("result")
            alias_changes = (alias_rename or {}).get("changes", {})
            alias_edits = alias_changes.get(rename_alias_uri, [])
            if [
                (
                    edit.get("range", {}).get("start"),
                    edit.get("range", {}).get("end"),
                    edit.get("newText"),
                )
                for edit in alias_edits
            ] != [
                (
                    {"line": 0, "character": 17},
                    {"line": 0, "character": 22},
                    "form",
                ),
                (
                    {"line": 1, "character": 8},
                    {"line": 1, "character": 13},
                    "form",
                ),
            ] or alias_changes.get(rename_geometry_uri) is not None:
                errors.append(
                    "rename on the imported alias did not stay in the current file: "
                    f"{alias_rename}"
                )

            rename_default_uri = rename_default_file.as_uri()
            rename_version_uri = rename_version.as_uri()
            open_document(client, rename_default_uri, RENAME_DEFAULT_IMPORT_SOURCE)
            default_rename = rename(
                client, 58, rename_default_uri, 1, 8, "release"
            ).get("result")
            default_changes = (default_rename or {}).get("changes", {})
            default_edits = default_changes.get(rename_default_uri, [])
            if [
                (
                    edit.get("range", {}).get("start"),
                    edit.get("range", {}).get("end"),
                    edit.get("newText"),
                )
                for edit in default_edits
            ] != [
                (
                    {"line": 0, "character": 7},
                    {"line": 0, "character": 14},
                    "release",
                ),
                (
                    {"line": 1, "character": 8},
                    {"line": 1, "character": 15},
                    "release",
                ),
            ] or default_changes.get(rename_version_uri) is not None:
                errors.append(
                    "rename on the default import did not stay in the current file: "
                    f"{default_rename}"
                )

            rename_invalid_uri = rename_invalid_file.as_uri()
            open_document(client, rename_invalid_uri, RENAME_INVALID_SOURCE)
            invalid_rename = rename(
                client, 59, rename_invalid_uri, 0, 6, "1bad"
            ).get("result")
            if invalid_rename is not None:
                errors.append(
                    f"rename with an invalid new name returned {invalid_rename}"
                )
            rename_unknown_name_uri = rename_unknown_name_file.as_uri()
            open_document(
                client, rename_unknown_name_uri, RENAME_UNKNOWN_NAME_SOURCE
            )
            unknown_rename = rename(
                client, 60, rename_unknown_name_uri, 0, 8, "renamed"
            ).get("result")
            if unknown_rename is not None:
                errors.append(
                    f"rename on an unknown name returned {unknown_rename}"
                )

            highlight_uri = highlight_file.as_uri()
            open_document(client, highlight_uri, HIGHLIGHT_SOURCE)
            local_highlights = document_highlights(
                client, 61, highlight_uri, 1, 6
            ).get("result")
            if [
                (
                    item.get("range", {}).get("start"),
                    item.get("range", {}).get("end"),
                    item.get("kind"),
                )
                for item in (local_highlights or [])
            ] != [
                (
                    {"line": 1, "character": 6},
                    {"line": 1, "character": 11},
                    3,
                ),
                (
                    {"line": 2, "character": 8},
                    {"line": 2, "character": 13},
                    2,
                ),
            ]:
                errors.append(
                    "document highlights on the local binding did not mark the "
                    f"declaration as a write and the use as a read: {local_highlights}"
                )

            highlight_parameter_uri = highlight_parameter_file.as_uri()
            open_document(
                client, highlight_parameter_uri, HIGHLIGHT_PARAMETER_SOURCE
            )
            parameter_highlights = document_highlights(
                client, 62, highlight_parameter_uri, 1, 9
            ).get("result")
            if [
                (
                    item.get("range", {}).get("start"),
                    item.get("range", {}).get("end"),
                    item.get("kind"),
                )
                for item in (parameter_highlights or [])
            ] != [
                (
                    {"line": 0, "character": 7},
                    {"line": 0, "character": 8},
                    3,
                ),
                (
                    {"line": 1, "character": 9},
                    {"line": 1, "character": 10},
                    2,
                ),
            ]:
                errors.append(
                    "document highlights on the parameter did not mark the "
                    f"declaration as a write and the use as a read: {parameter_highlights}"
                )

            highlight_importing_uri = highlight_importing_file.as_uri()
            open_document(
                client, highlight_importing_uri, HIGHLIGHT_IMPORTING_SOURCE
            )
            imported_highlights = document_highlights(
                client, 63, highlight_importing_uri, 1, 8
            ).get("result")
            if [
                (
                    item.get("range", {}).get("start"),
                    item.get("range", {}).get("end"),
                    item.get("kind"),
                )
                for item in (imported_highlights or [])
            ] != [
                (
                    {"line": 0, "character": 9},
                    {"line": 0, "character": 13},
                    3,
                ),
                (
                    {"line": 1, "character": 8},
                    {"line": 1, "character": 12},
                    2,
                ),
            ]:
                errors.append(
                    "document highlights on the imported function did not mark the "
                    f"import as a write and the use as a read: {imported_highlights}"
                )

            highlight_alias_uri = highlight_alias_file.as_uri()
            open_document(client, highlight_alias_uri, HIGHLIGHT_ALIAS_SOURCE)
            alias_highlights = document_highlights(
                client, 64, highlight_alias_uri, 1, 8
            ).get("result")
            if [
                (
                    item.get("range", {}).get("start"),
                    item.get("range", {}).get("end"),
                    item.get("kind"),
                )
                for item in (alias_highlights or [])
            ] != [
                (
                    {"line": 0, "character": 17},
                    {"line": 0, "character": 22},
                    3,
                ),
                (
                    {"line": 1, "character": 8},
                    {"line": 1, "character": 13},
                    2,
                ),
            ]:
                errors.append(
                    "document highlights on the alias did not mark the alias as a "
                    f"write and the use as a read: {alias_highlights}"
                )

            highlight_use_uri = highlight_use_file.as_uri()
            open_document(client, highlight_use_uri, HIGHLIGHT_USE_SOURCE)
            use_highlights = document_highlights(
                client, 65, highlight_use_uri, 1, 8
            ).get("result")
            if [
                (
                    item.get("range", {}).get("start"),
                    item.get("range", {}).get("end"),
                    item.get("kind"),
                )
                for item in (use_highlights or [])
            ] != [
                (
                    {"line": 0, "character": 6},
                    {"line": 0, "character": 11},
                    3,
                ),
                (
                    {"line": 1, "character": 8},
                    {"line": 1, "character": 13},
                    2,
                ),
            ]:
                errors.append(
                    "document highlights from a use did not include the declaration "
                    f"as a write: {use_highlights}"
                )

            highlight_declaration_uri = highlight_declaration_file.as_uri()
            open_document(
                client, highlight_declaration_uri, HIGHLIGHT_DECLARATION_SOURCE
            )
            declaration_highlights = document_highlights(
                client, 66, highlight_declaration_uri, 0, 3
            ).get("result")
            if [
                (
                    item.get("range", {}).get("start"),
                    item.get("range", {}).get("end"),
                    item.get("kind"),
                )
                for item in (declaration_highlights or [])
            ] != [
                (
                    {"line": 0, "character": 3},
                    {"line": 0, "character": 6},
                    3,
                ),
                (
                    {"line": 1, "character": 14},
                    {"line": 1, "character": 17},
                    2,
                ),
            ]:
                errors.append(
                    "document highlights on the function declaration did not mark "
                    f"the declaration as a write and the call as a read: {declaration_highlights}"
                )

            highlight_unknown_uri = highlight_unknown_file.as_uri()
            open_document(
                client, highlight_unknown_uri, HIGHLIGHT_UNKNOWN_SOURCE
            )
            unknown_highlights = document_highlights(
                client, 67, highlight_unknown_uri, 0, 8
            ).get("result")
            if unknown_highlights is not None:
                errors.append(
                    "document highlights on an unknown name returned "
                    f"{unknown_highlights}"
                )
            highlight_namespace_uri = highlight_namespace_file.as_uri()
            open_document(
                client, highlight_namespace_uri, HIGHLIGHT_NAMESPACE_SOURCE
            )
            namespace_highlights = document_highlights(
                client, 68, highlight_namespace_uri, 1, 8
            ).get("result")
            if namespace_highlights is not None:
                errors.append(
                    "document highlights on a namespace import returned "
                    f"{namespace_highlights}"
                )

            completion_uri = completion_file.as_uri()
            open_document(client, completion_uri, COMPLETION_SOURCE)
            declarations_completion = completion(
                client, 69, completion_uri, 0, 39
            ).get("result")
            if not isinstance(declarations_completion, dict):
                errors.append(
                    "completion in the current file returned "
                    f"{declarations_completion}"
                )
            else:
                if declarations_completion.get("isIncomplete") is not False:
                    errors.append(
                        "completion in the current file is incomplete: "
                        f"{declarations_completion}"
                    )
                items = declarations_completion.get("items", [])
                add_item = completion_item(items, "add")
                if (
                    add_item is None
                    or add_item.get("kind") != 3
                    or "fn add" not in add_item.get("detail", "")
                ):
                    errors.append(
                        "completion did not offer the function with its "
                        f"signature: {add_item}"
                    )
                value_item = completion_item(items, "value")
                if value_item is None or value_item.get("kind") != 21:
                    errors.append(
                        "completion did not offer the constant with its kind: "
                        f"{value_item}"
                    )
                for parameter in ("a", "b"):
                    parameter_item = completion_item(items, parameter)
                    if (
                        parameter_item is None
                        or parameter_item.get("kind") != 6
                        or parameter_item.get("detail") != f"{parameter}: number"
                    ):
                        errors.append(
                            "completion did not offer the parameter "
                            f"{parameter}: {parameter_item}"
                        )

            completion_importing_uri = completion_importing_file.as_uri()
            open_document(
                client, completion_importing_uri, COMPLETION_IMPORTING_SOURCE
            )
            imported_completion = completion(
                client, 70, completion_importing_uri, 2, 0
            ).get("result")
            if not isinstance(imported_completion, dict):
                errors.append(
                    f"completion with imports returned {imported_completion}"
                )
            else:
                items = imported_completion.get("items", [])
                shape_item = completion_item(items, "shape")
                if (
                    shape_item is None
                    or shape_item.get("kind") != 3
                    or shape_item.get("detail")
                    != "from ./lib/completion_geometry.tdm"
                ):
                    errors.append(
                        "completion did not offer the imported alias with its "
                        f"source: {shape_item}"
                    )
                version_item = completion_item(items, "version")
                if (
                    version_item is None
                    or version_item.get("kind") != 3
                    or version_item.get("detail")
                    != "from ./lib/completion_version.tdm"
                ):
                    errors.append(
                        "completion did not offer the default import with its "
                        f"source: {version_item}"
                    )
                if completion_item(items, "area") is not None:
                    errors.append(
                        "completion offered the imported name instead of the "
                        f"local alias: {completion_item(items, 'area')}"
                    )

            completion_empty_uri = completion_empty_file.as_uri()
            open_document(client, completion_empty_uri, COMPLETION_EMPTY_SOURCE)
            keyword_completion = completion(
                client, 71, completion_empty_uri, 0, 0
            ).get("result")
            if not isinstance(keyword_completion, dict):
                errors.append(
                    f"completion in an empty file returned {keyword_completion}"
                )
            else:
                items = keyword_completion.get("items", [])
                for keyword in ("fn", "const", "return"):
                    keyword_item = completion_item(items, keyword)
                    if (
                        keyword_item is None
                        or keyword_item.get("kind") != 14
                        or keyword_item.get("detail") != "keyword"
                    ):
                        errors.append(
                            f"completion did not offer the keyword {keyword}: "
                            f"{keyword_item}"
                        )

            completion_prefix_uri = completion_prefix_file.as_uri()
            open_document(
                client, completion_prefix_uri, COMPLETION_PREFIX_SOURCE
            )
            prefix_completion = completion(
                client, 72, completion_prefix_uri, 0, 8
            ).get("result")
            if not isinstance(prefix_completion, dict):
                errors.append(
                    f"completion with a prefix returned {prefix_completion}"
                )
            else:
                items = prefix_completion.get("items", [])
                if [item.get("label") for item in items] != ["value"]:
                    errors.append(
                        "completion did not filter by the prefix before the "
                        f"cursor: {items}"
                    )

            completion_collision_uri = completion_collision_file.as_uri()
            open_document(
                client, completion_collision_uri, COMPLETION_COLLISION_SOURCE
            )
            collision_completion = completion(
                client, 73, completion_collision_uri, 0, 20
            ).get("result")
            if not isinstance(collision_completion, dict):
                errors.append(
                    f"completion with a name collision returned {collision_completion}"
                )
            else:
                matches = [
                    item
                    for item in collision_completion.get("items", [])
                    if item.get("label") == "value"
                ]
                if (
                    len(matches) != 1
                    or matches[0].get("kind") != 6
                    or matches[0].get("detail") != "value: number"
                ):
                    errors.append(
                        "completion did not prefer the scoped declaration on a "
                        f"name collision: {matches}"
                    )

            completion_namespace_uri = completion_namespace_file.as_uri()
            open_document(
                client, completion_namespace_uri, COMPLETION_NAMESPACE_SOURCE
            )
            namespace_completion = completion(
                client, 74, completion_namespace_uri, 1, 0
            ).get("result")
            if not isinstance(namespace_completion, dict):
                errors.append(
                    f"completion with a namespace import returned {namespace_completion}"
                )
            else:
                geo_item = completion_item(
                    namespace_completion.get("items", []), "geo"
                )
                if (
                    geo_item is None
                    or geo_item.get("kind") != 9
                    or geo_item.get("detail") != "from ./lib/completion_geometry.tdm"
                ):
                    errors.append(
                        "completion did not offer the namespace import as a "
                        f"module with its source: {geo_item}"
                    )

            completion_extern_uri = completion_extern_file.as_uri()
            open_document(
                client, completion_extern_uri, COMPLETION_EXTERN_SOURCE
            )
            extern_completion = completion(
                client, 75, completion_extern_uri, 0, 0
            ).get("result")
            if not isinstance(extern_completion, dict):
                errors.append(
                    f"completion with an extern function returned {extern_completion}"
                )
            else:
                puts_item = completion_item(
                    extern_completion.get("items", []), "puts"
                )
                if (
                    puts_item is None
                    or puts_item.get("kind") != 3
                    or "extern fn puts" not in puts_item.get("detail", "")
                ):
                    errors.append(
                        "completion did not offer the extern function with its "
                        f"signature: {puts_item}"
                    )

            completion_missing_uri = (root / "completion_missing.tdm").as_uri()
            missing_completion = completion(
                client, 76, completion_missing_uri, 0, 0
            ).get("result")
            if missing_completion is not None:
                errors.append(
                    f"completion in a missing file returned {missing_completion}"
                )

            completion_no_match_uri = completion_no_match_file.as_uri()
            open_document(
                client, completion_no_match_uri, COMPLETION_NO_MATCH_SOURCE
            )
            no_match_completion = completion(
                client, 77, completion_no_match_uri, 0, 22
            ).get("result")
            if (
                not isinstance(no_match_completion, dict)
                or no_match_completion.get("items") != []
            ):
                errors.append(
                    "completion with no matching prefix did not return an empty "
                    f"list: {no_match_completion}"
                )

            link_uri = link_file.as_uri()
            open_document(client, link_uri, LINK_SOURCE)
            named_links = document_links(client, 78, link_uri).get("result")
            if not isinstance(named_links, list) or len(named_links) != 1:
                errors.append(
                    f"document links on a named import returned {named_links}"
                )
            else:
                link = named_links[0]
                if (
                    link.get("range", {}).get("start") != {"line": 0, "character": 21}
                    or link.get("range", {}).get("end") != {"line": 0, "character": 46}
                    or link.get("target") != link_geometry.as_uri()
                    or "./lib/link_geometry.tdm" not in link.get("tooltip", "")
                ):
                    errors.append(
                        "document links on a named import did not link the source "
                        f"string to the imported file: {link}"
                    )

            link_several_uri = link_several_file.as_uri()
            open_document(client, link_several_uri, LINK_SEVERAL_SOURCE)
            several_links = document_links(client, 79, link_several_uri).get("result")
            expected_several = [
                (0, 21, 46, link_geometry.as_uri()),
                (1, 20, 44, link_version.as_uri()),
                (2, 21, 46, link_geometry.as_uri()),
            ]
            if not isinstance(several_links, list) or [
                (
                    link.get("range", {}).get("start", {}).get("line"),
                    link.get("range", {}).get("start", {}).get("character"),
                    link.get("range", {}).get("end", {}).get("character"),
                    link.get("target"),
                )
                for link in several_links
            ] != expected_several:
                errors.append(
                    "document links did not link every import statement in order: "
                    f"{several_links}"
                )

            link_missing_uri = link_missing_file.as_uri()
            open_document(client, link_missing_uri, LINK_MISSING_SOURCE)
            missing_links = document_links(client, 80, link_missing_uri).get("result")
            if not isinstance(missing_links, list) or len(missing_links) != 1:
                errors.append(
                    f"document links on a missing import returned {missing_links}"
                )
            else:
                link = missing_links[0]
                if (
                    link.get("range", {}).get("start") != {"line": 0, "character": 18}
                    or link.get("range", {}).get("end") != {"line": 0, "character": 33}
                    or "target" in link
                    or "./missing.tdm" not in link.get("tooltip", "")
                ):
                    errors.append(
                        "document links on a missing import did not keep the range "
                        f"and tooltip without a target: {link}"
                    )

            link_shared_uri = link_shared_file.as_uri()
            open_document(client, link_shared_uri, LINK_SHARED_SOURCE)
            shared_links = document_links(client, 81, link_shared_uri).get("result")
            if not isinstance(shared_links, list) or len(shared_links) != 1:
                errors.append(
                    "document links did not share one link for several names "
                    f"imported from one statement: {shared_links}"
                )
            elif shared_links[0].get("target") != link_geometry.as_uri():
                errors.append(
                    "the shared document link did not target the imported file: "
                    f"{shared_links[0]}"
                )

            link_none_uri = link_none_file.as_uri()
            open_document(client, link_none_uri, LINK_NONE_SOURCE)
            none_links = document_links(client, 82, link_none_uri).get("result")
            if none_links != []:
                errors.append(
                    f"document links in a file with no imports returned {none_links}"
                )
            link_absent_uri = (root / "link_absent.tdm").as_uri()
            absent_links = document_links(client, 83, link_absent_uri).get("result")
            if absent_links is not None:
                errors.append(
                    f"document links in a missing file returned {absent_links}"
                )

            link_extensionless_uri = link_extensionless_file.as_uri()
            open_document(
                client, link_extensionless_uri, LINK_EXTENSIONLESS_SOURCE
            )
            extensionless_links = document_links(
                client, 84, link_extensionless_uri
            ).get("result")
            if (
                not isinstance(extensionless_links, list)
                or len(extensionless_links) != 1
            ):
                errors.append(
                    "document links on an extensionless import returned "
                    f"{extensionless_links}"
                )
            else:
                link = extensionless_links[0]
                if (
                    link.get("range", {}).get("start") != {"line": 0, "character": 21}
                    or link.get("range", {}).get("end") != {"line": 0, "character": 42}
                    or link.get("target") != link_geometry.as_uri()
                ):
                    errors.append(
                        "document links did not resolve an extensionless import to "
                        f"the .tdm file: {link}"
                    )

            link_directory_uri = link_directory_file.as_uri()
            open_document(client, link_directory_uri, LINK_DIRECTORY_SOURCE)
            directory_links = document_links(
                client, 85, link_directory_uri
            ).get("result")
            if not isinstance(directory_links, list) or len(directory_links) != 1:
                errors.append(
                    "document links on a directory import returned "
                    f"{directory_links}"
                )
            else:
                link = directory_links[0]
                if (
                    link.get("range", {}).get("start") != {"line": 0, "character": 21}
                    or link.get("range", {}).get("end") != {"line": 0, "character": 37}
                    or link.get("target") != link_pkg.as_uri()
                ):
                    errors.append(
                        "document links did not resolve a directory import to its "
                        f"index.tdm: {link}"
                    )

            link_single_uri = link_single_file.as_uri()
            open_document(client, link_single_uri, LINK_SINGLE_SOURCE)
            single_links = document_links(client, 86, link_single_uri).get("result")
            if not isinstance(single_links, list) or len(single_links) != 1:
                errors.append(
                    "document links on a single-quoted import returned "
                    f"{single_links}"
                )
            else:
                link = single_links[0]
                if (
                    link.get("range", {}).get("start") != {"line": 0, "character": 21}
                    or link.get("range", {}).get("end") != {"line": 0, "character": 46}
                    or link.get("target") != link_geometry.as_uri()
                ):
                    errors.append(
                        "document links did not link a single-quoted import: "
                        f"{link}"
                    )

            ws_app_uri = workspace_symbols_app.as_uri()
            open_document(client, ws_app_uri, WORKSPACE_SYMBOLS_APP_SOURCE)
            all_symbols = workspace_symbols(client, 87, "").get("result")
            if not isinstance(all_symbols, list):
                errors.append(f"workspace/symbol returned {all_symbols}")
            else:
                by_name = {symbol.get("name"): symbol for symbol in all_symbols}
                for name, kind, uri in (
                    ("perimeter", 12, workspace_symbols_lib.as_uri()),
                    ("SCALE", 14, workspace_symbols_lib.as_uri()),
                    ("run", 12, ws_app_uri),
                    ("Widget", 5, ws_app_uri),
                ):
                    symbol = by_name.get(name)
                    if symbol is None:
                        errors.append(
                            f"workspace/symbol did not list {name}: {all_symbols}"
                        )
                    elif (
                        symbol.get("kind") != kind
                        or symbol.get("location", {}).get("uri") != uri
                    ):
                        errors.append(f"workspace/symbol listed {name} as {symbol}")
                if "local" in by_name:
                    errors.append(
                        "workspace/symbol listed a declaration inside a function: "
                        f"{by_name['local']}"
                    )

            filtered_symbols = workspace_symbols(client, 88, "widg").get("result")
            filtered_names = [
                symbol.get("name") for symbol in filtered_symbols or []
            ]
            if filtered_names != ["Widget"]:
                errors.append(
                    "workspace/symbol did not filter the names by the query: "
                    f"{filtered_symbols}"
                )

            no_symbols = workspace_symbols(client, 89, "zzzz").get("result")
            if no_symbols != []:
                errors.append(
                    f"workspace/symbol with no matching name returned {no_symbols}"
                )

            member_uri = member_file.as_uri()
            open_document(client, member_uri, MEMBER_SOURCE)
            member_completion = completion(client, 90, member_uri, 7, 4).get("result")
            if not isinstance(member_completion, dict):
                errors.append(
                    f"member completion after a dot returned {member_completion}"
                )
            else:
                member_items = member_completion.get("items", [])
                labels = sorted(item.get("label") for item in member_items)
                if labels != ["add", "x", "y"]:
                    errors.append(
                        f"member completion after a dot returned {member_items}"
                    )
                else:
                    for label, kind in (("x", 5), ("y", 5), ("add", 2)):
                        item = completion_item(member_items, label)
                        if item is None or item.get("kind") != kind:
                            errors.append(
                                f"member completion listed {label} as {item}"
                            )

            member_access_uri = member_access_file.as_uri()
            open_document(client, member_access_uri, MEMBER_ACCESS_SOURCE)
            member_hover = hover(client, 102, member_access_uri, 6, 12).get("result")
            member_hover_value = (member_hover or {}).get("contents", {}).get("value", "")
            if "add(o: Vec): Vec" not in member_hover_value:
                errors.append(
                    "hover on the member after a dot did not show its "
                    f"declaration: {member_hover}"
                )

            member_definition = definition(
                client, 103, member_access_uri, 6, 12
            ).get("result")
            if (
                not member_definition
                or member_definition.get("uri") != member_access_uri
                or member_definition.get("range", {}).get("start", {}).get("line") != 2
            ):
                errors.append(
                    "definition on the member after a dot did not return it: "
                    f"{member_definition}"
                )

            member_unknown_uri = member_unknown_file.as_uri()
            open_document(client, member_unknown_uri, MEMBER_UNKNOWN_SOURCE)
            unknown_member_definition = definition(
                client, 104, member_unknown_uri, 5, 12
            ).get("result")
            if unknown_member_definition is not None:
                errors.append(
                    "definition on a member the type does not declare returned "
                    f"{unknown_member_definition}"
                )

            implementation_uri = implementation_file.as_uri()
            open_document(client, implementation_uri, IMPLEMENTATION_SOURCE)
            interface_locations = implementation(
                client, 97, implementation_uri, 0, 12
            ).get("result")
            if not isinstance(interface_locations, list) or len(interface_locations) != 2:
                errors.append(
                    "implementation for an interface did not list its two "
                    f"classes: {interface_locations}"
                )
            else:
                lines = sorted(
                    location.get("range", {}).get("start", {}).get("line")
                    for location in interface_locations
                )
                if lines != [3, 7]:
                    errors.append(
                        f"implementation for an interface returned {lines}"
                    )

            member_locations = implementation(
                client, 98, implementation_uri, 1, 3
            ).get("result")
            if not isinstance(member_locations, list) or len(member_locations) != 2:
                errors.append(
                    "implementation for an interface member did not list its two "
                    f"implementations: {member_locations}"
                )
            else:
                member_lines = sorted(
                    location.get("range", {}).get("start", {}).get("line")
                    for location in member_locations
                )
                if member_lines != [5, 9]:
                    errors.append(
                        "implementation for an interface member returned "
                        f"{member_lines}"
                    )

            no_implementation = implementation(
                client, 99, implementation_uri, 5, 3
            ).get("result")
            if no_implementation is not None:
                errors.append(
                    "implementation outside an interface returned "
                    f"{no_implementation}"
                )

            client.send(
                {
                    "method": "workspace/didChangeWatchedFiles",
                    "params": {
                        "changes": [{"uri": implementation_uri, "type": 2}]
                    },
                }
            )
            refreshed = client.wait_for(
                lambda m: m.get("method") == "textDocument/publishDiagnostics"
                and m.get("params", {}).get("uri") == implementation_uri
            )
            if "diagnostics" not in refreshed.get("params", {}):
                errors.append(
                    "a watched file change did not re-publish diagnostics: "
                    f"{refreshed}"
                )

            type_uri = type_file.as_uri()
            open_document(client, type_uri, TYPE_SOURCE)
            local_type = type_definition(client, 93, type_uri, 10, 8).get("result")
            if (
                not isinstance(local_type, dict)
                or local_type.get("uri") != type_uri
                or local_type.get("range", {}).get("start", {}).get("line") != 0
            ):
                errors.append(
                    "typeDefinition for a local binding did not return its "
                    f"class: {local_type}"
                )

            parameter_type = type_definition(client, 94, type_uri, 6, 8).get("result")
            if (
                not isinstance(parameter_type, dict)
                or parameter_type.get("uri") != type_uri
                or parameter_type.get("range", {}).get("start", {}).get("line") != 3
            ):
                errors.append(
                    "typeDefinition for a parameter did not return its "
                    f"interface: {parameter_type}"
                )

            type_import_uri = type_import_file.as_uri()
            open_document(client, type_import_uri, TYPE_IMPORT_SOURCE)
            imported_type = type_definition(
                client, 96, type_import_uri, 2, 8
            ).get("result")
            if (
                not isinstance(imported_type, dict)
                or imported_type.get("uri") != type_import_lib.as_uri()
                or imported_type.get("range", {}).get("start", {}).get("line") != 0
            ):
                errors.append(
                    "typeDefinition for an imported type did not return its "
                    f"declaration: {imported_type}"
                )

            unknown_type = type_definition(client, 95, type_uri, 7, 2).get("result")
            if unknown_type is not None:
                errors.append(
                    f"typeDefinition for an unknown name returned {unknown_type}"
                )

            member_enum_uri = member_enum_file.as_uri()
            open_document(client, member_enum_uri, MEMBER_ENUM_SOURCE)
            enum_completion = completion(client, 92, member_enum_uri, 6, 4).get(
                "result"
            )
            if not isinstance(enum_completion, dict):
                errors.append(
                    f"enum member completion after a dot returned {enum_completion}"
                )
            else:
                enum_items = enum_completion.get("items", [])
                enum_labels = sorted(item.get("label") for item in enum_items)
                if enum_labels != ["Green", "Red"]:
                    errors.append(
                        f"enum member completion after a dot returned {enum_items}"
                    )
                else:
                    for label in ("Red", "Green"):
                        item = completion_item(enum_items, label)
                        if item is None or item.get("kind") != 20:
                            errors.append(
                                f"enum member completion listed {label} as {item}"
                            )

            member_prefix_uri = member_prefix_file.as_uri()
            open_document(client, member_prefix_uri, MEMBER_PREFIX_SOURCE)
            prefix_completion = completion(
                client, 91, member_prefix_uri, 6, 5
            ).get("result")
            if not isinstance(prefix_completion, dict):
                errors.append(
                    "member completion with a prefix returned "
                    f"{prefix_completion}"
                )
            else:
                prefix_items = prefix_completion.get("items", [])
                if [item.get("label") for item in prefix_items] != ["add"]:
                    errors.append(
                        "member completion did not filter by the prefix after "
                        f"the dot: {prefix_items}"
                    )

            import_path_uri = import_path_file.as_uri()
            open_document(client, import_path_uri, IMPORT_PATH_SOURCE)
            path_completion = completion(client, 105, import_path_uri, 0, 36).get(
                "result"
            )
            if not isinstance(path_completion, dict):
                errors.append(f"import path completion returned {path_completion}")
            else:
                path_items = path_completion.get("items", [])
                path_labels = sorted(item.get("label") for item in path_items)
                if path_labels != [
                    "./lib/paths/colors.tdm",
                    "./lib/paths/geometry.tdm",
                ]:
                    errors.append(
                        f"import path completion returned {path_completion}"
                    )
                else:
                    listed = completion_item(path_items, "./lib/paths/colors.tdm")
                    if (
                        listed is None
                        or listed.get("kind") != 17
                        or listed.get("textEdit", {}).get("newText")
                        != "./lib/paths/colors.tdm"
                    ):
                        errors.append(
                            f"import path completion listed a module as {listed}"
                        )

            import_path_prefix_uri = import_path_prefix_file.as_uri()
            open_document(client, import_path_prefix_uri, IMPORT_PATH_PREFIX_SOURCE)
            path_prefix = completion(
                client, 106, import_path_prefix_uri, 0, 38
            ).get("result")
            if not isinstance(path_prefix, dict):
                errors.append(f"import path completion with a prefix returned {path_prefix}")
            else:
                prefix_labels = [
                    item.get("label") for item in path_prefix.get("items", [])
                ]
                if prefix_labels != ["./lib/paths/geometry.tdm"]:
                    errors.append(
                        "import path completion did not filter by the typed "
                        f"prefix: {path_prefix}"
                    )

            import_path_missing_uri = import_path_missing_file.as_uri()
            open_document(
                client, import_path_missing_uri, IMPORT_PATH_MISSING_SOURCE
            )
            path_missing = completion(
                client, 107, import_path_missing_uri, 0, 35
            ).get("result")
            if not isinstance(path_missing, dict) or path_missing.get("items") != []:
                errors.append(
                    "import path completion for a directory that does not "
                    f"exist returned {path_missing}"
                )

            import_names_uri = import_names_file.as_uri()
            open_document(client, import_names_uri, IMPORT_NAMES_SOURCE)
            names_completion = completion(
                client, 108, import_names_uri, 0, 9
            ).get("result")
            if not isinstance(names_completion, dict):
                errors.append(f"import name completion returned {names_completion}")
            else:
                name_items = names_completion.get("items", [])
                name_labels = sorted(item.get("label") for item in name_items)
                if name_labels != ["Circle", "PI", "perimeter"]:
                    errors.append(
                        f"import name completion returned {names_completion}"
                    )
                else:
                    for label, kind in (("Circle", 7), ("PI", 21), ("perimeter", 3)):
                        item = completion_item(name_items, label)
                        if item is None or item.get("kind") != kind:
                            errors.append(
                                f"import name completion listed {label} as {item}"
                            )

            import_names_prefix_uri = import_names_prefix_file.as_uri()
            open_document(
                client, import_names_prefix_uri, IMPORT_NAMES_PREFIX_SOURCE
            )
            names_prefix = completion(
                client, 109, import_names_prefix_uri, 0, 11
            ).get("result")
            if not isinstance(names_prefix, dict):
                errors.append(f"import name completion with a prefix returned {names_prefix}")
            else:
                prefix_names = [
                    item.get("label") for item in names_prefix.get("items", [])
                ]
                if prefix_names != ["Circle"]:
                    errors.append(
                        "import name completion did not filter by the typed "
                        f"prefix: {names_prefix}"
                    )

            import_names_missing_uri = import_names_missing_file.as_uri()
            open_document(
                client, import_names_missing_uri, IMPORT_NAMES_MISSING_SOURCE
            )
            names_missing = completion(
                client, 110, import_names_missing_uri, 0, 9
            ).get("result")
            if not isinstance(names_missing, dict) or names_missing.get("items") != []:
                errors.append(
                    "import name completion for a module that does not exist "
                    f"returned {names_missing}"
                )

            semantic_uri = semantic_file.as_uri()
            open_document(client, semantic_uri, SEMANTIC_SOURCE)
            semantic_response = semantic_tokens(client, 111, semantic_uri).get(
                "result"
            )
            if not isinstance(semantic_response, dict):
                errors.append(f"semanticTokens/full returned {semantic_response}")
            else:
                decoded = decode_semantic_tokens(
                    semantic_response.get("data", []), semantic_token_types
                )
                expected_tokens = {
                    (0, 3): {"length": 3, "type": "function", "modifiers": 1},
                    (0, 7): {"length": 1, "type": "parameter", "modifiers": 1},
                    (1, 9): {"length": 1, "type": "parameter", "modifiers": 0},
                    (3, 6): {"length": 2, "type": "variable", "modifiers": 3},
                    (4, 8): {"length": 3, "type": "function", "modifiers": 0},
                    (4, 12): {"length": 2, "type": "variable", "modifiers": 0},
                }
                for position, expected in expected_tokens.items():
                    token = decoded.get(position)
                    if token != expected:
                        errors.append(
                            f"semantic token at {position[0]}:{position[1]} is "
                            f"{token}, expected {expected}"
                        )
        except TimeoutError as error:
            errors.append(str(error))
        finally:
            client.close()

    if errors:
        for error in errors:
            print(f"lsp_smoke: {error}", file=sys.stderr)
        return 1
    print("lsp_smoke: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
