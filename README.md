# zed-tandem

Tandem (`.tdm`) support for [Zed](https://zed.dev): syntax highlighting,
brackets, folds, indentation, an outline, and the canonical formatter on save.

The tree-sitter grammar lives in
[Unanimous-Inc/tandem-treesitter](https://github.com/Unanimous-Inc/tandem-treesitter)
and is pinned here to a commit, so the parser cannot move under an installed
extension. The language is Tandem,
[Unanimous-Inc/tandem](https://github.com/Unanimous-Inc/tandem).

**Docs status:** documents the extension against Tandem 4.12.1 and
tandem-treesitter at `c0cd582` (the commit `extension.toml` pins), checked at
`c8d1ab1`.

## Install

Zed has no command that installs a dev extension, so this is the click path:

1. Clone this repository anywhere:

   ```fish
   git clone https://github.com/Unanimous-Inc/zed-tandem ~/Projects/zed-tandem
   ```

2. In Zed, run the **`zed: extensions`** action, click **`Install Dev Extension`**
   and select the folder you just cloned — `~/Projects/zed-tandem`, the one that
   contains `extension.toml`.

That is the whole install. Zed compiles the grammar from the pinned commit and,
for a grammar-only extension like this one, needs no Rust in the repository —
Zed downloads its own `wasi-sdk` to build the parser.

To check it took: open a `.tdm` file and look for colours and an entry in the
outline panel. `zed: open log` shows the extension's build output if it did not.

## Formatter

Zed formats through an external command, which is `tdm-fmt` from
[Unanimous-Inc/tandem.nvim](https://github.com/Unanimous-Inc/tandem.nvim)'s
`bin/`, or any script with the same shape: **Tandem source on stdin, formatted
source on stdout**. Put this in `settings.json` (the `zed: open settings` action
opens the file):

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

## Diagnostics

Zed takes diagnostics only from a language server, and a language server can
only be registered by an extension written in Rust, so `tdm-lsp` (from
tandem.nvim's `bin/`) is not wired here yet. Formatting and highlighting are not
affected. The language-server half of this extension is the next commit; it
launches the same `tdm-lsp`, which already speaks LSP over stdio and publishes
`tandem check` errors and `tandem lint` warnings.

## What is in here

| File | Does |
|---|---|
| `extension.toml` | the manifest, and the grammar pinned to a commit |
| `languages/tdm/config.toml` | name, `.tdm` suffix, `// ` and `/* */` comments, brackets, two-space indent |
| `languages/tdm/highlights.scm` | highlighting, in Zed's capture set with fallbacks |
| `languages/tdm/brackets.scm` | bracket matching and rainbow brackets |
| `languages/tdm/indents.scm` | syntax-aware indentation |
| `languages/tdm/folds.scm` | fold ranges |
| `languages/tdm/outline.scm` | the outline panel and symbol search |
| `languages/tdm/injections.scm` | empty: Tandem embeds no other language |

The highlight captures are Zed's own set, which is narrower than Neovim's: where
a pattern could be more precise it carries two captures, and Zed falls back from
the rightmost to the one on its left. The Neovim plugin has the same query in
Neovim's capture vocabulary.

## License

MIT.
