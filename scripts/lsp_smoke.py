#!/usr/bin/env python3
"""Smoke-test tdm-lsp over stdio, the way the extension launches it.

The extension only finds the server and runs it with no arguments; everything
else is the server's contract. This script speaks the same LSP handshake Zed
does and checks the three answers the extension depends on: initialize
advertises formatting, didOpen publishes a compiler error and a lint warning,
and textDocument/formatting returns an edit with the canonical layout.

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
        broken.write_text(BROKEN)
        unformatted.write_text(UNFORMATTED)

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
                    },
                }
            )
            initialized = client.wait_for(lambda m: m.get("id") == 1)
            capabilities = initialized.get("result", {}).get("capabilities", {})
            if not capabilities.get("documentFormattingProvider"):
                errors.append("initialize did not advertise documentFormattingProvider")
            client.send({"method": "initialized", "params": {}})

            broken_uri = broken.as_uri()
            client.send(
                {
                    "method": "textDocument/didOpen",
                    "params": {
                        "textDocument": {
                            "uri": broken_uri,
                            "languageId": "tandem",
                            "version": 1,
                            "text": BROKEN,
                        }
                    },
                }
            )
            published = client.wait_for(
                lambda m: m.get("method") == "textDocument/publishDiagnostics"
                and m.get("params", {}).get("uri") == broken_uri
            )
            diagnostics = published["params"]["diagnostics"]
            if not any(
                diagnostic.get("severity") == 1 and "Expected ';'" in diagnostic.get("message", "")
                for diagnostic in diagnostics
            ):
                errors.append(f"broken.tdm did not publish the compiler error: {diagnostics}")

            unformatted_uri = unformatted.as_uri()
            client.send(
                {
                    "method": "textDocument/didOpen",
                    "params": {
                        "textDocument": {
                            "uri": unformatted_uri,
                            "languageId": "tandem",
                            "version": 1,
                            "text": UNFORMATTED,
                        }
                    },
                }
            )
            published = client.wait_for(
                lambda m: m.get("method") == "textDocument/publishDiagnostics"
                and m.get("params", {}).get("uri") == unformatted_uri
            )
            diagnostics = published["params"]["diagnostics"]
            if not any(diagnostic.get("severity") == 2 for diagnostic in diagnostics):
                errors.append(f"unformatted.tdm did not publish the lint warning: {diagnostics}")

            client.send(
                {
                    "id": 2,
                    "method": "textDocument/formatting",
                    "params": {
                        "textDocument": {"uri": unformatted_uri},
                        "options": {"tabSize": 2, "insertSpaces": True},
                    },
                }
            )
            formatted = client.wait_for(lambda m: m.get("id") == 2)
            edits = formatted.get("result") or []
            if not edits or edits[0].get("newText") != FORMATTED:
                errors.append(f"formatting did not return the canonical layout: {edits}")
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
