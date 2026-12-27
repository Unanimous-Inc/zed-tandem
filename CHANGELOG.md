# Changelog

## 0.6.0

- the provisioned `tdm-lsp` is checked against the pinned SHA-256 of
  `bin/tdm-lsp.mjs` at tandem.nvim `1019a4e` before it is moved into place. A
  download that does not match is refused: the partial file is removed, the
  language server installation status reports the reason, and the error names
  both digests and repeats the install hint.
- the provisioning rules are covered by tests against a fake host: a fake
  release downloaded and renamed into place, a checksum mismatch refused, a
  cached copy reused without a download, a retry after a failed download, a
  rename failure, a download that writes nothing, and a missing working
  directory.
- `src/sha256.rs` carries the digest, tested against the standard vectors, so
  the wasm build gains no dependency.

## 0.5.0

- grammar pin moved to tandem-treesitter `6f6f509` (the remaining grammar gaps
  against the compiler): interface parameter markers and trailing commas,
  `async` as a class member name, anonymous default exports, `try` requiring
  `catch` or `finally`, `as` binding tighter than prefix operators, `as` inside
  a `kind` operand, and `delete` restricted to members and indexes.
- highlights capture the `?` in interface parameters as `punctuation.delimiter`
  and `?.` as punctuation instead of an operator.
- the query sample and `scripts/check_queries.py` cover the new syntax by text
  and by line, and forbid `?.` as an operator.

## 0.4.0

- `.github/workflows/ci.yml` runs `scripts/check.sh` on push and pull request:
  the `wasm32-wasip2` target, `tree-sitter-cli` 0.27.3, the Tandem compiler
  from the `v4.13.0` tag, `tdm-lsp` from tandem.nvim `1019a4e`, then the gates.
- when neither `TANDEM_LSP` nor a `tdm-lsp` on `PATH` is found, the extension
  downloads `bin/tdm-lsp.mjs` from tandem.nvim at the pinned commit into its
  working directory and runs it with Zed's Node (or `node` on `PATH`).
- the language server is started with the worktree's shell environment and
  `TANDEM_BIN` when `tandem` is on that `PATH`, so a GUI-launched Zed finds the
  compiler.
- `scripts/check_manifest.py` holds the README, `src/lib.rs` and the workflow
  pins together.

## 0.3.0

- `snippets/tandem.json`: 29 Tandem snippets (declarations, control flow,
  modules, FFI and statements), registered in `extension.toml`.
- grammar pin moved to tandem-treesitter `1d440d92` (Tandem 4.13 catch-up):
  `kind`/`is` operator words, `extern`/`load`, `unsafe`, qualified types, C
  types, `get`/`set` accessors and the new primitive types.
- `scripts/grammar.py` builds the pinned grammar once per run;
  `scripts/check_snippets.py` validates the snippets and parses every body;
  `scripts/check_queries.py` requires the 4.13 captures by text and parses the
  sample cleanly.

## 0.2.0

- `tdm-lsp` registered as the Tandem language server: diagnostics and
  formatting through the Rust adapter in `src/lib.rs`, which resolves
  `TANDEM_LSP` or `tdm-lsp` on `PATH` and reports the install hint when
  missing.
- `scripts/check.sh` runs the gates: `cargo test`, the `wasm32-wasip2` build,
  the manifest check, the query check and the `tdm-lsp` smoke test.
- the language config's bracket pairs use the table form Zed 1.33 accepts, and
  the grammar pin moves to `04ae09a` with the call and import patterns
  following the `primary_expression` layer.

## 0.1.0

- the Zed extension for Tandem (`.tdm`): the tree-sitter grammar pinned to a
  commit, syntax highlighting, brackets, indentation, folds and the outline in
  Zed's capture vocabulary, plus the language config and README.
