use zed_extension_api::{self as zed, LanguageServerId, Result, Worktree};

const BINARY_NAME: &str = "tdm-lsp";
const ENV_OVERRIDE: &str = "TANDEM_LSP";

/// Tandem's language server is `tdm-lsp`, a small stdio server that asks the
/// compiler for its diagnostics (`tandem check`, `tandem lint`) and its layout
/// (`tandem fmt`). It ships with Unanimous-Inc/tandem.nvim's `bin/`, which
/// scripts/install.fish links into ~/.local/bin, so the extension looks for it
/// on PATH and lets `TANDEM_LSP` name a copy somewhere else.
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
        let env = worktree.shell_env();
        let command = resolve_command(&env, |name| worktree.which(name))?;

        Ok(zed::Command {
            command,
            args: Vec::new(),
            env: Default::default(),
        })
    }
}

/// Picks the server command: `TANDEM_LSP` when it names one, otherwise the
/// first `tdm-lsp` on the worktree's PATH. `which` is a parameter so the rule
/// can be tested without a running Zed.
fn resolve_command(
    env: &[(String, String)],
    which: impl Fn(&str) -> Option<String>,
) -> Result<String, String> {
    if let Some(path) = env_value(env, ENV_OVERRIDE) {
        return Ok(path.to_string());
    }

    which(BINARY_NAME).ok_or_else(missing_server_message)
}

fn env_value<'a>(env: &'a [(String, String)], name: &str) -> Option<&'a str> {
    env.iter()
        .rev()
        .find(|(key, _)| key == name)
        .map(|(_, value)| value.trim())
        .filter(|value| !value.is_empty())
}

fn missing_server_message() -> String {
    format!(
        "{BINARY_NAME} is not on PATH: install it from Unanimous-Inc/tandem.nvim \
         (scripts/install.fish links it into ~/.local/bin), put it on PATH, or set \
         {ENV_OVERRIDE} to its path"
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn env(pairs: &[(&str, &str)]) -> Vec<(String, String)> {
        pairs
            .iter()
            .map(|(key, value)| (key.to_string(), value.to_string()))
            .collect()
    }

    #[test]
    fn override_wins_over_path() {
        let found = resolve_command(&env(&[("TANDEM_LSP", "/opt/tdm/tdm-lsp")]), |_| {
            Some("/usr/bin/tdm-lsp".to_string())
        });
        assert_eq!(found.as_deref(), Ok("/opt/tdm/tdm-lsp"));
    }

    #[test]
    fn blank_override_falls_through_to_path() {
        let found = resolve_command(&env(&[("TANDEM_LSP", "   ")]), |_| {
            Some("/usr/bin/tdm-lsp".to_string())
        });
        assert_eq!(found.as_deref(), Ok("/usr/bin/tdm-lsp"));
    }

    #[test]
    fn path_lookup_asks_for_tdm_lsp() {
        let found = resolve_command(&[], |name| {
            assert_eq!(name, "tdm-lsp");
            Some("/home/arti/.local/bin/tdm-lsp".to_string())
        });
        assert_eq!(found.as_deref(), Ok("/home/arti/.local/bin/tdm-lsp"));
    }

    #[test]
    fn missing_server_names_the_install_and_the_override() {
        let error = resolve_command(&[], |_| None).unwrap_err();
        assert!(error.contains("tdm-lsp"), "{error}");
        assert!(error.contains("tandem.nvim"), "{error}");
        assert!(error.contains("TANDEM_LSP"), "{error}");
    }

    #[test]
    fn last_override_wins() {
        let found = resolve_command(
            &env(&[("TANDEM_LSP", "/first"), ("TANDEM_LSP", "/second")]),
            |_| None,
        );
        assert_eq!(found.as_deref(), Ok("/second"));
    }
}

zed::register_extension!(TandemExtension);
