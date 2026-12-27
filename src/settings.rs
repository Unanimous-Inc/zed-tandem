//! Zed's `lsp.tdm-lsp` settings: the server binary override, the extra
//! arguments and environment, and the JSON forwarded to the server.

use zed_extension_api::{self as zed, settings::LspSettings, Worktree};

/// The language server id the extension registers in `extension.toml`; Zed
/// keys the `lsp` settings by it.
pub const SERVER_NAME: &str = "tdm-lsp";

/// The `lsp.tdm-lsp` settings the extension honors. Every field is optional:
/// an empty `lsp.tdm-lsp` entry leaves the resolution order, the environment
/// and the LSP handshake as they were.
#[derive(Debug, Default, PartialEq)]
pub struct ServerSettings {
    binary_path: Option<String>,
    arguments: Vec<String>,
}

impl ServerSettings {
    /// Reads `lsp.tdm-lsp` for the worktree. Missing or malformed settings are
    /// treated as no settings, so a typo in `settings.json` cannot stop the
    /// server from starting.
    pub fn for_worktree(worktree: &Worktree) -> Self {
        LspSettings::for_worktree(SERVER_NAME, worktree)
            .map(|lsp| Self::from_lsp_settings(&lsp))
            .unwrap_or_default()
    }

    pub fn from_lsp_settings(lsp: &LspSettings) -> Self {
        let binary = lsp.binary.as_ref();
        let binary_path = binary
            .and_then(|binary| binary.path.as_deref())
            .map(str::trim)
            .filter(|path| !path.is_empty())
            .map(str::to_string);
        let arguments = binary
            .and_then(|binary| binary.arguments.clone())
            .unwrap_or_default();
        ServerSettings {
            binary_path,
            arguments,
        }
    }

    /// Parses the JSON of an `lsp.tdm-lsp` entry, the shape `LspSettings`
    /// deserializes. Malformed JSON is treated as no settings.
    #[cfg(test)]
    pub fn from_json(json: &str) -> Self {
        zed::serde_json::from_str::<LspSettings>(json)
            .map(|lsp| Self::from_lsp_settings(&lsp))
            .unwrap_or_default()
    }

    /// The `binary.path` override, when it names a path.
    pub fn binary_path(&self) -> Option<&str> {
        self.binary_path.as_deref()
    }

    /// Builds the server command: the settings' arguments are appended after
    /// the base arguments (the script path for the downloaded server).
    pub fn command(
        &self,
        command: String,
        base_args: Vec<String>,
        env: Vec<(String, String)>,
    ) -> zed::Command {
        let mut args = base_args;
        args.extend(self.arguments.iter().cloned());
        zed::Command {
            command,
            args,
            env,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn binary_path_is_read_and_trimmed() {
        let settings =
            ServerSettings::from_json(r#"{"binary": {"path": "  /opt/tdm/tdm-lsp  "}}"#);
        assert_eq!(settings.binary_path(), Some("/opt/tdm/tdm-lsp"));
    }

    #[test]
    fn blank_binary_path_is_ignored() {
        let settings = ServerSettings::from_json(r#"{"binary": {"path": "   "}}"#);
        assert_eq!(settings.binary_path(), None);
    }

    #[test]
    fn missing_binary_path_is_none() {
        let settings = ServerSettings::from_json(r#"{"binary": {"arguments": ["--stdio"]}}"#);
        assert_eq!(settings.binary_path(), None);
    }

    #[test]
    fn binary_arguments_are_read_in_order() {
        let settings =
            ServerSettings::from_json(r#"{"binary": {"arguments": ["--stdio", "--verbose"]}}"#);
        assert_eq!(settings.arguments, vec!["--stdio", "--verbose"]);
    }

    #[test]
    fn command_appends_arguments_after_the_base_arguments() {
        let settings = ServerSettings::from_json(r#"{"binary": {"arguments": ["--stdio"]}}"#);
        let command = settings.command(
            "/usr/bin/tdm-lsp".to_string(),
            Vec::new(),
            vec![("PATH".to_string(), "/usr/bin".to_string())],
        );
        assert_eq!(command.command, "/usr/bin/tdm-lsp");
        assert_eq!(command.args, vec!["--stdio"]);
        assert_eq!(command.env, vec![("PATH".to_string(), "/usr/bin".to_string())]);
    }

    #[test]
    fn command_keeps_the_script_path_before_the_settings_arguments() {
        let settings = ServerSettings::from_json(r#"{"binary": {"arguments": ["--verbose"]}}"#);
        let command = settings.command(
            "/opt/zed/node".to_string(),
            vec!["/work/tdm-lsp-1019a4e.mjs".to_string()],
            Vec::new(),
        );
        assert_eq!(
            command.args,
            vec!["/work/tdm-lsp-1019a4e.mjs", "--verbose"]
        );
    }

    #[test]
    fn command_without_settings_arguments_keeps_the_base_arguments() {
        let settings = ServerSettings::from_json("{}");
        let command = settings.command(
            "/opt/zed/node".to_string(),
            vec!["/work/tdm-lsp-1019a4e.mjs".to_string()],
            Vec::new(),
        );
        assert_eq!(command.args, vec!["/work/tdm-lsp-1019a4e.mjs"]);
    }
}
