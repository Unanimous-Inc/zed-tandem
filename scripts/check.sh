#!/usr/bin/env bash
# Gates for zed-tandem. Run from anywhere; exits non-zero on the first failure.
#
#   cargo test                       the adapter's resolution rules
#   cargo build --target wasm32-wasip2
#                                    the target Zed compiles extensions with
#   scripts/check_manifest.py        manifest, lockfile, language config, README
#   scripts/check_queries.py         every query compiles against the pinned grammar
#   scripts/check_snippets.py        the snippets file is valid and every body parses
#   scripts/lsp_smoke.py             tdm-lsp answers diagnostics and formatting
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== cargo test"
cargo test --locked

echo "== wasm build (wasm32-wasip2, release)"
cargo build --locked --target wasm32-wasip2 --release
test -f target/wasm32-wasip2/release/zed_tandem.wasm

echo "== manifest, lockfile and README"
python3 scripts/check_manifest.py

echo "== queries against the pinned grammar"
python3 scripts/check_queries.py

echo "== snippets against the pinned grammar"
python3 scripts/check_snippets.py

echo "== tdm-lsp smoke test"
python3 scripts/lsp_smoke.py

echo "all checks passed"
