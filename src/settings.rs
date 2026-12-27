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
    env: Vec<(String, String)>,
    pub initialization_options: Option<zed::serde_json::Value>,
    pub settings: Option<zed::serde_json::Value>,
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
        let mut env: Vec<(String, String)> = binary
            .and_then(|binary| binary.env.clone())
            .map(|env| env.into_iter().collect())
            .unwrap_or_default();
        env.sort_by(|left, right| left.0.cmp(&right.0));
        ServerSettings {
            binary_path,
            arguments,
            env,
            initialization_options: lsp.initialization_options.clone(),
            settings: lsp.settings.clone(),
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

    /// The `binary.arguments` list, when the user set one. Zed replaces the
    /// server command's arguments with this list, so the extension only needs
    /// it to refuse the downloaded server, whose script path would be dropped.
    pub fn arguments(&self) -> &[String] {
        &self.arguments
    }

    /// Builds the server command: the settings' arguments are appended after
    /// the base arguments (the script path for the downloaded server) and
    /// their environment overrides the shell environment.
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
            env: merge_env(env, &self.env),
        }
    }
}

/// Merges `binary.env` over the shell environment: an override replaces the
/// entry with the same key, and every other variable is kept.
pub fn merge_env(
    base: Vec<(String, String)>,
    overrides: &[(String, String)],
) -> Vec<(String, String)> {
    let mut merged = base;
    for (key, value) in overrides {
        merged.retain(|(existing, _)| existing != key);
        merged.push((key.clone(), value.clone()));
    }
    merged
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
    fn arguments_accessor_returns_the_settings_list() {
        let settings =
            ServerSettings::from_json(r#"{"binary": {"arguments": ["--stdio", "--verbose"]}}"#);
        assert_eq!(settings.arguments(), ["--stdio", "--verbose"]);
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

    fn env(pairs: &[(&str, &str)]) -> Vec<(String, String)> {
        pairs
            .iter()
            .map(|(key, value)| (key.to_string(), value.to_string()))
            .collect()
    }

    #[test]
    fn binary_env_is_read_as_sorted_pairs() {
        let settings = ServerSettings::from_json(
            r#"{"binary": {"env": {"TANDEM_BIN": "/opt/tandem", "PATH": "/usr/bin"}}}"#,
        );
        assert_eq!(
            settings.env,
            env(&[("PATH", "/usr/bin"), ("TANDEM_BIN", "/opt/tandem")])
        );
    }

    #[test]
    fn command_merges_binary_env_over_the_shell_environment() {
        let settings =
            ServerSettings::from_json(r#"{"binary": {"env": {"TANDEM_BIN": "/opt/tandem"}}}"#);
        let command = settings.command(
            "/usr/bin/tdm-lsp".to_string(),
            Vec::new(),
            env(&[("PATH", "/usr/bin"), ("TANDEM_BIN", "/usr/local/bin/tandem")]),
        );
        assert_eq!(
            command.env,
            env(&[("PATH", "/usr/bin"), ("TANDEM_BIN", "/opt/tandem")])
        );
    }

    #[test]
    fn merge_env_replaces_the_existing_key_once() {
        let merged = merge_env(
            env(&[("PATH", "/usr/bin"), ("TANDEM_BIN", "/old")]),
            &env(&[("TANDEM_BIN", "/new")]),
        );
        assert_eq!(
            merged,
            env(&[("PATH", "/usr/bin"), ("TANDEM_BIN", "/new")])
        );
    }

    #[test]
    fn merge_env_keeps_the_base_when_there_are_no_overrides() {
        let base = env(&[("PATH", "/usr/bin")]);
        assert_eq!(merge_env(base.clone(), &[]), base);
    }

    #[test]
    fn initialization_options_and_settings_are_kept_as_json() {
        let settings = ServerSettings::from_json(
            r#"{"initialization_options": {"format_on_save": true}, "settings": {"tandem": {"lint": false}}}"#,
        );
        assert_eq!(
            settings.initialization_options,
            Some(zed::serde_json::json!({"format_on_save": true}))
        );
        assert_eq!(
            settings.settings,
            Some(zed::serde_json::json!({"tandem": {"lint": false}}))
        );
    }

    #[test]
    fn empty_settings_leave_the_handshake_json_unset() {
        let settings = ServerSettings::from_json("{}");
        assert_eq!(settings, ServerSettings::default());
        assert_eq!(settings.initialization_options, None);
        assert_eq!(settings.settings, None);
    }

    #[test]
    fn from_lsp_settings_reads_the_typed_fields() {
        let lsp = LspSettings {
            binary: Some(zed::settings::CommandSettings {
                path: Some("/opt/tdm/tdm-lsp".to_string()),
                arguments: Some(vec!["--stdio".to_string()]),
                env: Some(std::collections::HashMap::from([(
                    "TANDEM_BIN".to_string(),
                    "/opt/tandem".to_string(),
                )])),
            }),
            initialization_options: Some(zed::serde_json::json!({"format_on_save": true})),
            settings: Some(zed::serde_json::json!({"tandem": {"lint": false}})),
        };
        let settings = ServerSettings::from_lsp_settings(&lsp);
        assert_eq!(settings.binary_path(), Some("/opt/tdm/tdm-lsp"));
        assert_eq!(settings.arguments, vec!["--stdio"]);
        assert_eq!(settings.env, env(&[("TANDEM_BIN", "/opt/tandem")]));
        assert_eq!(
            settings.initialization_options,
            Some(zed::serde_json::json!({"format_on_save": true}))
        );
        assert_eq!(
            settings.settings,
            Some(zed::serde_json::json!({"tandem": {"lint": false}}))
        );
    }

    #[test]
    fn malformed_settings_are_treated_as_no_settings() {
        assert_eq!(ServerSettings::from_json("{not json"), ServerSettings::default());
        assert_eq!(ServerSettings::from_json("[]"), ServerSettings::default());
        assert_eq!(ServerSettings::from_json("null"), ServerSettings::default());
    }

    #[test]
    fn unknown_fields_are_ignored() {
        let settings = ServerSettings::from_json(
            r#"{"binary": {"path": "/opt/tdm/tdm-lsp"}, "unknown": true}"#,
        );
        assert_eq!(settings.binary_path(), Some("/opt/tdm/tdm-lsp"));
    }

    #[test]
    fn a_null_binary_section_is_no_settings() {
        let settings = ServerSettings::from_json(r#"{"binary": null}"#);
        assert_eq!(settings, ServerSettings::default());
    }

    #[test]
    fn empty_arguments_and_env_are_empty() {
        let settings = ServerSettings::from_json(r#"{"binary": {"arguments": [], "env": {}}}"#);
        assert!(settings.arguments.is_empty());
        assert!(settings.env.is_empty());
    }

    #[test]
    fn command_without_settings_keeps_the_shell_environment() {
        let settings = ServerSettings::from_json("{}");
        let shell = env(&[("PATH", "/usr/bin"), ("TANDEM_BIN", "/usr/local/bin/tandem")]);
        let command = settings.command("/usr/bin/tdm-lsp".to_string(), Vec::new(), shell.clone());
        assert_eq!(command.env, shell);
        assert!(command.args.is_empty());
    }

    #[test]
    fn merge_env_applies_every_override() {
        let merged = merge_env(
            env(&[("PATH", "/usr/bin"), ("HOME", "/home/arti")]),
            &env(&[("TANDEM_BIN", "/opt/tandem"), ("HOME", "/tmp/home")]),
        );
        assert_eq!(
            merged,
            env(&[
                ("PATH", "/usr/bin"),
                ("TANDEM_BIN", "/opt/tandem"),
                ("HOME", "/tmp/home"),
            ])
        );
    }
}
