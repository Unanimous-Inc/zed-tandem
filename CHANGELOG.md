# Changelog

## 0.31.0

- `tdm-lsp` advertises `semanticTokensProvider` and answers
  `textDocument/semanticTokens/full`: every identifier is classified as the
  declaration it names — a function, class, interface, enum, type, parameter or
  variable — with `declaration` on the name at its declaration and `readonly` on
  a `const`, a member after a `.` as a property, a namespace import as a
  namespace, and nothing for a name the server cannot resolve. Zed's
  `semantic_tokens` setting is off by default; the README gives the JSON to
  turn it on
- the provisioned server moves to tandem.nvim `b6d6c4f`, which adds semantic
  tokens; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI workflow and the
  README name the new commit
- `scripts/lsp_smoke.py` checks the `semanticTokensProvider` legend and the
  tokens of a fixture (a function declaration and its call, a parameter and a
  `const`); `scripts/check_manifest.py` requires the smoke test and the README
  to cover them

## 0.30.0

- completion inside an import's braces lists the names the imported module
  exports — its functions, classes, interfaces, enums, types and bindings
  marked `export` — with their kinds and signatures; a declaration the module
  does not export is not offered, the name typed after the brace or the last
  comma filters the list, and a module that cannot be found shows nothing
- the provisioned server moves to tandem.nvim `3051123`, which adds
  named-import completion; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI
  workflow and the README name the new commit
- `scripts/lsp_smoke.py` checks named-import completion for the exports of a
  module and their kinds, a typed prefix and a module that does not exist;
  `scripts/check_manifest.py` requires the smoke test and the README to cover
  them

## 0.29.0

- completion inside an import source string lists the `.tdm` files and folders
  of the directory the string names, relative to the importing file, and
  replaces the string with the pick; what is typed after the last `/` filters
  the list, a directory that does not exist shows nothing, and
  `completionProvider` now triggers on `/` as well as `.`
- the provisioned server moves to tandem.nvim `dfed72f`, which adds import
  path completion; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI workflow
  and the README name the new commit
- `scripts/lsp_smoke.py` checks import path completion for the files of a
  named directory, a typed prefix and a missing directory, and that completion
  triggers on a slash; `scripts/check_manifest.py` requires the smoke test and
  the README to cover them

## 0.28.0

- hover and go-to-definition now resolve a member after a `.`: the receiver's
  type is read from its annotation and the member the type declares is found
  in the current file or in the file that type is imported from, so `K` on
  `add` in `v.add(v)` shows the member's declaration and `f12` jumps to it
- the provisioned server moves to tandem.nvim `221c0a2`, which adds member
  hover and definition; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI
  workflow and the README name the new commit
- `scripts/lsp_smoke.py` checks hover and definition on a member after a dot
  and that a member the type does not declare returns nothing;
  `scripts/check_manifest.py` requires the smoke test and the README to cover
  them

## 0.27.0

- `tdm-lsp` now refreshes the diagnostics of every open document when any
  `.tdm` file in the workspace changes: on `initialize` it asks Zed to watch
  `**/*.tdm` (`client/registerCapability` with
  `workspace/didChangeWatchedFiles`) and on a watched-file change it re-runs
  `tandem check` and `tandem lint` for each open document, so a file that
  imports the changed one no longer keeps stale diagnostics
- the provisioned server moves to tandem.nvim `d6b0f47`, which adds the
  watched-file refresh; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI
  workflow and the README name the new commit
- `scripts/lsp_smoke.py` checks the `.tdm` watcher registration and that a
  watched file change re-publishes diagnostics; `scripts/check_manifest.py`
  requires the smoke test and the README to cover them

## 0.26.0

- `tdm-lsp` now advertises `implementationProvider` and answers
  `textDocument/implementation`: on an interface's name it lists the classes
  that declare `implements` with that interface, and on an interface member it
  lists each implementing class's member of the same name. Only the current
  file is searched; a name outside an interface, or an interface nobody
  implements, does nothing. Zed's **go to implementation** (`g I` in Vim mode)
  runs it
- the provisioned server moves to tandem.nvim `02cb291`, which adds
  `implementationProvider`; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI
  workflow and the README name the new commit
- `scripts/lsp_smoke.py` checks `implementationProvider` and implementations
  for an interface and an interface member (and nothing outside an interface);
  `scripts/check_manifest.py` requires the smoke test and the README to cover
  them

## 0.25.0

- `tdm-lsp` now advertises `typeDefinitionProvider` and answers
  `textDocument/typeDefinition` with the declaration of the type the symbol
  under the cursor names: the annotation on a `let`/`const` or parameter, the
  type a binding is built with (`new Type(...)`), or the class, interface,
  enum or type alias itself, in the current file or the file an import names.
  Zed's **go to type definition** (`cmd-f12` on macOS, `ctrl-f12` on Linux,
  `g y` in Vim mode) jumps there; a name with no type does nothing
- the provisioned server moves to tandem.nvim `f2be558`, which adds
  `typeDefinitionProvider`; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI
  workflow and the README name the new commit
- `scripts/lsp_smoke.py` checks `typeDefinitionProvider` and type definitions
  for a local binding and a parameter (and nothing for an unknown name);
  `scripts/check_manifest.py` requires the smoke test and the README to cover
  them

## 0.24.0

- `tdm-lsp` now completes the members of a type after a `.`: a class's or
  interface's fields and methods, or an enum's members, with their completion
  kinds. The receiver's type comes from a `let`/`const` or parameter
  annotation, a `new Type(...)`, or a class name used directly, in the current
  file or imported from another; the name after the dot filters the list, and
  `completionProvider` declares `.` as a trigger character so Zed asks for the
  list as you type it
- the provisioned server moves to tandem.nvim `de600f3`, which adds member
  completion; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI workflow and the
  README name the new commit
- `scripts/lsp_smoke.py` checks that `completionProvider` triggers on a dot and
  that `textDocument/completion` after a dot lists a class's fields and
  methods with their kinds and filters by the prefix; `scripts/check_manifest.py`
  requires the smoke test and the README to cover them

## 0.23.0

- `tdm-lsp` now advertises `workspaceSymbolProvider` and answers
  `workspace/symbol` with every top-level declaration in the workspace's
  `.tdm` files, so Zed's **go to symbol in project** (`cmd-t` on macOS,
  `ctrl-t` on Linux) lists Tandem symbols: functions, `extern` functions,
  classes, interfaces, enums, types and `let`/`const` bindings, each with its
  kind and location; the query filters the names case-insensitively, an empty
  query lists them all, a declaration inside a function is not a symbol, an
  open buffer's text wins over the file on disk, and the walk skips
  `node_modules`, `.git`, `target`, `dist`, `.venv` and `vendor`
- the provisioned server moves to tandem.nvim `c948c13`, which adds
  `workspaceSymbolProvider`; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI
  workflow and the README name the new commit
- `scripts/lsp_smoke.py` checks `workspaceSymbolProvider` and workspace
  symbols for a declaration in another file, the query filter, a local left
  out and a query that matches nothing; `scripts/check_manifest.py` requires
  the smoke test and the README to cover them

## 0.22.0

- the extension now ships `languages/tdm/textobjects.scm`, so Zed's Vim mode
  has text objects for Tandem source: `a f` / `i f` select a function around /
  inside (a `fn` declaration, a method, a function expression, an arrow
  function with a block or expression body, and an `extern` declaration around
  only), `a c` / `i c` select a class, an interface or an enum, and `g c`
  selects a run of adjacent line comments or a block comment; text objects are
  a Vim-mode feature in Zed v0.165 and later
- `scripts/check_queries.py` compiles `textobjects.scm` against the pinned
  grammar and checks the five captures land on the sample's text and lines
  without a class being captured as a function or the other way round;
  `scripts/check_manifest.py` requires `textobjects.scm` to exist and the
  README to document the keys and what each text object selects

## 0.21.0

- the grammar pin moves to tandem-treesitter `38c8571` (the parser audit and
  the external scanner), so highlighting in Zed matches what the compiler
  accepts: `this` is an identifier and no longer a node, the call patterns
  drop the `expression` layer the grammar removed, and the import source is
  captured through its field
- `tests/sample.tdm` now holds only syntax Tandem's parser accepts: a pattern
  parameter takes a default instead of `?`, type arguments on `new` follow the
  first name, a `for ... in` loop declares its variable, and a bare `super` is
  not an expression
- `scripts/check_queries.py` also compiles the pinned grammar's own
  `queries/*.scm` against its parser: Zed prefers those when the checkout
  carries them, so a pin whose own queries do not compile breaks highlighting
  whatever the extension ships


## 0.20.0

- the extension now ships `languages/tdm/runnables.scm`, so Zed shows a run
  button in the gutter next to `fn main`; clicking it runs the task tagged
  `tandem-run`, which a project binds in `.zed/tasks.json` (the Tandem
  repository's `tandem: run current file` task carries the tag); only a
  function named `main` is marked
- `scripts/check_queries.py` compiles `runnables.scm` against the pinned
  grammar and checks the `@run` capture lands on `fn main` and on no other
  function; `scripts/check_manifest.py` requires `runnables.scm` to capture
  `@run` with the `tandem-run` tag and the README to document the run button,
  the tag and the task snippet

## 0.19.0

- `tdm-lsp` now answers `textDocument/documentLink` for import statements: each
  import source string links to the imported file, resolving a missing `.tdm`
  extension and a directory `index.tdm`; several names imported from one
  statement share one link, an import whose target cannot be found keeps its
  range and tooltip without a target, a file with no imports returns an empty
  list and a missing file returns nothing; Zed queries and displays document
  links by default (`lsp_document_links` is `true`), shows the tooltip on hover
  and opens the target on cmd-click (ctrl-click on Linux)
- the provisioned server moves to tandem.nvim `bad170e`, which adds
  `documentLinkProvider`; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI
  workflow and the README name the new commit
- `scripts/lsp_smoke.py` checks `documentLinkProvider` and document links for
  a named import, every import statement in order, a missing target, a shared
  source, an extensionless import, a directory index and a single-quoted
  import, and an empty list for a file with no imports and nothing for a
  missing file; `scripts/check_manifest.py` checks the smoke test exercises
  `textDocument/documentLink` and `documentLinkProvider` and the README names
  document links
- `scripts/grammar.py` passes `stdin=subprocess.DEVNULL` to `tree-sitter
  query`, so the compile-only query check no longer blocks waiting on stdin
  when the gate runs from a terminal

## 0.18.0

- `tdm-lsp` now answers `textDocument/completion` with the declarations in
  scope (top-level declarations and the enclosing function's parameters and
  locals), imported bindings and Tandem keywords; each item carries its
  completion kind and a detail line with the declaration signature, the import
  source or `keyword`; a scoped declaration wins when a name collides with a
  top-level one, items are filtered by the identifier prefix before the
  cursor, a missing file returns nothing and an unmatched prefix returns an
  empty list; Zed shows completions as you type (`show_completions_on_input`
  is `true` by default) and `editor: show completions` (`ctrl-space` on macOS
  and Linux) opens the menu
- the provisioned server moves to tandem.nvim `d646566`, which adds
  `completionProvider`; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI
  workflow and the README name the new commit
- `scripts/lsp_smoke.py` checks `completionProvider` and completion for
  declarations in the current file, imported bindings, keywords, prefix
  filtering, a scoped declaration on a name collision, a namespace import and
  an `extern` function, and nothing for a missing file or an unmatched prefix;
  `scripts/check_manifest.py` checks the smoke test exercises
  `textDocument/completion` and `completionProvider` and the README names
  completion

## 0.17.0

- `tdm-lsp` now answers `textDocument/documentHighlight`, which Zed uses to
  highlight the occurrences of the name under the cursor as you move it (no
  action is needed; `lsp_highlight_debounce` is 75 ms by default): the
  declaration is marked as a write and each use as a read, in the current file
  only, for a local binding, a function parameter, a function and its call, a
  named import and an alias; an unknown name and a namespace import return
  nothing
- the provisioned server moves to tandem.nvim `5bf5cea`, which adds
  `documentHighlightProvider`; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI
  workflow and the README name the new commit
- `scripts/lsp_smoke.py` checks `documentHighlightProvider` and document
  highlights for a local binding, a function parameter, an imported function,
  an alias, a use and a function declaration, and nothing for an unknown name
  or a namespace import; `scripts/check_manifest.py` checks the smoke test
  exercises `textDocument/documentHighlight` and `documentHighlightProvider`
  and the README names document highlights

## 0.16.0

- `tdm-lsp` now answers `textDocument/prepareRename` and
  `textDocument/rename`: with the cursor on a name, run `editor: rename` (`f2`
  on macOS and Linux), type the new name and press `enter` to confirm; a local
  binding or a parameter changes in the current file, a named import without an
  alias changes the imported declaration and its uses in both files, and an
  alias or a default import changes only the current file; an invalid new name
  or an unknown name returns nothing
- the provisioned server moves to tandem.nvim `c352684`, which adds
  `renameProvider` with `prepareProvider`; `TANDEM_NVIM_REV`,
  `TANDEM_NVIM_SHA256`, the CI workflow and the README name the new commit
- `scripts/lsp_smoke.py` checks `renameProvider` and `prepareProvider`,
  prepareRename for a local binding and an unknown name, rename for a local
  binding, a function parameter, a named import in both files, an alias and a
  default import only in the current file, an invalid new name and an unknown
  name; `scripts/check_manifest.py` checks the smoke test exercises
  `textDocument/prepareRename` and `textDocument/rename` and the README names
  rename

## 0.15.0

- `tdm-lsp` now answers `textDocument/inlayHint` with parameter-name hints
  (`a:`, `b:`) before each argument of a call to a local, imported or `extern`
  function, including nested calls; it skips a hint when the argument is
  already the parameter's name, adds none to a declaration, an unknown callee
  or a name that is not a function, and returns only the hints in the range
  Zed asks for; enable them with `inlay_hints` in `settings.json`
  (`show_parameter_hints` is on by default)
- the provisioned server moves to tandem.nvim `389ec3f`, which adds
  `inlayHintProvider`; `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI workflow
  and the README name the new commit
- `scripts/lsp_smoke.py` checks `inlayHintProvider`, parameter-name hints for a
  local call, nested calls, an imported function and an `extern` function, the
  skip when the argument is already the parameter's name, no hints in a
  declaration, for an unknown or non-function callee, and the range filter;
  `scripts/check_manifest.py` checks the smoke test exercises
  `textDocument/inlayHint` and `inlayHintProvider` and the README names inlay
  hints

## 0.14.0

- `tdm-lsp` now answers `textDocument/signatureHelp` inside a function call: it
  shows the callee's signature and the active parameter, counting commas at the
  call's own nesting level, for local, imported and `extern` functions, and
  returns nothing outside a call or for a name that is not a function; run
  `editor: show signature help` (`cmd-i` on macOS, `ctrl-i` on Linux), or set
  `auto_signature_help` to `true` to show it automatically while inside
  parentheses
- the provisioned server moves to tandem.nvim `df8127d`, which adds
  `signatureHelpProvider` with `(` and `,` as trigger characters;
  `TANDEM_NVIM_REV`, `TANDEM_NVIM_SHA256`, the CI workflow and the README name
  the new commit
- `scripts/lsp_smoke.py` checks `signatureHelpProvider` and its trigger
  characters, signature help for a local call (first and second argument), the
  innermost nested call, an imported function, an `extern` function and a
  function with no parameters, and nothing outside a call, after the call
  closes, on an unknown callee or on a non-function; `scripts/check_manifest.py`
  checks the smoke test exercises `textDocument/signatureHelp` and
  `signatureHelpProvider` and the README names signature help

## 0.13.0

- `tdm-lsp` now answers references: run `editor: find all references`
  (`alt-shift-f12` on macOS and Linux) with the cursor on a name to list its
  declaration and every use — a local binding, a function parameter, a function
  or a constant — in the current file and in the files that import it; a name
  with no declaration returns nothing
- `tdm-lsp` now answers `textDocument/documentSymbol` with the file's
  functions, classes, interfaces, enums, type aliases, `extern` functions and
  `let`/`const` bindings, each with its declaration range and the name's
  selection range, and a function's parameters as children; Zed's outline and
  breadcrumbs use the server's symbols when `document_symbols` is `"on"` (the
  outline is `outline: toggle`, `cmd-shift-o` on macOS / `ctrl-shift-o` on
  Linux; the outline panel is `outline panel: toggle focus`, `cmd-shift-b` /
  `ctrl-shift-b`)
- `scripts/lsp_smoke.py` checks `referencesProvider` and
  `documentSymbolProvider`, references for a local binding, a function
  parameter, an imported function and constant and an unknown name, and
  document symbols with their kinds, ranges and parameter children (and for an
  empty and a missing file); `scripts/check_manifest.py` checks the smoke test
  exercises `textDocument/references` and `textDocument/documentSymbol` and the
  README names references and document symbols
- the provisioned server stays at tandem.nvim `b779968`, which already
  advertises `referencesProvider` and `documentSymbolProvider`

## 0.12.0

- `tdm-lsp` now answers hover and go-to-definition from the declarations in the
  file: functions, classes, interfaces, enums, type aliases, `let`/`const`
  bindings, `extern` functions and function parameters; hover shows the
  declaration as a `tandem` code block and definition jumps to it; run
  `editor: hover` (`cmd-k cmd-i` on macOS, `ctrl-k ctrl-i` on Linux) and
  `editor: go to definition` (`f12`)
- a name an import introduces resolves to its declaration in the imported file,
  including the default export, and the hover names the file
- the provisioned server moves to tandem.nvim `b779968`, which adds
  `hoverProvider` and `definitionProvider`; `TANDEM_NVIM_REV`,
  `TANDEM_NVIM_SHA256`, the CI workflow and the README name the new commit
- `scripts/lsp_smoke.py` checks the capabilities, hover and definition in the
  same file and across named and default imports; `scripts/check_manifest.py`
  checks the smoke test exercises `textDocument/hover` and
  `textDocument/definition` and the README names hover and definition

## 0.11.0

- `tdm-lsp` now offers quick fixes: with the cursor on an `unused-binding`
  warning the code action renames the binding to `_name`, and on a
  missing-semicolon error it inserts `;` at the end of the previous non-empty
  line; run `editor: toggle code actions` (`cmd-.` on macOS, `ctrl-.` on Linux)
- the provisioned server moves to tandem.nvim `19c0de9`, which adds the
  `codeActionProvider` capability and the two quick fixes; `TANDEM_NVIM_REV`,
  `TANDEM_NVIM_SHA256`, the CI workflow and the README name the new commit
- `scripts/lsp_smoke.py` checks the capability, requests both quick fixes,
  applies the edits and checks the diagnostics clear; `scripts/check_manifest.py`
  checks the smoke test exercises `textDocument/codeAction` and the README
  names the quick fixes

## 0.10.0

- the README now carries the Zed submission checklist: public repository,
  accepted MIT license, manifest id and name rules, grammar pin, version,
  wasm build, no bundled server or build output, manual test in Zed, and the
  `extensions/tandem` submodule and `extensions.toml` entry the submission PR
  adds; the Install section describes the registry install path next to the
  dev extension steps
- `Cargo.toml` declares `license = "MIT"`; the README links `LICENSE` and
  lists the `assets/` logo files
- `scripts/check_manifest.py` checks the license text against Zed's MIT
  patterns, the extension id and name rules, `schema_version`, the version
  format and repository URL, that no server or build output is tracked, and
  the README's submission checklist and `extensions.toml` entry

## 0.9.0

- when the extension uses the provisioned `tdm-lsp` it runs `tandem --version`
  (from `TANDEM_BIN` or `tandem` on the worktree's `PATH`) and refuses a
  compiler that is not the Tandem 4.13.0 release the pinned server was written
  for, naming both versions and how to use your own server; the check is
  skipped when no compiler is found and when `TANDEM_LSP`, `tdm-lsp` on `PATH`
  or `lsp.tdm-lsp.binary.path` supplies the server
- `TANDEM_VERSION` pins the compiler release the extension's grammar, queries
  and provisioned server are documented against; `extension.toml` declares the
  `process:exec` capability for `<compiler> --version`
- `scripts/check_manifest.py` checks `TANDEM_VERSION` against the README and
  the workflow tag, the `process:exec` capability, and the README's version
  check wording

## 0.8.0

- the README now states what Zed does with `lsp.tdm-lsp.binary.path`: Zed
  starts that binary directly and does not call the extension's command, so
  the extension's `TANDEM_BIN` detection is not applied; set `TANDEM_BIN` in
  the shell or in `lsp.tdm-lsp.binary.env`
- `lsp.tdm-lsp.binary.arguments` replace the server command's arguments
  rather than appending to them; with the downloaded server (run as
  `node <script>`) the extension now refuses a non-empty `binary.arguments`
  with an error naming the conflict instead of letting Zed drop the script
  path
- the extension no longer appends `binary.arguments` or merges `binary.env`
  itself; Zed applies both before spawning
- `scripts/check_manifest.py` checks the README's `binary.path` bypass and
  `binary.arguments` replacement rules and that the extension leaves the
  arguments and environment to Zed

## 0.7.0

- the extension honors Zed's `lsp.tdm-lsp` settings: `binary.path` names the
  server and wins over `TANDEM_LSP`, `PATH` and the downloaded copy;
  `binary.arguments` are appended to the server command; `binary.env` is merged
  over the worktree's shell environment; `initialization_options` are sent in
  `initialize`; and `settings` are returned as the server's workspace
  configuration (Zed answers `workspace/configuration` with them and sends them
  in `workspace/didChangeConfiguration`). Missing or malformed settings fall
  back to no settings.
- `src/settings.rs` carries the settings model and the merge rules, covered by
  tests for parsing, blank and malformed entries, argument order and the
  environment merge.
- `scripts/lsp_smoke.py` walks the format-on-save sequence Zed runs with
  `languages.Tandem.format_on_save` (didOpen, didChange, didSave, formatting the
  buffer text rather than the copy on disk), sends the initialization options
  and workspace configuration the extension forwards, and checks an
  already-formatted buffer returns no edit.
- the README documents the `lsp.tdm-lsp` settings and states that
  format-on-save is Zed's per-language setting, which the extension cannot set.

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
