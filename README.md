# zed-tandem

Tandem (`.tdm`) support for [Zed](https://zed.dev): syntax highlighting,
brackets, folds, indentation, an outline, diagnostics and formatting through
`tdm-lsp`.

The tree-sitter grammar lives in
[Unanimous-Inc/tandem-treesitter](https://github.com/Unanimous-Inc/tandem-treesitter)
and is pinned here to a commit, so the parser cannot move under an installed
extension. The language is Tandem,
[Unanimous-Inc/tandem](https://github.com/Unanimous-Inc/tandem).

**Docs status:** documents the extension against Tandem 4.13.0 and
tandem-treesitter at `04ae09a` (the commit `extension.toml` pins), checked at
`5b24c4b`.

## Install

Zed has no command that installs a dev extension, so this is the click path:

1. Clone this repository anywhere:

   ```fish
   git clone https://github.com/Unanimous-Inc/zed-tandem ~/Projects/zed-tandem
   ```

2. In Zed, run the **`zed: extensions`** action, click **`Install Dev Extension`**
   and select the folder you just cloned — `~/Projects/zed-tandem`, the one that
   contains `extension.toml`.

Zed compiles the Rust adapter with `cargo` for `wasm32-wasip2` (it installs the
target through `rustup` if it is missing) and downloads its own `wasi-sdk` to
build the parser from the pinned commit. Rust installed through `rustup` is the
one requirement on the machine.

To check it took: open a `.tdm` file and look for colours and an entry in the
outline panel. `zed: open log` shows the extension's build output if it did not.

## Language server

Diagnostics and formatting come from `tdm-lsp`, the stdio language server in
[Unanimous-Inc/tandem.nvim](https://github.com/Unanimous-Inc/tandem.nvim)'s
`bin/`. It asks `tandem check` for errors, `tandem lint` for warnings and
`tandem fmt` for layout, so it needs the `tandem` compiler on `PATH` (or
`TANDEM_BIN` pointing at it).

Install it with tandem.nvim's `scripts/install.fish`, which links `tdm-lsp` and
`tdm-fmt` into `~/.local/bin`:

```fish
git clone https://github.com/Unanimous-Inc/tandem.nvim ~/Projects/tandem.nvim
~/Projects/tandem.nvim/scripts/install.fish
```

The extension looks for `tdm-lsp` on the worktree's `PATH`. If it lives
somewhere else, set `TANDEM_LSP` to its full path in your shell environment
before starting Zed; `~` is not expanded there.

Diagnostics refresh when a file is opened and when it is saved. A missing
`tdm-lsp` shows up in `zed: open log` with the install hint.

## Formatter

`tdm-lsp` advertises `documentFormattingProvider`, so Zed's default
`"formatter": "auto"` formats through the language server once the server is
installed. To format on save, add this to `settings.json` (the
`zed: open settings` action opens the file):

```json
{
  "languages": {
    "Tandem": {
      "format_on_save": "on"
    }
  }
}
```

If you prefer the standalone `tdm-fmt` script instead of the language server's
formatting, name it as an external formatter:

```json
{
  "languages": {
    "Tandem": {
      "format_on_save": "on",
      "formatter": {
        "external": {
          "command": "tdm-fmt",
          "arguments": []
        }
      }
    }
  }
}
```

If `tdm-fmt` is not on Zed's `PATH` — a GUI-launched app usually does not see
`~/.local/bin` — give the absolute path on your own machine:

```json
"command": "/home/YOU/.local/bin/tdm-fmt"
```

Substitute your own user name for `YOU`; `~` is not expanded in that field.

## Checks

`scripts/check.sh` runs the gates:

- `cargo test --locked` — the server resolution rules in `src/lib.rs`.
- `cargo build --locked --target wasm32-wasip2 --release` — the target Zed
  compiles extensions with.
- `scripts/check_manifest.py` — the manifest, lockfile, language config and
  the claims in this README.
- `scripts/check_queries.py` — every query compiles against the grammar commit
  `extension.toml` pins and captures something in `tests/sample.tdm`. Needs the
  `tree-sitter` CLI (`TREE_SITTER` overrides the path) and either network access
  to clone the grammar or `TANDEM_TREESITTER_DIR` pointing at a checkout.
- `scripts/lsp_smoke.py` — `tdm-lsp` answers initialize, diagnostics and
  formatting over stdio. Needs `tdm-lsp` and `tandem` on `PATH` (`TDM_LSP` and
  `TANDEM_BIN` override them).

## What is in here

| File | Does |
|---|---|
| `extension.toml` | the manifest, the grammar pinned to a commit, and the `tdm-lsp` language server |
| `Cargo.toml` | the Rust crate that builds the language-server adapter |
| `Cargo.lock` | the pinned dependency tree for the wasm build |
| `src/lib.rs` | finds `tdm-lsp` on `PATH` or `TANDEM_LSP` and launches it |
| `languages/tdm/config.toml` | name, `.tdm` suffix, `// ` and `/* */` comments, brackets, two-space indent |
| `languages/tdm/highlights.scm` | highlighting, in Zed's capture set with fallbacks |
| `languages/tdm/brackets.scm` | bracket matching and rainbow brackets |
| `languages/tdm/indents.scm` | syntax-aware indentation |
| `languages/tdm/folds.scm` | fold ranges |
| `languages/tdm/outline.scm` | the outline panel and symbol search |
| `scripts/check.sh` | runs every gate below |
| `scripts/check_manifest.py` | manifest, lockfile, language config and README checks |
| `scripts/check_queries.py` | compiles every query against the pinned grammar |
| `scripts/lsp_smoke.py` | speaks LSP to `tdm-lsp` over stdio |
| `tests/sample.tdm` | the sample the query checks run against |

There is no `injections.scm`: Tandem embeds no other language, and Zed requires
a `@content` capture in an injections query, so an empty one only logs an error.

The highlight captures are Zed's own set, which is narrower than Neovim's: where
a pattern could be more precise it carries two captures, and Zed falls back from
the rightmost to the one on its left. Zed resolves captures last-to-first, so
the call patterns sit after the member patterns and the template substitution
pattern after the bracket list. The Neovim plugin has the same query in
Neovim's capture vocabulary.

## License

MIT.
