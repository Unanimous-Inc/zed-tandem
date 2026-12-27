use settings::ServerSettings;
use zed_extension_api::{self as zed, LanguageServerId, Result, Worktree};

mod settings;
mod sha256;

const BINARY_NAME: &str = "tdm-lsp";
const ENV_OVERRIDE: &str = "TANDEM_LSP";
const COMPILER_NAME: &str = "tandem";
const COMPILER_ENV: &str = "TANDEM_BIN";
const NODE_NAME: &str = "node";

/// The commit of Unanimous-Inc/tandem.nvim whose `bin/tdm-lsp.mjs` the
/// extension downloads when no `tdm-lsp` is on PATH. Pinned to a commit so the
/// server cannot change under an installed extension; bump it together with
/// the README.
const TANDEM_NVIM_REV: &str = "df8127d108a876590ee88c2ccba3f3e93ba7dabd";

/// The SHA-256 of `bin/tdm-lsp.mjs` at the pinned tandem.nvim commit. The
/// extension refuses a download that does not match it, so a changed or
/// truncated file cannot run as the server.
const TANDEM_NVIM_SHA256: &str = "900d017f11f5b43439bf25f6a9d607658ed9fe82c8c93f313d55443aaf228846";

/// The Tandem compiler release the extension's grammar, queries and pinned
/// `tdm-lsp` are documented against. The provisioned server parses `tandem
/// check`, `tandem lint` and `tandem fmt` output, so a compiler from another
/// release is refused with both versions named.
const TANDEM_VERSION: &str = "4.13.0";

/// The pinned server: the tandem.nvim commit and the SHA-256 of its
/// `bin/tdm-lsp.mjs`. Both are checked before the script runs.
struct ServerPin<'a> {
    rev: &'a str,
    sha256: &'a str,
}

const SERVER_PIN: ServerPin<'static> = ServerPin {
    rev: TANDEM_NVIM_REV,
    sha256: TANDEM_NVIM_SHA256,
};

/// Tandem's language server is `tdm-lsp`, a small stdio server that asks the
/// compiler for its diagnostics (`tandem check`, `tandem lint`) and its layout
/// (`tandem fmt`). It ships with Unanimous-Inc/tandem.nvim's `bin/`, which
/// scripts/install.fish links into ~/.local/bin, so the extension looks for it
/// on PATH and lets `TANDEM_LSP` name a copy somewhere else. When neither
/// finds one, it downloads `bin/tdm-lsp.mjs` from tandem.nvim at the pinned
/// commit into its working directory and runs it with Node.
struct TandemExtension;

impl zed::Extension for TandemExtension {
    fn new() -> Self {
        TandemExtension
    }

    fn language_server_command(
        &mut self,
        language_server_id: &LanguageServerId,
        worktree: &Worktree,
    ) -> Result<zed::Command> {
        let shell_env = worktree.shell_env();
        let settings = ServerSettings::for_worktree(worktree);
        let env = server_env(&shell_env, |name| worktree.which(name));

        if let Ok(command) = resolve_command(&settings, &shell_env, |name| worktree.which(name)) {
            return Ok(settings.command(command, Vec::new(), env));
        }

        check_compiler_version(&mut ZedVersionHost, &env)?;
        let script = provision_server(&mut ZedHost { language_server_id }, &SERVER_PIN)?;
        let node = node_for_script(zed::node_binary_path().ok(), |name| worktree.which(name))
            .ok_or_else(no_node_message)?;
        downloaded_command(&settings, node, script, env)
    }

    /// `lsp.tdm-lsp.initialization_options`, passed to the server in
    /// `initialize`.
    fn language_server_initialization_options(
        &mut self,
        _language_server_id: &LanguageServerId,
        worktree: &Worktree,
    ) -> Result<Option<zed::serde_json::Value>> {
        Ok(ServerSettings::for_worktree(worktree).initialization_options)
    }

    /// `lsp.tdm-lsp.settings`, returned as the server's workspace
    /// configuration: Zed answers `workspace/configuration` with it and sends
    /// it in `workspace/didChangeConfiguration`.
    fn language_server_workspace_configuration(
        &mut self,
        _language_server_id: &LanguageServerId,
        worktree: &Worktree,
    ) -> Result<Option<zed::serde_json::Value>> {
        Ok(ServerSettings::for_worktree(worktree).settings)
    }
}

/// Picks the server command: `lsp.tdm-lsp.binary.path` when it names one,
/// otherwise `TANDEM_LSP`, otherwise the first `tdm-lsp` on the worktree's
/// PATH. `which` is a parameter so the rule can be tested without a running
/// Zed.
fn resolve_command(
    settings: &ServerSettings,
    env: &[(String, String)],
    which: impl Fn(&str) -> Option<String>,
) -> Result<String, String> {
    if let Some(path) = settings.binary_path() {
        return Ok(path.to_string());
    }
    if let Some(path) = env_value(env, ENV_OVERRIDE) {
        return Ok(path.to_string());
    }

    which(BINARY_NAME).ok_or_else(missing_server_message)
}

/// The command for the downloaded server: Node runs the script. Zed replaces
/// the command's arguments with `lsp.tdm-lsp.binary.arguments` when that list
/// is set, which would drop the script path and leave Node with nothing to
/// run, so a non-empty list is refused with the reason and the fix instead of
/// letting the server fail to start.
fn downloaded_command(
    settings: &ServerSettings,
    node: String,
    script: String,
    env: Vec<(String, String)>,
) -> Result<zed::Command, String> {
    if !settings.arguments().is_empty() {
        return Err(format!(
            "lsp.tdm-lsp.binary.arguments cannot be used with the downloaded server: \
             Zed replaces the server command's arguments with that list, which would drop \
             the script path {script}. Install {BINARY_NAME} on PATH or set \
             lsp.tdm-lsp.binary.path to a server that takes arguments."
        ));
    }
    Ok(zed::Command {
        command: node,
        args: vec![script],
        env,
    })
}

/// Reads the compiler version from `tandem --version`, which prints
/// `tandem 4.13.0`. Accepts a leading `v` and a pre-release or build suffix;
/// returns the version token.
fn parse_compiler_version(output: &str) -> Option<&str> {
    for line in output.lines() {
        for token in line.split_whitespace() {
            let version = token.strip_prefix('v').unwrap_or(token);
            if is_release_version(version) {
                return Some(version);
            }
        }
    }
    None
}

/// Whether a token is `major.minor.patch` with an optional `-suffix` or
/// `+suffix`.
fn is_release_version(token: &str) -> bool {
    let core = token
        .split(|c| c == '-' || c == '+')
        .next()
        .unwrap_or(token);
    let mut parts = core.split('.');
    let (Some(major), Some(minor), Some(patch), None) =
        (parts.next(), parts.next(), parts.next(), parts.next())
    else {
        return false;
    };
    [major, minor, patch]
        .iter()
        .all(|part| !part.is_empty() && part.chars().all(|c| c.is_ascii_digit()))
}

/// The host operation the compiler version check needs, so the rule can be
/// tested without a running Zed.
trait VersionHost {
    fn compiler_version(&mut self, compiler: &str) -> Result<String, String>;
}

/// The real host: runs `<compiler> --version` through the extension API.
struct ZedVersionHost;

impl VersionHost for ZedVersionHost {
    fn compiler_version(&mut self, compiler: &str) -> Result<String, String> {
        let output = zed::process::Command::new(compiler)
            .arg("--version")
            .output()
            .map_err(|error| format!("cannot run `{compiler} --version`: {error}"))?;
        let stdout = String::from_utf8_lossy(&output.stdout).trim().to_string();
        let stderr = String::from_utf8_lossy(&output.stderr).trim().to_string();
        if output.status != Some(0) {
            let detail = if stderr.is_empty() { stdout } else { stderr };
            return Err(format!(
                "`{compiler} --version` failed (status {:?}): {detail}",
                output.status
            ));
        }
        Ok(if stdout.is_empty() { stderr } else { stdout })
    }
}

/// Refuses a compiler whose reported version is not the Tandem release the
/// provisioned server was written for. The compiler is the one `server_env`
/// resolved: `TANDEM_BIN` from the shell environment, otherwise `tandem` on
/// the worktree's PATH. When no compiler is found the check is skipped,
/// because `tdm-lsp` has its own fallback locations.
fn check_compiler_version(
    host: &mut impl VersionHost,
    env: &[(String, String)],
) -> Result<(), String> {
    let Some(compiler) = env_value(env, COMPILER_ENV) else {
        return Ok(());
    };
    let output = host.compiler_version(compiler)?;
    let Some(found) = parse_compiler_version(&output) else {
        return Err(format!(
            "cannot read the Tandem compiler version from `{compiler} --version` (got {output:?}); \
             the extension's tdm-lsp is provisioned for Tandem {TANDEM_VERSION}"
        ));
    };
    if found != TANDEM_VERSION {
        return Err(format!(
            "Tandem {found} is not the compiler this extension's tdm-lsp was provisioned for \
             (Tandem {TANDEM_VERSION}): install Tandem {TANDEM_VERSION}, or install tdm-lsp \
             yourself and put it on PATH or set {ENV_OVERRIDE} so the extension uses your server"
        ));
    }
    Ok(())
}

/// The environment handed to the server: the worktree's shell environment,
/// which is where the user's PATH lives (Zed spawns language servers without
/// it), plus `TANDEM_BIN` when `tandem` is on that PATH and the user has not
/// set it. `tdm-lsp` shells out to `tandem check`, `tandem lint` and
/// `tandem fmt`, so without this a GUI-launched Zed cannot find the compiler.
fn server_env(
    shell_env: &[(String, String)],
    which: impl Fn(&str) -> Option<String>,
) -> Vec<(String, String)> {
    let mut env = shell_env.to_vec();
    if env_value(&env, COMPILER_ENV).is_none() {
        if let Some(compiler) = which(COMPILER_NAME) {
            env.push((COMPILER_ENV.to_string(), compiler));
        }
    }
    env
}

/// Where the provisioned server script comes from: `bin/tdm-lsp.mjs` at the
/// pinned tandem.nvim commit, read from the repository's raw content host.
fn server_url(rev: &str) -> String {
    format!("https://raw.githubusercontent.com/Unanimous-Inc/tandem.nvim/{rev}/bin/tdm-lsp.mjs")
}

/// The name the downloaded script is kept under in the extension's working
/// directory. The short commit keeps a bumped pin from reusing an older file.
fn server_file(rev: &str) -> String {
    format!("tdm-lsp-{}.mjs", &rev[..7.min(rev.len())])
}

/// The installation status the extension reports while provisioning. The real
/// host maps it onto Zed's status; the tests record it.
#[derive(Debug, PartialEq)]
enum Status {
    Downloading,
    Failed(String),
    None,
}

/// The host operations provisioning needs, so the download, checksum and
/// cache rules can be tested without a running Zed.
trait ProvisionHost {
    fn exists(&self, path: &str) -> bool;
    fn download(&mut self, url: &str, path: &str) -> Result<(), String>;
    fn read(&self, path: &str) -> Result<Vec<u8>, String>;
    fn rename(&mut self, from: &str, to: &str) -> Result<(), String>;
    fn remove(&mut self, path: &str) -> Result<(), String>;
    fn work_dir(&self) -> Result<String, String>;
    fn set_status(&mut self, status: Status);
}

/// The real host: the extension's working directory and the Zed extension API.
struct ZedHost<'a> {
    language_server_id: &'a LanguageServerId,
}

impl ProvisionHost for ZedHost<'_> {
    fn exists(&self, path: &str) -> bool {
        std::fs::metadata(path).is_ok_and(|stat| stat.is_file())
    }

    fn download(&mut self, url: &str, path: &str) -> Result<(), String> {
        zed::download_file(url, path, zed::DownloadedFileType::Uncompressed)
    }

    fn read(&self, path: &str) -> Result<Vec<u8>, String> {
        std::fs::read(path).map_err(|error| error.to_string())
    }

    fn rename(&mut self, from: &str, to: &str) -> Result<(), String> {
        std::fs::rename(from, to)
            .map_err(|error| format!("cannot move the downloaded server into place: {error}"))
    }

    fn remove(&mut self, path: &str) -> Result<(), String> {
        std::fs::remove_file(path).map_err(|error| error.to_string())
    }

    fn work_dir(&self) -> Result<String, String> {
        std::env::current_dir()
            .map(|path| path.to_string_lossy().into_owned())
            .map_err(|error| error.to_string())
    }

    fn set_status(&mut self, status: Status) {
        let status = match status {
            Status::Downloading => zed::LanguageServerInstallationStatus::Downloading,
            Status::Failed(reason) => zed::LanguageServerInstallationStatus::Failed(reason),
            Status::None => zed::LanguageServerInstallationStatus::None,
        };
        zed::set_language_server_installation_status(self.language_server_id, &status);
    }
}

/// Downloads `bin/tdm-lsp.mjs` from tandem.nvim at the pinned commit into the
/// extension's working directory and returns its absolute path. The file is
/// kept between runs, so the download happens once per pinned commit; it is
/// checked against the pinned SHA-256 and moved into place only after the
/// whole script arrived, so a failed or changed download is retried on the
/// next start instead of leaving a broken server.
fn provision_server(host: &mut impl ProvisionHost, pin: &ServerPin) -> Result<String, String> {
    let file = server_file(pin.rev);
    if !host.exists(&file) {
        host.set_status(Status::Downloading);
        let url = server_url(pin.rev);
        let partial = format!("{file}.download");
        let downloaded = host
            .download(&url, &partial)
            .and_then(|()| verify_download(host, &partial, pin.sha256))
            .and_then(|()| host.rename(&partial, &file));
        if let Err(error) = downloaded {
            let _ = host.remove(&partial);
            host.set_status(Status::Failed(error.clone()));
            return Err(format!(
                "{BINARY_NAME} is not on PATH and downloading it from Unanimous-Inc/tandem.nvim \
                 failed ({error}): {}",
                install_hint()
            ));
        }
        host.set_status(Status::None);
    }

    let work_dir = host
        .work_dir()
        .map_err(|error| format!("cannot locate the extension's working directory: {error}"))?;
    Ok(std::path::Path::new(&work_dir)
        .join(&file)
        .to_string_lossy()
        .into_owned())
}

/// Checks the downloaded script against the pinned digest before it is moved
/// into place. A mismatch is refused, naming both digests.
fn verify_download(host: &impl ProvisionHost, path: &str, expected: &str) -> Result<(), String> {
    let bytes = host
        .read(path)
        .map_err(|error| format!("cannot read the downloaded server: {error}"))?;
    let actual = sha256::hex(&bytes);
    if actual != expected {
        return Err(format!(
            "checksum mismatch for the downloaded server: expected {expected}, got {actual}"
        ));
    }
    Ok(())
}

fn env_value<'a>(env: &'a [(String, String)], name: &str) -> Option<&'a str> {
    env.iter()
        .rev()
        .find(|(key, _)| key == name)
        .map(|(_, value)| value.trim())
        .filter(|value| !value.is_empty())
}

/// Picks the Node runtime for the provisioned script: Zed's own Node when the
/// host has one, otherwise `node` from the worktree's PATH. Zed's Node is
/// preferred because a GUI-launched Zed often has a PATH without nvm or
/// Homebrew's bin directory.
fn node_for_script(
    zed_node: Option<String>,
    which: impl Fn(&str) -> Option<String>,
) -> Option<String> {
    zed_node
        .filter(|path| !path.trim().is_empty())
        .or_else(|| which(NODE_NAME))
}

fn install_hint() -> String {
    format!(
        "install {BINARY_NAME} from Unanimous-Inc/tandem.nvim \
         (scripts/install.fish links it into ~/.local/bin), put it on PATH, or set \
         {ENV_OVERRIDE} to its path"
    )
}

fn missing_server_message() -> String {
    format!("{BINARY_NAME} is not on PATH: {}", install_hint())
}

fn no_node_message() -> String {
    format!(
        "{BINARY_NAME} is not on PATH and the downloaded server needs Node, which was not found: \
         install Node, or {}",
        install_hint()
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
    fn binary_path_wins_over_override_and_path() {
        let settings = ServerSettings::from_json(r#"{"binary": {"path": "/opt/tdm/tdm-lsp"}}"#);
        let found = resolve_command(
            &settings,
            &env(&[("TANDEM_LSP", "/usr/bin/tdm-lsp")]),
            |_| Some("/usr/bin/tdm-lsp".to_string()),
        );
        assert_eq!(found.as_deref(), Ok("/opt/tdm/tdm-lsp"));
    }

    #[test]
    fn override_wins_over_path() {
        let found = resolve_command(
            &ServerSettings::default(),
            &env(&[("TANDEM_LSP", "/opt/tdm/tdm-lsp")]),
            |_| Some("/usr/bin/tdm-lsp".to_string()),
        );
        assert_eq!(found.as_deref(), Ok("/opt/tdm/tdm-lsp"));
    }

    #[test]
    fn blank_override_falls_through_to_path() {
        let found = resolve_command(
            &ServerSettings::default(),
            &env(&[("TANDEM_LSP", "   ")]),
            |_| Some("/usr/bin/tdm-lsp".to_string()),
        );
        assert_eq!(found.as_deref(), Ok("/usr/bin/tdm-lsp"));
    }

    #[test]
    fn path_lookup_asks_for_tdm_lsp() {
        let found = resolve_command(&ServerSettings::default(), &[], |name| {
            assert_eq!(name, "tdm-lsp");
            Some("/home/arti/.local/bin/tdm-lsp".to_string())
        });
        assert_eq!(found.as_deref(), Ok("/home/arti/.local/bin/tdm-lsp"));
    }

    #[test]
    fn missing_server_names_the_install_and_the_override() {
        let error = resolve_command(&ServerSettings::default(), &[], |_| None).unwrap_err();
        assert!(error.contains("tdm-lsp"), "{error}");
        assert!(error.contains("tandem.nvim"), "{error}");
        assert!(error.contains("TANDEM_LSP"), "{error}");
    }

    #[test]
    fn last_override_wins() {
        let found = resolve_command(
            &ServerSettings::default(),
            &env(&[("TANDEM_LSP", "/first"), ("TANDEM_LSP", "/second")]),
            |_| None,
        );
        assert_eq!(found.as_deref(), Ok("/second"));
    }

    #[test]
    fn server_env_passes_the_shell_environment_through() {
        let shell = env(&[("PATH", "/usr/bin:/bin"), ("HOME", "/home/arti")]);
        let result = server_env(&shell, |_| None);
        assert_eq!(result, shell);
    }

    #[test]
    fn server_env_sets_tandem_bin_when_the_compiler_is_on_path() {
        let result = server_env(&env(&[("PATH", "/usr/bin")]), |name| {
            assert_eq!(name, "tandem");
            Some("/home/arti/.local/bin/tandem".to_string())
        });
        assert_eq!(
            env_value(&result, "TANDEM_BIN"),
            Some("/home/arti/.local/bin/tandem")
        );
    }

    #[test]
    fn server_env_keeps_a_user_tandem_bin() {
        let result = server_env(&env(&[("TANDEM_BIN", "/opt/tandem")]), |_| {
            Some("/usr/bin/tandem".to_string())
        });
        assert_eq!(env_value(&result, "TANDEM_BIN"), Some("/opt/tandem"));
        assert_eq!(
            result
                .iter()
                .filter(|(key, _)| key == "TANDEM_BIN")
                .count(),
            1
        );
    }

    #[test]
    fn server_env_leaves_tandem_bin_unset_without_a_compiler() {
        let result = server_env(&env(&[("PATH", "/usr/bin")]), |_| None);
        assert_eq!(env_value(&result, "TANDEM_BIN"), None);
    }

    #[test]
    fn downloaded_command_runs_the_script_with_node() {
        let settings = ServerSettings::default();
        let command = downloaded_command(
            &settings,
            "/usr/bin/node".to_string(),
            "/work/tandem/tdm-lsp-1019a4e.mjs".to_string(),
            env(&[("PATH", "/usr/bin"), ("TANDEM_BIN", "/usr/bin/tandem")]),
        )
        .unwrap();
        assert_eq!(command.command, "/usr/bin/node");
        assert_eq!(command.args, vec!["/work/tandem/tdm-lsp-1019a4e.mjs"]);
        assert_eq!(
            env_value(&command.env, "TANDEM_BIN"),
            Some("/usr/bin/tandem")
        );
    }

    #[test]
    fn downloaded_command_refuses_binary_arguments() {
        let settings = ServerSettings::from_json(r#"{"binary": {"arguments": ["--stdio"]}}"#);
        let error = downloaded_command(
            &settings,
            "/usr/bin/node".to_string(),
            "/work/tandem/tdm-lsp-1019a4e.mjs".to_string(),
            Vec::new(),
        )
        .unwrap_err();
        assert!(error.contains("lsp.tdm-lsp.binary.arguments"), "{error}");
        assert!(error.contains("downloaded server"), "{error}");
        assert!(error.contains("/work/tandem/tdm-lsp-1019a4e.mjs"), "{error}");
        assert!(error.contains("PATH"), "{error}");
        assert!(error.contains("lsp.tdm-lsp.binary.path"), "{error}");
    }

    #[test]
    fn downloaded_command_allows_empty_binary_arguments() {
        let settings = ServerSettings::from_json(r#"{"binary": {"arguments": []}}"#);
        let command = downloaded_command(
            &settings,
            "/usr/bin/node".to_string(),
            "/work/tandem/tdm-lsp-1019a4e.mjs".to_string(),
            Vec::new(),
        )
        .unwrap();
        assert_eq!(command.args, vec!["/work/tandem/tdm-lsp-1019a4e.mjs"]);
    }

    #[test]
    fn the_pinned_compiler_version_is_a_release() {
        assert!(is_release_version(TANDEM_VERSION), "{TANDEM_VERSION}");
    }

    #[test]
    fn parse_compiler_version_reads_tandem_version() {
        assert_eq!(parse_compiler_version("tandem 4.13.0\n"), Some("4.13.0"));
    }

    #[test]
    fn parse_compiler_version_accepts_a_v_prefix_and_capital() {
        assert_eq!(parse_compiler_version("Tandem v4.13.0"), Some("4.13.0"));
    }

    #[test]
    fn parse_compiler_version_keeps_a_prerelease_suffix() {
        assert_eq!(
            parse_compiler_version("tandem 4.13.0-rc1"),
            Some("4.13.0-rc1")
        );
    }

    #[test]
    fn parse_compiler_version_rejects_non_versions() {
        assert_eq!(parse_compiler_version(""), None);
        assert_eq!(parse_compiler_version("tandem"), None);
        assert_eq!(parse_compiler_version("tandem 4.13"), None);
        assert_eq!(parse_compiler_version("tandem 4.13.0.1"), None);
    }

    struct FakeVersionHost {
        output: Result<String, String>,
        compilers: Vec<String>,
    }

    impl FakeVersionHost {
        fn new(output: Result<&str, &str>) -> Self {
            FakeVersionHost {
                output: output.map(str::to_string).map_err(str::to_string),
                compilers: Vec::new(),
            }
        }
    }

    impl VersionHost for FakeVersionHost {
        fn compiler_version(&mut self, compiler: &str) -> Result<String, String> {
            self.compilers.push(compiler.to_string());
            self.output.clone()
        }
    }

    #[test]
    fn check_compiler_version_accepts_the_pinned_release() {
        let mut host = FakeVersionHost::new(Ok("tandem 4.13.0\n"));
        let env = env(&[("TANDEM_BIN", "/opt/tandem/bin/tandem")]);
        assert_eq!(check_compiler_version(&mut host, &env), Ok(()));
        assert_eq!(host.compilers, vec!["/opt/tandem/bin/tandem"]);
    }

    #[test]
    fn check_compiler_version_refuses_a_newer_release() {
        let mut host = FakeVersionHost::new(Ok("tandem 4.14.0\n"));
        let env = env(&[("TANDEM_BIN", "/opt/tandem/bin/tandem")]);
        let error = check_compiler_version(&mut host, &env).unwrap_err();
        assert!(error.contains("4.14.0"), "{error}");
        assert!(error.contains("4.13.0"), "{error}");
        assert!(error.contains("TANDEM_LSP"), "{error}");
        assert!(error.contains("PATH"), "{error}");
    }

    #[test]
    fn check_compiler_version_refuses_an_older_release() {
        let mut host = FakeVersionHost::new(Ok("tandem 4.12.0\n"));
        let env = env(&[("TANDEM_BIN", "/opt/tandem/bin/tandem")]);
        let error = check_compiler_version(&mut host, &env).unwrap_err();
        assert!(error.contains("4.12.0"), "{error}");
        assert!(error.contains("4.13.0"), "{error}");
    }

    #[test]
    fn check_compiler_version_skips_without_a_compiler() {
        let mut host = FakeVersionHost::new(Ok("tandem 4.14.0\n"));
        assert_eq!(check_compiler_version(&mut host, &[]), Ok(()));
        assert!(host.compilers.is_empty());
    }

    #[test]
    fn check_compiler_version_reports_a_failed_command() {
        let mut host =
            FakeVersionHost::new(Err("cannot run `/opt/tandem --version`: permission denied"));
        let env = env(&[("TANDEM_BIN", "/opt/tandem")]);
        let error = check_compiler_version(&mut host, &env).unwrap_err();
        assert!(error.contains("/opt/tandem"), "{error}");
        assert!(error.contains("permission denied"), "{error}");
    }

    #[test]
    fn check_compiler_version_reports_unreadable_output() {
        let mut host = FakeVersionHost::new(Ok("tandem (development build)"));
        let env = env(&[("TANDEM_BIN", "/opt/tandem")]);
        let error = check_compiler_version(&mut host, &env).unwrap_err();
        assert!(
            error.contains("cannot read the Tandem compiler version"),
            "{error}"
        );
        assert!(error.contains("4.13.0"), "{error}");
    }

    #[test]
    fn the_server_pin_is_a_full_commit_sha() {
        assert_eq!(TANDEM_NVIM_REV.len(), 40);
        assert!(
            TANDEM_NVIM_REV.chars().all(|c| c.is_ascii_hexdigit()),
            "{TANDEM_NVIM_REV}"
        );
    }

    #[test]
    fn the_server_digest_is_a_full_sha256() {
        assert_eq!(TANDEM_NVIM_SHA256.len(), 64);
        assert!(
            TANDEM_NVIM_SHA256
                .chars()
                .all(|c| c.is_ascii_digit() || ('a'..='f').contains(&c)),
            "{TANDEM_NVIM_SHA256}"
        );
    }

    #[test]
    fn server_url_reads_the_pinned_commit_from_tandem_nvim() {
        let url = server_url(TANDEM_NVIM_REV);
        assert_eq!(
            url,
            format!(
                "https://raw.githubusercontent.com/Unanimous-Inc/tandem.nvim/{TANDEM_NVIM_REV}/bin/tdm-lsp.mjs"
            )
        );
    }

    #[test]
    fn server_file_is_named_after_the_pinned_commit() {
        let file = server_file(TANDEM_NVIM_REV);
        assert_eq!(file, format!("tdm-lsp-{}.mjs", &TANDEM_NVIM_REV[..7]));
        assert!(file.ends_with(".mjs"), "{file}");
    }

    #[test]
    fn node_for_script_prefers_zeds_node() {
        let node = node_for_script(Some("/opt/zed/node".to_string()), |_| {
            Some("/usr/bin/node".to_string())
        });
        assert_eq!(node.as_deref(), Some("/opt/zed/node"));
    }

    #[test]
    fn node_for_script_falls_back_to_node_on_path() {
        let node = node_for_script(None, |name| {
            assert_eq!(name, "node");
            Some("/usr/bin/node".to_string())
        });
        assert_eq!(node.as_deref(), Some("/usr/bin/node"));
    }

    #[test]
    fn node_for_script_ignores_a_blank_zed_node() {
        let node = node_for_script(Some("   ".to_string()), |_| {
            Some("/usr/bin/node".to_string())
        });
        assert_eq!(node.as_deref(), Some("/usr/bin/node"));
    }

    #[test]
    fn node_for_script_reports_a_missing_runtime() {
        assert_eq!(node_for_script(None, |_| None), None);
    }

    #[test]
    fn no_node_message_names_node_and_the_install_hint() {
        let message = no_node_message();
        assert!(message.contains("Node"), "{message}");
        assert!(message.contains("tdm-lsp"), "{message}");
        assert!(message.contains("tandem.nvim"), "{message}");
        assert!(message.contains("TANDEM_LSP"), "{message}");
    }

    const FAKE_REV: &str = "0123456789abcdef0123456789abcdef01234567";
    const FAKE_SCRIPT: &[u8] = b"// a fake tdm-lsp\n";

    struct FakeHost {
        files: std::collections::HashMap<String, Vec<u8>>,
        release: Result<Vec<u8>, String>,
        work_dir: Result<String, String>,
        rename_error: Option<String>,
        write_on_download: bool,
        downloads: Vec<String>,
        statuses: Vec<Status>,
    }

    impl FakeHost {
        fn new(release: &[u8]) -> Self {
            FakeHost {
                files: std::collections::HashMap::new(),
                release: Ok(release.to_vec()),
                work_dir: Ok("/work/tandem".to_string()),
                rename_error: None,
                write_on_download: true,
                downloads: Vec::new(),
                statuses: Vec::new(),
            }
        }

        fn with_file(mut self, path: &str, bytes: &[u8]) -> Self {
            self.files.insert(path.to_string(), bytes.to_vec());
            self
        }
    }

    impl ProvisionHost for FakeHost {
        fn exists(&self, path: &str) -> bool {
            self.files.contains_key(path)
        }

        fn download(&mut self, url: &str, path: &str) -> Result<(), String> {
            self.downloads.push(url.to_string());
            match &self.release {
                Ok(bytes) => {
                    if self.write_on_download {
                        self.files.insert(path.to_string(), bytes.clone());
                    }
                    Ok(())
                }
                Err(error) => Err(error.clone()),
            }
        }

        fn read(&self, path: &str) -> Result<Vec<u8>, String> {
            self.files
                .get(path)
                .cloned()
                .ok_or_else(|| format!("no such file: {path}"))
        }

        fn rename(&mut self, from: &str, to: &str) -> Result<(), String> {
            if let Some(error) = &self.rename_error {
                return Err(error.clone());
            }
            let bytes = self
                .files
                .remove(from)
                .ok_or_else(|| format!("no such file: {from}"))?;
            self.files.insert(to.to_string(), bytes);
            Ok(())
        }

        fn remove(&mut self, path: &str) -> Result<(), String> {
            self.files
                .remove(path)
                .map(|_| ())
                .ok_or_else(|| format!("no such file: {path}"))
        }

        fn work_dir(&self) -> Result<String, String> {
            self.work_dir.clone()
        }

        fn set_status(&mut self, status: Status) {
            self.statuses.push(status);
        }
    }

    fn fake_pin(digest: &str) -> ServerPin<'_> {
        ServerPin {
            rev: FAKE_REV,
            sha256: digest,
        }
    }

    #[test]
    fn the_server_pin_holds_the_pinned_commit_and_digest() {
        assert_eq!(SERVER_PIN.rev, TANDEM_NVIM_REV);
        assert_eq!(SERVER_PIN.sha256, TANDEM_NVIM_SHA256);
    }

    #[test]
    fn provision_downloads_the_pinned_release_and_returns_its_path() {
        let digest = sha256::hex(FAKE_SCRIPT);
        let mut host = FakeHost::new(FAKE_SCRIPT);

        let path = provision_server(&mut host, &fake_pin(&digest));

        assert_eq!(path.as_deref(), Ok("/work/tandem/tdm-lsp-0123456.mjs"));
        assert_eq!(host.downloads, vec![server_url(FAKE_REV)]);
        assert_eq!(
            host.files.get("tdm-lsp-0123456.mjs").map(Vec::as_slice),
            Some(FAKE_SCRIPT)
        );
        assert!(!host.files.contains_key("tdm-lsp-0123456.mjs.download"));
        assert_eq!(host.statuses, vec![Status::Downloading, Status::None]);
    }

    #[test]
    fn provision_refuses_a_checksum_mismatch() {
        let digest = sha256::hex(b"the real server");
        let tampered = sha256::hex(b"a tampered server");
        let mut host = FakeHost::new(b"a tampered server");

        let error = provision_server(&mut host, &fake_pin(&digest)).unwrap_err();

        assert!(error.contains("checksum mismatch"), "{error}");
        assert!(error.contains(&digest), "{error}");
        assert!(error.contains(&tampered), "{error}");
        assert!(error.contains("TANDEM_LSP"), "{error}");
        assert!(!host.files.contains_key("tdm-lsp-0123456.mjs"));
        assert!(!host.files.contains_key("tdm-lsp-0123456.mjs.download"));
        assert_eq!(host.statuses.len(), 2);
        assert_eq!(host.statuses[0], Status::Downloading);
        assert!(
            matches!(&host.statuses[1], Status::Failed(reason) if reason.contains("checksum mismatch")),
            "{:?}",
            host.statuses
        );
    }

    #[test]
    fn provision_reuses_a_cached_copy() {
        let digest = sha256::hex(FAKE_SCRIPT);
        let mut host =
            FakeHost::new(b"a different release").with_file("tdm-lsp-0123456.mjs", FAKE_SCRIPT);

        let path = provision_server(&mut host, &fake_pin(&digest));

        assert_eq!(path.as_deref(), Ok("/work/tandem/tdm-lsp-0123456.mjs"));
        assert!(host.downloads.is_empty());
        assert!(host.statuses.is_empty());
    }

    #[test]
    fn provision_retries_after_a_failed_download() {
        let digest = sha256::hex(FAKE_SCRIPT);
        let mut host = FakeHost::new(FAKE_SCRIPT);
        host.release = Err("offline".to_string());

        let error = provision_server(&mut host, &fake_pin(&digest)).unwrap_err();
        assert!(error.contains("offline"), "{error}");
        assert!(error.contains("TANDEM_LSP"), "{error}");
        assert!(!host.files.contains_key("tdm-lsp-0123456.mjs"));
        assert_eq!(host.statuses.len(), 2);
        assert!(
            matches!(&host.statuses[1], Status::Failed(reason) if reason == "offline"),
            "{:?}",
            host.statuses
        );

        host.release = Ok(FAKE_SCRIPT.to_vec());
        let path = provision_server(&mut host, &fake_pin(&digest));

        assert_eq!(path.as_deref(), Ok("/work/tandem/tdm-lsp-0123456.mjs"));
        assert_eq!(host.downloads.len(), 2);
        assert_eq!(
            host.statuses,
            vec![
                Status::Downloading,
                Status::Failed("offline".to_string()),
                Status::Downloading,
                Status::None,
            ]
        );
    }

    #[test]
    fn provision_reports_a_rename_failure() {
        let digest = sha256::hex(FAKE_SCRIPT);
        let mut host = FakeHost::new(FAKE_SCRIPT);
        host.rename_error = Some("disk full".to_string());

        let error = provision_server(&mut host, &fake_pin(&digest)).unwrap_err();

        assert!(error.contains("disk full"), "{error}");
        assert!(error.contains("TANDEM_LSP"), "{error}");
        assert!(!host.files.contains_key("tdm-lsp-0123456.mjs"));
        assert!(!host.files.contains_key("tdm-lsp-0123456.mjs.download"));
    }

    #[test]
    fn provision_reports_a_download_that_writes_nothing() {
        let digest = sha256::hex(FAKE_SCRIPT);
        let mut host = FakeHost::new(FAKE_SCRIPT);
        host.write_on_download = false;

        let error = provision_server(&mut host, &fake_pin(&digest)).unwrap_err();

        assert!(
            error.contains("cannot read the downloaded server"),
            "{error}"
        );
        assert!(!host.files.contains_key("tdm-lsp-0123456.mjs"));
    }

    #[test]
    fn provision_reports_a_missing_work_dir() {
        let digest = sha256::hex(FAKE_SCRIPT);
        let mut host = FakeHost::new(FAKE_SCRIPT);
        host.work_dir = Err("no current directory".to_string());

        let error = provision_server(&mut host, &fake_pin(&digest)).unwrap_err();

        assert!(
            error.contains("cannot locate the extension's working directory"),
            "{error}"
        );
        assert!(error.contains("no current directory"), "{error}");
    }
}

zed::register_extension!(TandemExtension);
