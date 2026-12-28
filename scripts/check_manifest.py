#!/usr/bin/env python3
"""Check the manifest, the language config, the lockfile, the workflow, the CHANGELOG and the README.

Every claim the README makes about the tree is checked here: the docs status
names the grammar commit extension.toml pins and the tandem.nvim commit
src/lib.rs pins for provisioning, the file table lists every file the extension
ships, the CI workflow runs scripts/check.sh on push and pull_request with the
same pins, the CHANGELOG's newest entry names the manifest version, the
lsp.tdm-lsp settings contract is implemented and documented, including the
binary.path bypass and the binary.arguments replacement rules, the compiler
version pin and its process:exec capability are checked, the publishing rules
(the MIT license text, the extension id and name rules, no bundled server or
build output, the README's submission checklist) are checked, the smoke test
walks the format-on-save sequence, and the stale grammar-only wording is gone.
"""

from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import sys
import tomllib

ROOT = pathlib.Path(__file__).resolve().parent.parent
QUERY_FILES = (
    "highlights",
    "brackets",
    "indents",
    "folds",
    "outline",
    "runnables",
    "textobjects",
)
STALE_PHRASES = (
    "not wired here yet",
    "grammar-only extension",
    "needs no Rust",
    "the next commit",
    "are appended to the server command",
    "after the script path when the extension runs the downloaded copy",
)
MIT_PATTERNS = (
    r"Copyright",
    r"Permission is hereby granted, free of charge, to any person obtaining a copy",
    r"The above copyright notice and this permission notice shall be included in all",
    r'THE SOFTWARE IS PROVIDED ["\u201c]AS IS["\u201d], WITHOUT WARRANTY OF ANY KIND, EXPRESS OR',
)


def is_mit_license(text: str) -> bool:
    normalized = re.sub(r"\s+", " ", text).strip()
    return all(re.search(pattern, normalized, re.I) for pattern in MIT_PATTERNS)


def main() -> int:
    errors: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            errors.append(message)

    extension = tomllib.loads((ROOT / "extension.toml").read_text())
    cargo = tomllib.loads((ROOT / "Cargo.toml").read_text())
    config = tomllib.loads((ROOT / "languages/tdm/config.toml").read_text())
    lock = tomllib.loads((ROOT / "Cargo.lock").read_text())
    readme = (ROOT / "README.md").read_text()

    for field in (
        "id",
        "name",
        "version",
        "schema_version",
        "authors",
        "description",
        "repository",
    ):
        check(field in extension, f"extension.toml is missing {field}")

    check(extension.get("id") == "tandem", "extension.toml id must be tandem")
    extension_id = extension.get("id", "")
    check(
        re.fullmatch(r"[a-z0-9-]+", extension_id) is not None,
        "extension id must be lowercase letters, numbers and hyphens",
    )
    check(
        not extension_id.startswith("zed-")
        and not extension_id.endswith("-zed")
        and "extension" not in extension_id,
        "extension id must not contain zed or extension",
    )
    extension_name = extension.get("name", "")
    check(
        not extension_name.startswith("Zed ")
        and not extension_name.endswith(" Zed")
        and "extension" not in extension_name.lower(),
        "extension name must not start with 'Zed ', end with ' Zed' or contain 'extension'",
    )
    check(
        extension.get("schema_version") == 1,
        "extension.toml schema_version must be 1",
    )
    version = extension.get("version", "")
    check(
        re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version) is not None,
        "extension version must be major.minor.patch with no prefix, suffix or leading zeroes",
    )
    check(
        extension.get("repository", "").startswith("https://"),
        "extension.toml repository must be an https:// URL",
    )
    check(
        extension.get("version") == cargo["package"]["version"],
        "extension.toml version and Cargo.toml package version differ",
    )
    check(cargo["package"]["name"] == "zed_tandem", "Cargo.toml package must be zed_tandem")
    check(cargo["package"].get("license") == "MIT", 'Cargo.toml must declare license = "MIT"')
    check(cargo["lib"]["crate-type"] == ["cdylib"], "Cargo.toml lib must be a cdylib")

    license_files = [
        path
        for path in sorted(ROOT.iterdir())
        if path.is_file() and path.stem.lower().startswith(("license", "licence"))
    ]
    check(
        len(license_files) > 0,
        "the extension root must carry a LICENSE file for Zed's publishing check",
    )
    check(
        any(is_mit_license(path.read_text()) for path in license_files),
        "the LICENSE file must match Zed's accepted MIT text",
    )

    gitignore_path = ROOT / ".gitignore"
    gitignore = gitignore_path.read_text().splitlines() if gitignore_path.is_file() else []
    for pattern in ("target/", "grammars/", "*.wasm"):
        check(
            pattern in gitignore,
            f".gitignore must ignore {pattern} so build output is not committed",
        )
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    if tracked.returncode == 0:
        bundled = [
            path
            for path in tracked.stdout.splitlines()
            if pathlib.PurePosixPath(path).suffix in (".mjs", ".js", ".wasm", ".node")
        ]
        check(
            len(bundled) == 0,
            f"the extension must not bundle a server or build output: {bundled}",
        )
    else:
        print("check_manifest: git ls-files failed, skipped the bundled-file check")
    check(
        cargo["dependencies"].get("zed_extension_api") == "0.7.0",
        "Cargo.toml must depend on zed_extension_api 0.7.0",
    )

    locked = {
        package["name"]: package["version"]
        for package in lock.get("package", [])
        if "name" in package and "version" in package
    }
    check(
        locked.get("zed_extension_api") == "0.7.0",
        "Cargo.lock must pin zed_extension_api 0.7.0",
    )
    check(
        locked.get("zed_tandem") == cargo["package"]["version"],
        "Cargo.lock zed_tandem version and Cargo.toml package version differ",
    )

    grammar = extension.get("grammars", {}).get("tandem", {})
    check(
        grammar.get("repository") == "https://github.com/Unanimous-Inc/tandem-treesitter",
        "grammar repository must be Unanimous-Inc/tandem-treesitter",
    )
    rev = grammar.get("rev", "")
    check(
        re.fullmatch(r"[0-9a-f]{40}", rev) is not None,
        "grammar rev must be a full 40-character commit sha",
    )

    servers = extension.get("language_servers", {})
    check("tdm-lsp" in servers, "extension.toml must register the tdm-lsp language server")
    if "tdm-lsp" in servers:
        check(
            config.get("name") in servers["tdm-lsp"].get("languages", []),
            "tdm-lsp must list the language name from languages/tdm/config.toml",
        )
    check(config.get("name") == extension.get("name"), "config.toml name must match the manifest")
    check(config.get("grammar") == "tandem", "config.toml grammar must be tandem")
    check("tdm" in config.get("path_suffixes", []), "config.toml must claim the tdm suffix")

    snippets_field = extension.get("snippets")
    check(snippets_field is not None, "extension.toml must register the Tandem snippets")
    snippet_paths = (
        [snippets_field]
        if isinstance(snippets_field, str)
        else snippets_field if isinstance(snippets_field, list) else []
    )
    check(len(snippet_paths) > 0, "extension.toml snippets must name at least one file")
    for relative in snippet_paths:
        path = ROOT / relative
        check(path.is_file(), f"snippets file {relative} does not exist")
        if not path.is_file():
            continue
        check(
            path.stem == config.get("name", "").lower(),
            f"snippets file {relative} must be named after the language lowercased",
        )
        try:
            snippets = json.loads(path.read_text())
        except json.JSONDecodeError as error:
            check(False, f"{relative} is not valid JSON: {error}")
            continue
        check(
            isinstance(snippets, dict) and len(snippets) > 0,
            f"{relative} must be a non-empty object of snippets",
        )

    for name in QUERY_FILES:
        path = ROOT / f"languages/tdm/{name}.scm"
        check(path.is_file(), f"missing query file {path.relative_to(ROOT)}")
        if path.is_file():
            check(path.read_text().strip() != "", f"{path.relative_to(ROOT)} is empty")
    runnables = ROOT / "languages/tdm/runnables.scm"
    if runnables.is_file():
        query = runnables.read_text()
        check("@run" in query, "languages/tdm/runnables.scm must capture @run")
        check(
            "tandem-run" in query,
            "languages/tdm/runnables.scm must set the tandem-run tag",
        )
    check(
        not (ROOT / "languages/tdm/injections.scm").exists(),
        "injections.scm must not exist: Zed requires a content capture in it and Tandem embeds no other language",
    )

    check(rev[:7] in readme, f"README does not name the pinned grammar commit {rev[:7]}")

    source = (ROOT / "src/lib.rs").read_text()
    server_pin = re.search(r'const TANDEM_NVIM_REV: &str = "([0-9a-f]{40})";', source)
    check(
        server_pin is not None,
        "src/lib.rs must pin TANDEM_NVIM_REV to a 40-character commit sha",
    )
    tandem_nvim_rev = server_pin.group(1) if server_pin else ""
    if tandem_nvim_rev:
        check(
            tandem_nvim_rev[:7] in readme,
            f"README does not name the pinned tandem.nvim commit {tandem_nvim_rev[:7]}",
        )
    digest_pin = re.search(r'const TANDEM_NVIM_SHA256: &str = "([0-9a-f]{64})";', source)
    check(
        digest_pin is not None,
        "src/lib.rs must pin TANDEM_NVIM_SHA256 to a 64-character sha256",
    )
    check(
        "sha256" in readme,
        "README does not mention the sha256 check on the downloaded server",
    )
    compiler_pin = re.search(r'const TANDEM_VERSION: &str = "(\d+\.\d+\.\d+)";', source)
    check(
        compiler_pin is not None,
        "src/lib.rs must pin TANDEM_VERSION to a release",
    )
    if compiler_pin:
        readme_version = re.search(r"Tandem (\d+\.\d+\.\d+)", readme)
        check(
            readme_version is not None
            and readme_version.group(1) == compiler_pin.group(1),
            f"README names Tandem {readme_version.group(1) if readme_version else None}, "
            f"but src/lib.rs pins TANDEM_VERSION {compiler_pin.group(1)}",
        )
    for phrase in STALE_PHRASES:
        check(phrase not in readme, f"README still says {phrase!r}")

    for name in (
        "tdm-lsp",
        "TANDEM_LSP",
        "scripts/check.sh",
        "scripts/check_snippets.py",
        "snippets/tandem.json",
    ):
        check(name in readme, f"README does not mention {name}")

    settings_source = (ROOT / "src/settings.rs").read_text()
    check(
        'pub const SERVER_NAME: &str = "tdm-lsp";' in settings_source,
        "src/settings.rs must name the tdm-lsp language server id",
    )
    check(
        "LspSettings::for_worktree(SERVER_NAME, worktree)" in settings_source,
        "src/settings.rs must read lsp.tdm-lsp through LspSettings::for_worktree",
    )
    for method in (
        "fn language_server_initialization_options",
        "fn language_server_workspace_configuration",
    ):
        check(
            method in source,
            f"src/lib.rs must implement {method} to forward lsp.tdm-lsp settings",
        )
    for phrase in (
        "lsp.tdm-lsp",
        "binary.path",
        "binary.arguments",
        "binary.env",
        "initialization_options",
        "languages.Tandem.format_on_save",
        "format-on-save",
    ):
        check(phrase in readme, f"README does not mention {phrase}")

    for phrase, why in (
        (
            "Zed starts that binary directly",
            "README must say Zed starts binary.path directly, bypassing the extension's command",
        ),
        (
            "`TANDEM_BIN` is not added for you",
            "README must say TANDEM_BIN is not added when binary.path is set",
        ),
        (
            "replace the server command's arguments",
            "README must say binary.arguments replace the command's arguments",
        ),
        (
            "refuses a non-empty",
            "README must say the extension refuses binary.arguments with the downloaded server",
        ),
    ):
        check(phrase in readme, why)

    check(
        "fn downloaded_command" in source,
        "src/lib.rs must refuse binary.arguments with the downloaded server",
    )
    check(
        "args.extend(self.arguments" not in settings_source,
        "src/settings.rs must not append binary.arguments; Zed replaces the command's arguments",
    )
    check(
        "merge_env" not in settings_source,
        "src/settings.rs must not merge binary.env; Zed merges it over the extension's environment",
    )

    capabilities = extension.get("capabilities", [])
    check(
        any(
            capability.get("kind") == "process:exec"
            and capability.get("command") == "*"
            and capability.get("args") == ["--version"]
            for capability in capabilities
        ),
        "extension.toml must declare the process:exec capability for --version",
    )
    for function in ("fn parse_compiler_version", "fn check_compiler_version"):
        check(
            function in source,
            f"src/lib.rs must define {function} for the compiler version check",
        )
    for phrase, why in (
        (
            "refuses a compiler that reports a different release",
            "README must say the extension refuses a compiler from another release",
        ),
        (
            "process:exec",
            "README must mention the process:exec capability for the version check",
        ),
    ):
        check(phrase in readme, why)

    readme_flat = re.sub(r"\s+", " ", readme)
    for phrase, why in (
        (
            "quick fixes",
            "README must mention the tdm-lsp quick fixes",
        ),
        (
            "editor: toggle code actions",
            "README must say how to run code actions in Zed",
        ),
        (
            "renames the binding to `_name`",
            "README must say the unused-binding quick fix renames the binding to _name",
        ),
        (
            "inserts `;` at the end of the previous non-empty line",
            "README must say the missing-semicolon quick fix inserts ; on the previous line",
        ),
        (
            "hover and go-to-definition",
            "README must mention hover and go-to-definition",
        ),
        (
            "editor: hover",
            "README must say how to run hover in Zed",
        ),
        (
            "editor: go to definition",
            "README must say how to run go-to-definition in Zed",
        ),
        (
            "resolves to its declaration in the imported file",
            "README must say an imported name resolves to its declaration in the imported file",
        ),
        (
            "resolve the member on the type of the value before the dot",
            "README must say hover and definition resolve a member after a dot",
        ),
        (
            "a member the type does not declare does nothing",
            "README must say a member the type does not declare does nothing",
        ),
        (
            "editor: find all references",
            "README must say how to run references in Zed",
        ),
        (
            "document symbols",
            "README must mention document symbols",
        ),
        (
            "document_symbols",
            "README must name the document_symbols setting for LSP document symbols",
        ),
        (
            "outline: toggle",
            "README must say how to open the outline in Zed",
        ),
        (
            "outline panel: toggle focus",
            "README must say how to open the outline panel in Zed",
        ),
        (
            "parameters as children",
            "README must say a function's parameters are document symbol children",
        ),
        (
            "editor: show signature help",
            "README must say how to run signature help in Zed",
        ),
        (
            "signature help",
            "README must mention signature help",
        ),
        (
            "active parameter",
            "README must say signature help shows the active parameter",
        ),
        (
            "auto_signature_help",
            "README must name the auto_signature_help setting",
        ),
        (
            "inlay hints",
            "README must mention inlay hints",
        ),
        (
            "inlay_hints",
            "README must name the inlay_hints setting",
        ),
        (
            "show_parameter_hints",
            "README must name the show_parameter_hints setting",
        ),
        (
            "semanticTokensProvider",
            "README must name the semanticTokensProvider capability",
        ),
        (
            "textDocument/semanticTokens/full",
            "README must name textDocument/semanticTokens/full",
        ),
        (
            "semantic_tokens",
            "README must say which setting turns semantic tokens on in Zed",
        ),
        (
            "parameter-name hints",
            "README must say the server returns parameter-name hints",
        ),
        (
            "editor: rename",
            "README must say how to run rename in Zed",
        ),
        (
            "textDocument/prepareRename",
            "README must name textDocument/prepareRename",
        ),
        (
            "textDocument/rename",
            "README must name textDocument/rename",
        ),
        (
            "workspace edit",
            "README must say rename returns a workspace edit",
        ),
        (
            "alias or a default import",
            "README must say an alias or a default import changes only the current file",
        ),
        (
            "document highlights",
            "README must mention document highlights",
        ),
        (
            "textDocument/documentHighlight",
            "README must name textDocument/documentHighlight",
        ),
        (
            "lsp_highlight_debounce",
            "README must name the lsp_highlight_debounce setting",
        ),
        (
            "as a write and each use as a read",
            "README must say the declaration is a write and each use a read",
        ),
        (
            "textDocument/completion",
            "README must name textDocument/completion",
        ),
        (
            "editor: show completions",
            "README must say how to open completions in Zed",
        ),
        (
            "show_completions_on_input",
            "README must name the show_completions_on_input setting",
        ),
        (
            "Tandem keywords",
            "README must say completion offers Tandem keywords",
        ),
        (
            "a scoped declaration wins",
            "README must say a scoped declaration wins on a name collision",
        ),
        (
            "filtered by the identifier prefix",
            "README must say completion items are filtered by the prefix before the cursor",
        ),
        (
            "document links",
            "README must mention document links",
        ),
        (
            "textDocument/documentLink",
            "README must name textDocument/documentLink",
        ),
        (
            "lsp_document_links",
            "README must name the lsp_document_links setting",
        ),
        (
            "cmd-click",
            "README must say how to open a document link in Zed",
        ),
        (
            "index.tdm",
            "README must say a directory import resolves to index.tdm",
        ),
        (
            "without a target",
            "README must say an unresolved import keeps its range without a target",
        ),
        (
            "run button",
            "README must mention the run button for fn main",
        ),
        (
            "runnables.scm",
            "README must name runnables.scm",
        ),
        (
            "tandem-run",
            "README must name the tandem-run runnable tag",
        ),
        (
            "fn main",
            "README must say the runnable marks fn main",
        ),
        (
            "tags",
            "README must show the task tags field",
        ),
        (
            "textobjects.scm",
            "README must name textobjects.scm",
        ),
        (
            "Vim-mode text objects",
            "README must say the text objects are for Vim mode",
        ),
        (
            "`a f` / `i f`",
            "README must name the function text object keys",
        ),
        (
            "`a c` / `i c`",
            "README must name the class text object keys",
        ),
        (
            "`g c`",
            "README must name the comment text object key",
        ),
        (
            "around / inside a function",
            "README must say the function text object selects around and inside",
        ),
        (
            "around / inside a class",
            "README must say the class text object selects around and inside",
        ),
        (
            "a run of adjacent line comments",
            "README must say the comment text object covers adjacent line comments",
        ),
        (
            "workspace/symbol",
            "README must name workspace/symbol",
        ),
        (
            "workspaceSymbolProvider",
            "README must name the workspaceSymbolProvider capability",
        ),
        (
            "go to symbol in project",
            "README must say how to run a workspace symbol search in Zed",
        ),
        (
            "cmd-t",
            "README must name the macOS key for go to symbol in project",
        ),
        (
            "ctrl-t",
            "README must name the Linux key for go to symbol in project",
        ),
        (
            "a declaration inside a function is not a workspace symbol",
            "README must say a local declaration is not a workspace symbol",
        ),
        (
            "members of the receiver's type",
            "README must say a dot completes the receiver's members",
        ),
        (
            "fields and methods",
            "README must name the fields and methods a class or interface completes",
        ),
        (
            "completionProvider",
            "README must name the completionProvider capability",
        ),
        (
            "trigger character",
            "README must say the dot is a completion trigger character",
        ),
        (
            "inside an import source string",
            "README must say completion lists import paths inside an import source string",
        ),
        (
            "the `.tdm` files and folders of the directory the string names",
            "README must say what import path completion lists",
        ),
        (
            "inside an import's braces",
            "README must say completion lists the names an imported module exports",
        ),
        (
            "the names the module exports",
            "README must say what named-import completion lists",
        ),
        (
            "typeDefinitionProvider",
            "README must name the typeDefinitionProvider capability",
        ),
        (
            "textDocument/typeDefinition",
            "README must name textDocument/typeDefinition",
        ),
        (
            "go to type definition",
            "README must name the go to type definition action",
        ),
        (
            "cmd-f12",
            "README must name the macOS key for go to type definition",
        ),
        (
            "ctrl-f12",
            "README must name the Linux key for go to type definition",
        ),
        (
            "the declaration of the type the symbol under the cursor names",
            "README must say what a type definition jumps to",
        ),
        (
            "implementationProvider",
            "README must name the implementationProvider capability",
        ),
        (
            "textDocument/implementation",
            "README must name textDocument/implementation",
        ),
        (
            "go to implementation",
            "README must name the go to implementation action",
        ),
        (
            "the classes that declare `implements` with that interface",
            "README must say what a go to implementation on an interface lists",
        ),
        (
            "`g I` in Vim mode",
            "README must name the Vim-mode key for go to implementation",
        ),
        (
            "workspace/didChangeWatchedFiles",
            "README must name workspace/didChangeWatchedFiles",
        ),
        (
            "client/registerCapability",
            "README must name client/registerCapability",
        ),
        (
            "when any other `.tdm` file in the workspace changes",
            "README must say diagnostics refresh when another .tdm file changes",
        ),
    ):
        check(phrase in readme_flat, why)

    smoke = (ROOT / "scripts/lsp_smoke.py").read_text()
    check(
        "client/registerCapability" in smoke,
        "scripts/lsp_smoke.py does not check the file watcher registration",
    )
    check(
        "member completion" in smoke,
        "scripts/lsp_smoke.py does not exercise member completion after a dot",
    )
    check(
        "member after a dot" in smoke,
        "scripts/lsp_smoke.py does not exercise hover and definition on a member after a dot",
    )
    check(
        "import path completion" in smoke,
        "scripts/lsp_smoke.py does not exercise import path completion",
    )
    check(
        "import name completion" in smoke,
        "scripts/lsp_smoke.py does not exercise named-import completion",
    )
    for method in (
        "initializationOptions",
        "workspace/didChangeConfiguration",
        "textDocument/didSave",
        "textDocument/formatting",
        "workspace/didChangeWatchedFiles",
    ):
        check(
            method in smoke,
            f"scripts/lsp_smoke.py does not exercise {method}",
        )
    for method in (
        "textDocument/codeAction",
        "codeActionProvider",
        "textDocument/hover",
        "textDocument/definition",
        "textDocument/typeDefinition",
        "textDocument/implementation",
        "textDocument/references",
        "textDocument/documentSymbol",
        "textDocument/signatureHelp",
        "textDocument/inlayHint",
        "textDocument/prepareRename",
        "textDocument/rename",
        "textDocument/documentHighlight",
        "textDocument/completion",
        "textDocument/documentLink",
        "workspace/symbol",
        "hoverProvider",
        "definitionProvider",
        "typeDefinitionProvider",
        "implementationProvider",
        "referencesProvider",
        "documentSymbolProvider",
        "signatureHelpProvider",
        "inlayHintProvider",
        "semanticTokensProvider",
        "textDocument/semanticTokens/full",
        "renameProvider",
        "documentHighlightProvider",
        "completionProvider",
        "documentLinkProvider",
        "workspaceSymbolProvider",
    ):
        check(
            f'"{method}"' in smoke,
            f"scripts/lsp_smoke.py does not exercise {method}",
        )

    for phrase, why in (
        (
            "## Publishing",
            "README must have a Publishing section with the submission checklist",
        ),
        (
            "zed-industries/extensions",
            "README must name the zed-industries/extensions repository for submission",
        ),
        (
            "extensions/tandem",
            "README must name the extensions/tandem submodule path",
        ),
        (
            "pnpm sort-extensions",
            "README must say to run pnpm sort-extensions on the submission PR",
        ),
        (
            "Public repository",
            "README must say the repository has to be public before submission",
        ),
        (
            "One extension per PR",
            "README must state the one-extension-per-PR rule",
        ),
        (
            "Once the extension is in the registry",
            "README must describe the registry install path",
        ),
    ):
        check(phrase in readme, why)
    submission = re.search(
        r'\[tandem\]\s*\n\s*submodule = "extensions/tandem"\s*\n\s*version = "([^"]+)"',
        readme,
    )
    check(
        submission is not None,
        "README must show the extensions.toml entry for the submission",
    )
    if submission:
        check(
            submission.group(1) == extension.get("version"),
            f"README's extensions.toml entry is version {submission.group(1)}, "
            f"but extension.toml is {extension.get('version')}",
        )

    table = re.findall(r"^\| `([^`]+)` \|", readme, re.M)
    check(len(table) > 0, "README has no file table")
    for path in table:
        check((ROOT / path).exists(), f"README table names {path}, which does not exist")

    shipped = []
    for directory in ("src", "scripts", "languages/tdm", "snippets", "tests"):
        shipped.extend(
            path.relative_to(ROOT).as_posix()
            for path in sorted((ROOT / directory).rglob("*"))
            if path.is_file()
        )
    for path in (
        "extension.toml",
        "Cargo.toml",
        "Cargo.lock",
        ".github/workflows/ci.yml",
        "CHANGELOG.md",
        "LICENSE",
        "assets/",
    ):
        shipped.append(path)
    for path in shipped:
        check(path in table, f"README file table does not list {path}")

    changelog_path = ROOT / "CHANGELOG.md"
    check(changelog_path.is_file(), "missing CHANGELOG.md")
    if changelog_path.is_file():
        changelog = changelog_path.read_text()
        newest = re.search(r"^## (\d+\.\d+\.\d+)\b", changelog, re.M)
        check(newest is not None, "CHANGELOG.md has no version heading")
        if newest:
            check(
                newest.group(1) == extension.get("version"),
                f"CHANGELOG.md's newest entry is {newest.group(1)}, "
                f"but extension.toml is {extension.get('version')}",
            )

    workflow_path = ROOT / ".github/workflows/ci.yml"
    check(workflow_path.is_file(), "missing .github/workflows/ci.yml")
    workflow = workflow_path.read_text() if workflow_path.is_file() else ""
    if workflow:
        check(
            re.search(r"^  push:\s*$", workflow, re.M) is not None,
            "the workflow must run on push",
        )
        check(
            re.search(r"^  pull_request:\s*$", workflow, re.M) is not None,
            "the workflow must run on pull_request",
        )
        check(
            "scripts/check.sh" in workflow,
            "the workflow must run scripts/check.sh",
        )
        checkout = re.search(r"checkout --quiet ([0-9a-f]{40})", workflow)
        check(
            checkout is not None and checkout.group(1) == tandem_nvim_rev,
            "the workflow's tandem.nvim checkout must match TANDEM_NVIM_REV in src/lib.rs",
        )
        check(
            re.search(r"tree-sitter-cli@\d+\.\d+\.\d+", workflow) is not None,
            "the workflow must pin tree-sitter-cli to a version",
        )
        tag = re.search(r"--branch (v\d+\.\d+\.\d+)", workflow)
        version = re.search(r"Tandem (\d+\.\d+\.\d+)", readme)
        check(
            tag is not None
            and version is not None
            and tag.group(1) == f"v{version.group(1)}",
            "the workflow's Tandem tag must match the Tandem version in the README",
        )

    tandem = shutil.which("tandem")
    if tandem:
        version = subprocess.run(
            [tandem, "--version"], capture_output=True, text=True, check=False
        ).stdout.strip()
        match = re.search(r"Tandem (\d+\.\d+\.\d+)", readme)
        check(match is not None, "README docs status does not name a Tandem version")
        if match:
            check(
                version.endswith(match.group(1)),
                f"README names Tandem {match.group(1)}, but tandem --version says {version!r}",
            )
    else:
        print("check_manifest: tandem not on PATH, skipped the version cross-check")

    if errors:
        for error in errors:
            print(f"check_manifest: {error}", file=sys.stderr)
        return 1
    print("check_manifest: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
