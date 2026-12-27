#!/usr/bin/env python3
"""Smoke-test tdm-lsp over stdio, the way the extension launches it.

The extension only finds the server, passes it the user's `lsp.tdm-lsp`
settings and runs it; everything else is the server's contract. This script
speaks the same LSP handshake Zed does and checks the answers the extension
depends on:

- initialize advertises formatting, with the `initializationOptions` the
  extension forwards from `lsp.tdm-lsp.initialization_options`;
- `workspace/didChangeConfiguration`, which Zed sends with the workspace
  configuration the extension returns from `lsp.tdm-lsp.settings`, does not
  disturb the server;
- didOpen publishes a compiler error and a lint warning;
- the format-on-save sequence Zed runs with `languages.Tandem.format_on_save`:
  didOpen, didChange to the buffer text, didSave (which refreshes diagnostics)
  and textDocument/formatting, which formats the buffer text Zed sends rather
  than the copy on disk;
- formatting an already-formatted buffer returns no edit.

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
        broken.write_text(BROKEN)
        unformatted.write_text(UNFORMATTED)
        saved.write_text(SAVED_ON_DISK)
        formatted.write_text(FORMATTED)

        client = Client(lsp)
        try:
            client.send(
                {
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "processId": os.getpid(),
                        "rootUri": root.as_uri(),
                        "capabilities": {},
                        "initializationOptions": INITIALIZATION_OPTIONS,
                    },
                }
            )
            initialized = client.wait_for(lambda m: m.get("id") == 1)
            capabilities = initialized.get("result", {}).get("capabilities", {})
            if not capabilities.get("documentFormattingProvider"):
                errors.append(
                    "initialize did not advertise documentFormattingProvider with "
                    "initializationOptions forwarded from lsp.tdm-lsp"
                )
            code_actions = capabilities.get("codeActionProvider")
            if not code_actions:
                errors.append("initialize did not advertise codeActionProvider")
            elif isinstance(code_actions, dict) and "quickfix" not in code_actions.get(
                "codeActionKinds", []
            ):
                errors.append(
                    f"codeActionProvider does not offer the quickfix kind: {code_actions}"
                )
            client.send({"method": "initialized", "params": {}})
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
