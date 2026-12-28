# zed-tandem

Tandem (`.tdm`) support for [Zed](https://zed.dev): syntax highlighting,
brackets, folds, indentation, an outline, snippets, diagnostics, quick fixes,
hover, go-to-definition, go-to-type-definition, go-to-implementation,
references, document symbols, signature help, inlay hints, semantic tokens,
rename, document highlights, completion, document links, project symbol search,
a run button for
`fn main`, Vim-mode text objects for functions, classes and comments, and
formatting through `tdm-lsp`.

The tree-sitter grammar lives in
[Unanimous-Inc/tandem-treesitter](https://github.com/Unanimous-Inc/tandem-treesitter)
and is pinned here to a commit, so the parser cannot move under an installed
extension. The language is Tandem,
[Unanimous-Inc/tandem](https://github.com/Unanimous-Inc/tandem).

**Docs status:** documents the extension against Tandem 4.13.0,
tandem-treesitter at `38c8571` (the commit `extension.toml` pins) and
tandem.nvim at `3051123` (the commit `src/lib.rs` pins for provisioning),
checked at `c4d48cf`.

## Install

The extension is not in the Zed extension registry yet; [Publishing](#publishing)
lists what the submission needs. Until it is published, install it as a dev
extension. Zed has no command that installs a dev extension, so this is the
click path:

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

Once the extension is in the registry, install it from the same
**`zed: extensions`** page: search for **Tandem** and click **Install**. Zed
downloads the packaged extension, so neither `cargo` nor `rustup` is needed on
the machine.

## Language server

Diagnostics and formatting come from `tdm-lsp`, the stdio language server in
[Unanimous-Inc/tandem.nvim](https://github.com/Unanimous-Inc/tandem.nvim)'s
`bin/`. It asks `tandem check` for errors, `tandem lint` for warnings and
`tandem fmt` for layout, so it needs the `tandem` compiler on `PATH` (or
`TANDEM_BIN` pointing at it).

The extension finds the server in this order:

1. `TANDEM_LSP`, when it names a path.
2. `tdm-lsp` on the worktree's `PATH`.
3. Otherwise it downloads `bin/tdm-lsp.mjs` from tandem.nvim at the commit
   `src/lib.rs` pins (`3051123`) into its working directory, once per pinned
   commit, checks it against the pinned sha256, and runs it with Zed's Node (or
   `node` on `PATH`). The first start needs network access; a download that
   does not match the digest is refused and removed, and the log names both
   digests.

The provisioned `tdm-lsp` is pinned to tandem.nvim `3051123`, which was written
for Tandem 4.13.0. When the extension uses the downloaded copy it runs
`tandem --version` (the compiler from `TANDEM_BIN`, or `tandem` on the
worktree's `PATH`) and refuses a compiler that reports a different release,
naming both versions. Install Tandem 4.13.0, or install `tdm-lsp` yourself and
put it on `PATH` or set `TANDEM_LSP` so the extension uses your server and skips
the check. If no compiler is found the check is skipped and `tdm-lsp`'s own
fallback locations are used. The check runs through Zed's `process:exec`
capability for `<compiler> --version`, which `extension.toml` declares.

To install the server yourself instead, tandem.nvim's `scripts/install.fish`
links `tdm-lsp` and `tdm-fmt` into `~/.local/bin`:

```fish
git clone https://github.com/Unanimous-Inc/tandem.nvim ~/Projects/tandem.nvim
~/Projects/tandem.nvim/scripts/install.fish
```

If `tdm-lsp` lives somewhere else, set `TANDEM_LSP` to its full path in your
shell environment before starting Zed; `~` is not expanded there.

When the extension resolves the server (no `lsp.tdm-lsp.binary.path`), it
starts it with the worktree's shell environment, so the `PATH` Zed was launched
with does not hide `tandem` or `node`, and it sets `TANDEM_BIN` when `tandem`
is on that `PATH` and you have not set it yourself. When `binary.path` is set,
Zed starts that binary directly and does not call the extension's command, so
`TANDEM_BIN` is not added for you: put it in your shell environment or in
`lsp.tdm-lsp.binary.env` (the example below does the latter).

Diagnostics refresh when a file is opened, when it is saved, and when any other
`.tdm` file in the workspace changes: the server asks Zed to watch `**/*.tdm`
(`client/registerCapability` with `workspace/didChangeWatchedFiles`) and
re-checks every open document when the client reports a change, so a file that
imports the changed one does not keep stale diagnostics. If the server cannot
be found, downloaded or run, `zed: open log` shows the reason and the install
hint.

`tdm-lsp` also offers quick fixes. With the cursor on an `unused-binding`
warning, the code action renames the binding to `_name`; the compiler's lint
skips names that start with an underscore, so the warning clears without
deleting the declaration. With the cursor on a missing-semicolon error
(`Expected ';' after ...`), it inserts `;` at the end of the previous non-empty
line. Run the **`editor: toggle code actions`** action (the default binding is
`cmd-.` on macOS and `ctrl-.` on Linux) and pick the fix.

`tdm-lsp` also answers hover and go-to-definition from the declarations in the
file: functions, classes, interfaces, enums, type aliases, `let`/`const`
bindings, `extern` functions and function parameters. Hover shows the
declaration as a `tandem` code block — a function's signature, a parameter's
`name: type`, a `let`/`const` line — and definition jumps to it. A name an
import introduces resolves to its declaration in the imported file, including
the default export, and the hover names the file it came from. Run the
**`editor: hover`** action (`cmd-k cmd-i` on macOS, `ctrl-k ctrl-i` on Linux)
for hover and **`editor: go to definition`** (`f12` on both) for definition;
both do nothing for a name with no declaration.

After a `.`, hover and definition resolve the member on the type of the value
before the dot: in `v.add(v)` the receiver `v` is typed by its annotation and
`add` resolves to the member its class or interface declares, in the current
file or in the file that type is imported from. The hover shows the member's
declaration and names the imported file; a member the type does not declare
does nothing.

`tdm-lsp` advertises `typeDefinitionProvider` and answers
`textDocument/typeDefinition`: the declaration of the type the symbol under the
cursor names. A `let`/`const` or parameter takes its type from the annotation,
an unannotated binding takes the type it is built with (`new Type(…)`), and a
class, interface, enum or type alias names itself; the type may be declared in
the current file or in the file an import names, and a name with no type does
nothing. Run the **`editor: go to type definition`** action (`cmd-f12` on
macOS, `ctrl-f12` on Linux; `g y` in Vim mode).

`tdm-lsp` advertises `implementationProvider` and answers
`textDocument/implementation`: with the cursor on an interface's name it lists
the classes that declare `implements` with that interface, and on an interface
member it lists each implementing class's member of the same name. Only the
current file is searched; a name outside an interface, or an interface nobody
implements, does nothing. Run the **`editor: go to implementation`** action
(`g I` in Vim mode).

`tdm-lsp` also answers references. Run the **`editor: find all references`**
action (`alt-shift-f12` on both macOS and Linux) with the cursor on a name to
list its declaration and every use — a local binding, a function parameter, a
function or a constant — in the current file and in the files that import it.
A name with no declaration returns nothing.

`tdm-lsp` also answers `textDocument/documentSymbol` with the file's
functions, classes, interfaces, enums, type aliases, `extern` functions and
`let`/`const` bindings, each with its declaration range and the name's
selection range, and a function's parameters as children. Zed's outline and
breadcrumbs use the tree-sitter outline query by default; to use the server's
symbols instead, set `document_symbols` to `"on"` in `settings.json` (the
`zed: open settings` action opens the file), either globally or for Tandem:

```json
{
  "languages": {
    "Tandem": {
      "document_symbols": "on"
    }
  }
}
```

The outline is the **`outline: toggle`** action (`cmd-shift-o` on macOS,
`ctrl-shift-o` on Linux); the outline panel is **`outline panel: toggle
focus`** (`cmd-shift-b` on macOS, `ctrl-shift-b` on Linux).

`tdm-lsp` also answers `textDocument/signatureHelp` inside a function call: it
shows the callee's signature and the active parameter, counting commas at the
call's own nesting level, for local, imported and `extern` functions, and
returns nothing outside a call or for a name that is not a function. Run the
**`editor: show signature help`** action (`cmd-i` on macOS, `ctrl-i` on Linux);
to show it automatically while inside parentheses, set `auto_signature_help`
to `true` in `settings.json` (the default is `false`).

`tdm-lsp` also answers `textDocument/inlayHint` with parameter-name hints
(`a:`, `b:`) before each argument of a call to a local, imported or `extern`
function, including nested calls. It skips a hint when the argument is already
the parameter's name, adds none to a declaration, an unknown callee or a name
that is not a function, and returns only the hints in the range Zed asks for.
Zed's inlay hints are off by default; enable them in `settings.json` (the
`zed: open settings` action opens the file), with `show_parameter_hints` on by
default:

```json
{
  "inlay_hints": {
    "enabled": true
  }
}
```

`tdm-lsp` also advertises `semanticTokensProvider` and answers
`textDocument/semanticTokens/full`: every identifier is classified as the
declaration it names — a function, a class, an interface, an enum, a type, a
parameter or a variable — with `declaration` on the name at its declaration and
`readonly` on a `const`; a member after a `.` is a property, a namespace import
is a namespace, and a name the server cannot resolve is left out. Zed's
semantic tokens are off by default; set `semantic_tokens` to `"combined"` for
tree-sitter highlighting with semantic tokens on top, or `"full"` for semantic
tokens alone, in `settings.json` (the `zed: open settings` action opens the
file):

```json
{
  "semantic_tokens": "combined"
}
```

A change of mode can need the **`editor: restart language server`** action to
take effect.

`tdm-lsp` also answers `textDocument/prepareRename` and
`textDocument/rename`. With the cursor on a name, run the **`editor: rename`**
action (`f2` on both macOS and Linux), type the new name and press `enter` to
confirm. Prepare returns the identifier's range and placeholder, or nothing
for a name it cannot resolve. Rename validates the new name as an identifier
and returns a workspace edit: a local binding or a parameter changes in the
current file; a named import without an alias changes the imported declaration
and its uses in both files; an alias or a default import changes only the
current file. A new name that is not a valid identifier returns nothing.

`tdm-lsp` also answers `textDocument/documentHighlight`, which Zed uses to
highlight the occurrences of the name under the cursor as you move it — no
action is needed; the highlight follows `lsp_highlight_debounce` (75 ms by
default). The declaration is marked as a write and each use as a read, in the
current file only: a local binding, a function parameter, a function and its
call, a named import and an alias. An unknown name and a namespace import
return nothing.

`tdm-lsp` also answers `textDocument/completion` with the declarations in
scope — top-level declarations and the enclosing function's parameters and
locals — imported bindings and Tandem keywords. Each item carries its
completion kind and a detail line with the declaration signature, the import
source or `keyword`; a scoped declaration wins when a name collides with a
top-level one, and items are filtered by the identifier prefix before the
cursor. A missing file returns nothing. Zed shows completions as you type
(`show_completions_on_input` is `true` by default); run the **`editor: show
completions`** action (`ctrl-space` on macOS and Linux) to open the menu
yourself.

After a `.` the list is the members of the receiver's type instead: a class's
or interface's fields and methods, or an enum's members. The receiver's type
comes from its declaration — a `let`/`const` annotation, a parameter
annotation, a `new Type(…)`, or a class name used directly — in the current
file or imported from another, and the name after the dot filters the list.
`completionProvider` declares `.` and `/` as trigger characters, so Zed asks
for the list as you type the dot and inside an import path.

Inside an import source string (`import { Circle } from "./lib/…`) the list is
the `.tdm` files and folders of the directory the string names, relative to
the importing file: folders first with a trailing `/`, then the `.tdm` files,
each item replacing the string's text. What is typed after the last `/`
filters the list, and a directory that does not exist shows nothing.

Inside an import's braces (`import { … } from "./lib/geometry.tdm"`) the list
is the names the module exports — its functions, classes, interfaces, enums,
types and `let`/`const` bindings marked `export` — each with its kind and
signature. A declaration the module does not export is not offered, the name
typed after the brace or the last comma filters the list, and a module that
cannot be found shows nothing.

`tdm-lsp` also answers `textDocument/documentLink` for import statements: each
import source string becomes a link to the imported file, resolving a missing
`.tdm` extension and a directory `index.tdm`. Several names imported from the
same statement share one link, and an import whose target cannot be found
keeps its range and tooltip without a target. A file with no imports returns
an empty list, and a missing file returns nothing. Zed queries and displays
document links by default (`lsp_document_links` is `true`); hover the source
string to see the tooltip and cmd-click it (ctrl-click on Linux) to open the
imported file.

`tdm-lsp` advertises `workspaceSymbolProvider` and answers `workspace/symbol`
with every top-level declaration in every `.tdm` file under the workspace
root: functions, `extern` functions, classes, interfaces, enums, types and
`let`/`const` bindings, each as a name, a symbol kind and a location. The query
filters the names case-insensitively and an empty query lists them all; a
declaration inside a function is not a workspace symbol, an open buffer's text
wins over the file on disk, and the walk skips `node_modules`, `.git`,
`target`, `dist`, `.venv` and `vendor`.
Zed's **`go to symbol in project`** action (`cmd-t` on macOS, `ctrl-t` on
Linux) queries the server and lists those symbols.

The extension also marks `fn main` as runnable: Zed shows a run button in the
gutter next to it, and clicking it runs the task tagged `tandem-run`. Bind the
tag to a task in your project's `.zed/tasks.json` (or the global
`tasks.json`):

```json
[
  {
    "label": "tandem: run current file",
    "command": "tandem",
    "args": ["run", "\"$ZED_FILE\""],
    "save": "current",
    "allow_concurrent_runs": true,
    "tags": ["tandem-run"]
  }
]
```

Only a function named `main` is marked; other functions get no run button. The
Tandem repository's `.zed/tasks.json` tags its `tandem: run current file` task
with `tandem-run`.

## Settings

The extension honors Zed's `lsp.tdm-lsp` settings (`zed: open settings` opens
the file). Every field is optional; an empty entry leaves the resolution order,
the environment and the handshake as described above:

```json
{
  "lsp": {
    "tdm-lsp": {
      "binary": {
        "path": "/home/YOU/.local/bin/tdm-lsp",
        "arguments": [],
        "env": {
          "TANDEM_BIN": "/home/YOU/.local/bin/tandem"
        }
      },
      "initialization_options": {},
      "settings": {}
    }
  }
}
```

- `binary.path` names the server to run and wins over `TANDEM_LSP`, `tdm-lsp`
  on `PATH` and the downloaded copy. Give an absolute path; `~` is not
  expanded. Zed applies this setting itself: it starts the binary directly with
  the worktree's shell environment plus `binary.env`, so the extension's
  resolution, its `TANDEM_BIN` detection and the downloaded copy are not used.
- `binary.arguments` replace the server command's arguments; they are not
  appended. With `binary.path` or a `tdm-lsp` found on `PATH` the command has
  no arguments of its own, so the list is passed to the server. With the
  downloaded copy the command is `node <script>`, and replacing its arguments
  would drop the script path, so the extension refuses a non-empty
  `binary.arguments` with an error naming the conflict; install `tdm-lsp` on
  `PATH` or set `binary.path` if you need to pass arguments.
- `binary.env` is merged over the worktree's shell environment by Zed, so it
  can set `TANDEM_BIN` or anything else the server reads; a key set here
  replaces the same key from the shell.
- `initialization_options` are sent to the server in `initialize`.
- `settings` are returned as the server's workspace configuration: Zed answers
  `workspace/configuration` with them and sends them in
  `workspace/didChangeConfiguration`.

`tdm-lsp` reads its compiler path from `TANDEM_BIN`, so `binary.env.TANDEM_BIN`
moves the compiler without touching the shell environment; `binary.arguments`
are passed through for a server that takes them, except with the downloaded
copy, which refuses them.

## Formatter

`tdm-lsp` advertises `documentFormattingProvider`, so Zed's default
`"formatter": "auto"` formats through the language server once the server is
installed. Format-on-save is Zed's per-language setting
(`languages.Tandem.format_on_save`); the extension cannot set it for you, so
add this to `settings.json` (the `zed: open settings` action opens the file):

```json
{
  "languages": {
    "Tandem": {
      "format_on_save": "on"
    }
  }
}
```

With that in place Zed formats the buffer before saving it, asking the
language server for the edit. The server formats the buffer text Zed sends,
not the copy on disk, so unsaved edits are formatted too.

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

## Snippets

`snippets/tandem.json` carries the Tandem snippets Zed offers in the completion
menu. Zed matches a snippet file to a language by the file's stem, so the file
is named after the language lowercased (`tandem.json` for `Tandem`). The
snippets cover the declarations (`fn`, `afn`, `fnc`, `main`, `class`,
`interface`, `enum`, `type`, `const`, `let`), control flow (`if`, `ifelse`,
`for`, `forof`, `forin`, `while`, `switch`, `try`), modules (`import`,
`export`), the C surface (`extern`, `externload`, `unsafe`) and the everyday
statements (`defer`, `println`, `assert`, `kind`, `is`, `arrow`).

Type a prefix in a `.tdm` buffer and pick the snippet from the completion menu;
Tab moves through the placeholders and `$0` is the final cursor position. To add
your own, edit `snippets/tandem.json` in a dev checkout or put a `tandem.json`
in Zed's snippets directory (`zed: snippets` opens the folder). The format is
Zed's VS Code snippet subset: an object of name → `{prefix, body, description}`,
with no other fields.

## Project tasks

Zed tasks are project-level, not part of an extension: the
[Unanimous-Inc/tandem](https://github.com/Unanimous-Inc/tandem) repository ships
`.zed/tasks.json` with tasks for building the compiler, running the current
file, checking, formatting and linting it, and running the test suites,
examples and benchmarks. Open the tandem checkout in Zed and run the
**`task: spawn`** action; the tasks are documented in that repository's
[docs/zed.md](https://github.com/Unanimous-Inc/tandem/blob/main/docs/zed.md).

## Text objects

`languages/tdm/textobjects.scm` defines the Vim-mode text objects for Tandem
source (Zed v0.165 and later, Vim mode only):

- `a f` / `i f` — around / inside a function: a `fn` declaration, a method, a
  function expression, an arrow function with a block or expression body, and
  an `extern` declaration (around only: it has no body)
- `a c` / `i c` — around / inside a class: a class, an interface or an enum
- `g c` — a comment: a run of adjacent line comments or a block comment

Combine a text object with an operator (`d`, `c`, `y`) or `v` to select it.
`scripts/check_queries.py` compiles the query against the pinned grammar and
pins each capture to the text and line it lands on in `tests/sample.tdm`.

## Publishing

The extension is submitted to the Zed registry by opening a pull request
against [zed-industries/extensions](https://github.com/zed-industries/extensions)
that adds this repository as a submodule. The checklist below is what the
submission and its review require; `scripts/check_manifest.py` checks the
parts that live in this repository.

- **Public repository.** The submodule must resolve for everyone, so
  `Unanimous-Inc/zed-tandem` must be public before the submission PR is opened.
  The grammar (`Unanimous-Inc/tandem-treesitter`) and the server source
  (`Unanimous-Inc/tandem.nvim`) are already public.
- **License.** `LICENSE` at the repository root is MIT, one of Zed's accepted
  licenses, and `Cargo.toml` declares `license = "MIT"`. Zed's license check
  reads files named `LICENSE*` or `LICENCE*` at the extension root and matches
  the MIT text; `scripts/check_manifest.py` mirrors those patterns.
- **Manifest.** `extension.toml` carries `id = "tandem"`, `name = "Tandem"`,
  `version`, `schema_version = 1`, `authors`, `description` and `repository`.
  The id is kebab-case, does not contain `zed` or `extension`, and is not taken
  in `zed-industries/extensions`' `extensions.toml`; the name does not start
  with `Zed `, end with ` Zed` or contain `extension`.
- **Grammar pin.** `[grammars.tandem]` names the public tandem-treesitter
  repository and a full 40-character commit sha, not a branch, and
  `languages/tdm/config.toml` uses that grammar name.
- **Version.** `extension.toml`, `Cargo.toml`, `Cargo.lock`, the newest
  `CHANGELOG.md` entry and the `extensions.toml` entry in the submission PR all
  carry the same `major.minor.patch` version.
- **Build.** `cargo build --locked --target wasm32-wasip2 --release` builds the
  adapter as a `cdylib` against the latest `zed_extension_api` (0.7.0), and
  `scripts/check.sh` passes at the commit being submitted.
- **No bundled server or build output.** The language server is downloaded at
  runtime from tandem.nvim at the pinned commit, not shipped in the repository;
  `target/`, `grammars/` and `*.wasm` are gitignored.
- **Manual test.** Install the extension as a dev extension in Zed at the
  commit being submitted and open a `.tdm` file: colours, outline, diagnostics
  and formatting work.
- **Submission PR.** In a fork of `zed-industries/extensions`:
  - `git submodule add https://github.com/Unanimous-Inc/zed-tandem extensions/tandem`
    — the path is the extension id `tandem`, not the repository name, and the
    URL is HTTPS.
  - Add to `extensions.toml`:

    ```toml
    [tandem]
    submodule = "extensions/tandem"
    version = "0.30.0"
    ```

  - Run `pnpm sort-extensions` so `extensions.toml` and `.gitmodules` are
    sorted.
  - Check the submodule commit is on `main` (not a detached commit) and that
    `tandem` is still free in `extensions.toml`.
  - One extension per PR, at most three open PRs at a time, and answer
    maintainer feedback within three weeks.

## Checks

`scripts/check.sh` runs the gates:

- `cargo test --locked` — the server resolution, environment, settings and
  provisioning rules in `src/lib.rs` and `src/settings.rs`, including the
  download, checksum and cache rules against a fake host, the `lsp.tdm-lsp`
  binary, arguments, environment, initialization options and settings rules,
  the refusal of `binary.arguments` with the downloaded server, the compiler
  version parser and the refusal of a compiler that is not Tandem 4.13.0, and
  the SHA-256 vectors in `src/sha256.rs`.
- `cargo build --locked --target wasm32-wasip2 --release` — the target Zed
  compiles extensions with.
- `scripts/check_manifest.py` — the manifest, lockfile, language config,
  snippets registration, the workflow pins, the pinned server digest, the
  `TANDEM_VERSION` pin against the README and the workflow tag, the
  `process:exec` capability for the version check, the CHANGELOG version, the
  publishing rules (the MIT license text, the extension id and name rules, no
  bundled server or build output, the README's submission checklist) and the
  claims in this README.
- `scripts/check_queries.py` — every query compiles against the grammar commit
  `extension.toml` pins, the pinned grammar's own `queries/*.scm` compile
  against its parser (Zed prefers those when the checkout carries them),
  `tests/sample.tdm` parses cleanly, the 4.13 and `38c8571` nodes are captured
  by the text and the line they land on, the runnable query captures `fn main`
  and no other function, and the text object query captures functions, classes
  and comments without crossing the two. Needs the
  `tree-sitter` CLI (`TREE_SITTER` overrides the path) and either network access
  to clone the grammar or `TANDEM_TREESITTER_DIR` pointing at a checkout.
- `scripts/check_snippets.py` — the snippets file is valid JSON in Zed's snippet
  format and every snippet body parses with the pinned grammar.
- `scripts/lsp_smoke.py` — `tdm-lsp` answers initialize, diagnostics,
  formatting, code actions, hover, definition, references, document symbols,
  signature help, inlay hints, rename, document highlights, completion and
  document links over stdio, including the format-on-save sequence (didOpen,
  didChange, didSave, formatting the buffer text), the quick fixes for an
  unused binding and a missing semicolon (applied and re-checked), hover and
  definition in the same file and
  across named and default imports, hover and definition on the member after a
  dot (and nothing for a member the type does not declare), references for a
  local binding, a function
  parameter, an imported function and constant and an unknown name, document
  symbols with their kinds, ranges and parameter children (and for an empty and
  a missing file), type definitions for a local binding, a parameter and an
  imported type (and nothing for an unknown name), implementations for an
  interface and an interface member (and nothing outside an interface), the
  `.tdm` file watcher registration and diagnostics re-published on a watched
  file change, signature help for a local call, the innermost nested call,
  an imported function, an `extern` function and a function with no parameters
  (and nothing outside a call or for a non-function), inlay hints for a local
  call, nested calls, an imported function and an `extern` function (skipping
  an argument already named after its parameter, none for a declaration, an
  unknown or non-function callee, and filtered by the requested range), the
  `semanticTokensProvider` legend (nine token types and the `declaration` and
  `readonly` modifiers) and semantic tokens for a function declaration and its
  call, a parameter and a `const`,
  prepareRename for a local binding and an unknown name, rename for a local
  binding, a function parameter, a named import in both files, an alias and a
  default import only in the current file, an invalid new name and an unknown
  name, document highlights for a local binding, a function parameter, an
  imported function, an alias, a use and a function declaration (and nothing
  for an unknown name or a namespace import), completion for declarations in
  the current file (a function, a constant and parameters), imported bindings
  (an alias and a default import), keywords, prefix filtering, a scoped
  declaration winning on a name collision, a namespace import and an `extern`
  function (and nothing for a missing file or an unmatched prefix), document
  links for a named import, every import statement in order, a missing target,
  a shared source, an extensionless import, a directory index and a
  single-quoted import (and an empty list for a file with no imports and
  nothing for a missing file), workspace symbols for a declaration in another
  file, the query filter (case-insensitive), a local left out and a query that
  matches nothing, member completion after a dot for a class's fields and
  methods with their kinds, a prefix filter and an enum's members, import path
  completion inside an import source string (the `.tdm` files of the named
  directory, a typed prefix and a directory that does not exist), named-import
  completion inside an import's braces (the module's exports and their kinds, a
  typed prefix and a module that does not exist), the dot and slash as
  `completionProvider` triggers, and the initialization options and workspace
  configuration the extension forwards. Needs `tdm-lsp` and `tandem`
  on `PATH`
  (`TDM_LSP` and `TANDEM_BIN` override them).

`scripts/grammar.py` is the shared helper the query and snippet checks use to
check out the pinned grammar and build its parser once per run.

CI runs the same script on every push and pull request
(`.github/workflows/ci.yml`): it adds the `wasm32-wasip2` target, installs
`tree-sitter-cli` 0.27.3, builds the Tandem compiler from the `v4.13.0` tag the
README names, installs `tdm-lsp` from the tandem.nvim commit the extension pins,
and then runs `scripts/check.sh`. `scripts/check_manifest.py` checks those pins
against `src/lib.rs` and this README, so bumping one without the others fails
the gates.

## What is in here

| File | Does |
|---|---|
| `extension.toml` | the manifest, the grammar pinned to a commit, the snippets file, the `tdm-lsp` language server and the `process:exec` capability for the compiler version check |
| `Cargo.toml` | the Rust crate that builds the language-server adapter |
| `Cargo.lock` | the pinned dependency tree for the wasm build |
| `src/lib.rs` | finds `tdm-lsp` through `lsp.tdm-lsp.binary.path`, `TANDEM_LSP` or `PATH`, downloads it from tandem.nvim at the pinned commit when none finds one, checks the compiler's `--version` against the pinned Tandem release, launches it with the worktree's shell environment and `TANDEM_BIN`, refuses `binary.arguments` with the downloaded copy, and forwards `lsp.tdm-lsp.initialization_options` and `settings` |
| `src/settings.rs` | reads Zed's `lsp.tdm-lsp` settings: the binary override, the arguments that conflict with the downloaded server, and the JSON forwarded to the server |
| `src/sha256.rs` | the SHA-256 the downloaded server is checked against, tested against the standard vectors |
| `languages/tdm/config.toml` | name, `.tdm` suffix, `// ` and `/* */` comments, brackets, two-space indent |
| `languages/tdm/highlights.scm` | highlighting, in Zed's capture set with fallbacks, including the 4.13 operator words, `extern`, `unsafe`, qualified types, C types, interface parameter markers and `?.` as punctuation |
| `languages/tdm/brackets.scm` | bracket matching and rainbow brackets |
| `languages/tdm/indents.scm` | syntax-aware indentation |
| `languages/tdm/folds.scm` | fold ranges, including `extern` and interface parameter lists |
| `languages/tdm/outline.scm` | the outline panel and symbol search, including `extern` declarations |
| `languages/tdm/runnables.scm` | marks `fn main` as runnable for Zed's inline run button, tagged `tandem-run` |
| `languages/tdm/textobjects.scm` | Vim-mode text objects for functions, classes and comments |
| `snippets/tandem.json` | the Tandem snippets Zed offers in completions |
| `scripts/check.sh` | runs every gate below |
| `scripts/check_manifest.py` | manifest, lockfile, language config, snippets registration, workflow pins and README checks |
| `scripts/check_queries.py` | compiles every query against the pinned grammar and checks the captures on the sample |
| `scripts/check_snippets.py` | validates the snippets file and parses every snippet body with the pinned grammar |
| `scripts/grammar.py` | checks out and builds the pinned grammar for the query and snippet checks |
| `scripts/lsp_smoke.py` | speaks LSP to `tdm-lsp` over stdio, including the format-on-save sequence, the quick fixes, hover, definition (and both on the member after a dot), type definitions, implementations, references, document symbols, signature help, inlay hints, semantic tokens, rename, document highlights, completion (member completion after a dot, import path completion and named-import completion), document links, workspace symbols and the watched-file diagnostics refresh |
| `tests/sample.tdm` | the sample the query checks run against, covering the 4.13 and `38c8571` syntax |
| `.github/workflows/ci.yml` | runs `scripts/check.sh` on push and pull requests |
| `CHANGELOG.md` | what changed in each extension version |
| `LICENSE` | the MIT license the extension is published under |
| `assets/` | the Editors logo files (SVG): logo, mark and wordmark variants for light, dark and monochrome backgrounds |

There is no `injections.scm`: Tandem embeds no other language, and Zed requires
a `@content` capture in an injections query, so an empty one only logs an error.

The highlight captures are Zed's own set, which is narrower than Neovim's: where
a pattern could be more precise it carries two captures, and Zed falls back from
the rightmost to the one on its left. Zed resolves captures last-to-first, so
the call patterns sit after the member patterns and the template substitution
pattern after the bracket list. The Neovim plugin has the same query in
Neovim's capture vocabulary.

## License

MIT. See [LICENSE](LICENSE).
