use zed_extension_api::{self as zed, LanguageServerId, Result, Worktree};

/// Tandem's language server is `tdm-lsp`, a small stdio server that asks the
/// compiler for its diagnostics (`tandem check`, `tandem lint`) and its layout
/// (`tandem fmt`). It ships with Unanimous-Inc/tandem.nvim's `bin/`, which
/// scripts/install.fish links into ~/.local/bin, so the extension only has to
/// find it on PATH.
struct TandemExtension;

impl zed::Extension for TandemExtension {
    fn new() -> Self {
        TandemExtension
    }

    fn language_server_command(
        &mut self,
        _language_server_id: &LanguageServerId,
        worktree: &Worktree,
    ) -> Result<zed::Command> {
        let command = worktree.which("tdm-lsp").ok_or_else(|| {
            "tdm-lsp is not on PATH: install it from Unanimous-Inc/tandem.nvim \
             (scripts/install.fish links it into ~/.local/bin) or put it on PATH"
                .to_string()
        })?;

        Ok(zed::Command {
            command,
            args: Vec::new(),
            env: Default::default(),
        })
    }
}

zed::register_extension!(TandemExtension);
