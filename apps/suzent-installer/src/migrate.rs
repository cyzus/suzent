//! Moves a Git-checkout install onto the standard desktop installer.
//!
//! A release opts in by publishing `installer-migration.json` using the
//! versioned rollout schema (`schema: 1`). Empty `{}` or malformed markers fail
//! closed (no migration). Eligible installs are selected deterministically via
//! a local bucket (`0..99` persisted in `~/.suzent/migration-bucket`), gated by
//! platform `rollout_percent`, `min_version`, `exclude_china_mirror`, and the
//! `SUZENT_MIGRATE_INSTALLER=0|1` escape hatch.
//!
//! Download and checksum verification (`prefetch`) run before touching the
//! existing installation so failures can fall back to an ordinary Git update.
//! During installation (`apply`), old launchers, shims, and the old background
//! service are only removed after the new application is successfully
//! installed; on macOS an existing `SUZENT.app` is moved to `.bak` and restored
//! if copying the new bundle fails.

use super::*;

/// Present on a release that moves Git installs to the standard installer.
pub(super) const MARKER: &str = "installer-migration.json";
pub(super) const SUPPORTED_SCHEMA: u32 = 1;
pub(super) const ENV_OVERRIDE: &str = "SUZENT_MIGRATE_INSTALLER";
pub(super) const BUCKET_FILE: &str = "migration-bucket";

#[derive(Debug, Clone, Deserialize, Serialize)]
pub(super) struct MigrationPolicy {
    pub(super) schema: u32,
    #[serde(default)]
    pub(super) min_version: Option<String>,
    #[serde(default = "default_exclude_china_mirror")]
    pub(super) exclude_china_mirror: bool,
    #[serde(default)]
    pub(super) platforms: BTreeMap<String, PlatformRollout>,
}

#[derive(Debug, Clone, Default, Deserialize, Serialize)]
pub(super) struct PlatformRollout {
    #[serde(default)]
    pub(super) rollout_percent: u8,
}

fn default_exclude_china_mirror() -> bool {
    true
}

pub(super) struct PolicyContext<'a> {
    pub(super) env_override: Option<bool>,
    pub(super) china_mode: bool,
    pub(super) platform: &'a str,
    pub(super) current_version: Option<&'a str>,
    pub(super) bucket_path: &'a Path,
}

/// Release bases for metadata (`installer-migration.json`, `SHA256SUMS`).
/// Includes `npm:` in China mode so domestic users can fetch the marker and
/// checksums without relying on direct GitHub access.
fn metadata_bases(tag: &str) -> Vec<String> {
    metadata_bases_for(network::resolved_china_mode(), tag)
}

fn metadata_bases_for(china: bool, tag: &str) -> Vec<String> {
    network::release_bases(china, tag)
}

/// HTTP bases for standalone installers; npm packages carry the legacy assets.
fn installer_bases(tag: &str) -> Vec<String> {
    installer_bases_for(network::resolved_china_mode(), tag)
}

fn installer_bases_for(china: bool, tag: &str) -> Vec<String> {
    metadata_bases_for(china, tag)
        .into_iter()
        .filter(|base| !network::is_npm_base(base))
        .collect()
}

pub(super) fn parse_env_override(value: Option<&str>) -> Option<bool> {
    match value?.trim().to_ascii_lowercase().as_str() {
        "1" | "true" | "yes" | "on" => Some(true),
        "0" | "false" | "no" | "off" => Some(false),
        _ => None,
    }
}

fn env_override() -> Option<bool> {
    let raw = std::env::var(ENV_OVERRIDE).ok();
    parse_env_override(raw.as_deref())
}

pub(super) fn current_platform_key() -> &'static str {
    if cfg!(all(windows, target_arch = "x86_64")) {
        "windows-x86_64"
    } else if cfg!(all(windows, target_arch = "aarch64")) {
        "windows-aarch64"
    } else if network::is_apple_silicon_macos() {
        "macos-aarch64"
    } else if cfg!(target_os = "macos") {
        "macos-x86_64"
    } else if cfg!(all(target_os = "linux", target_arch = "x86_64")) {
        "linux-x86_64"
    } else if cfg!(all(target_os = "linux", target_arch = "aarch64")) {
        "linux-aarch64"
    } else {
        "unknown"
    }
}

fn parse_semver(value: &str) -> Option<(u64, u64, u64)> {
    let trimmed = value.trim();
    let version = trimmed.strip_prefix('v').unwrap_or(trimmed);
    let mut parts = version.split('.');
    let major = parts.next()?.parse().ok()?;
    let minor = parts.next()?.parse().ok()?;
    let patch = parts.next()?.parse().ok()?;
    if parts.next().is_some() {
        return None;
    }
    Some((major, minor, patch))
}

fn current_installed_version(paths: &UpdatePaths) -> Option<String> {
    read_trimmed(paths.state_dir.join("release-tag")).or_else(|| read_trimmed(paths.ui_version()))
}

fn default_bucket_path() -> Option<PathBuf> {
    dirs::home_dir()
        .or_else(home_dir)
        .map(|home| home.join(".suzent").join(BUCKET_FILE))
}

fn random_bucket() -> u8 {
    use std::collections::hash_map::RandomState;
    use std::hash::{BuildHasher, Hasher};

    let mut hasher = RandomState::new().build_hasher();
    hasher.write_u64(now_epoch_millis());
    hasher.write_u32(std::process::id());
    (hasher.finish() % 100) as u8
}

fn load_or_create_bucket(path: &Path) -> Result<u8, String> {
    load_or_create_bucket_with(path, random_bucket)
}

fn load_or_create_bucket_with<F>(path: &Path, generate: F) -> Result<u8, String>
where
    F: FnOnce() -> u8,
{
    if let Ok(contents) = fs::read_to_string(path) {
        if let Ok(bucket) = contents.trim().parse::<u8>() {
            if bucket < 100 {
                return Ok(bucket);
            }
        }
    }
    let bucket = generate() % 100;
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(display_io("create migration bucket directory"))?;
    }
    let temp = path.with_file_name(format!("{BUCKET_FILE}.{}.tmp", std::process::id()));
    let mut file = fs::File::create(&temp).map_err(display_io("write migration bucket"))?;
    file.write_all(format!("{bucket}\n").as_bytes())
        .map_err(display_io("write migration bucket"))?;
    file.sync_all()
        .map_err(display_io("sync migration bucket"))?;
    drop(file);
    replace_state_file(&temp, path).map_err(display_io("save migration bucket"))?;
    Ok(bucket)
}

pub(super) fn parse_policy(bytes: &[u8]) -> Option<MigrationPolicy> {
    let policy: MigrationPolicy = serde_json::from_slice(bytes).ok()?;
    if policy.schema != SUPPORTED_SCHEMA {
        return None;
    }
    Some(policy)
}

/// Evaluates whether this install should migrate based on `installer-migration.json`.
/// Fails closed on missing/empty/malformed JSON, unknown schema, invalid version,
/// or out-of-range rollout percentages.
pub(super) fn evaluate_policy(marker_bytes: Option<&[u8]>, ctx: &PolicyContext<'_>) -> bool {
    if let Some(forced) = ctx.env_override {
        return forced;
    }
    let Some(bytes) = marker_bytes else {
        return false;
    };
    let Some(policy) = parse_policy(bytes) else {
        return false;
    };
    if policy.exclude_china_mirror && ctx.china_mode {
        return false;
    }
    if let Some(min_version) = policy.min_version.as_deref() {
        let Some(required) = parse_semver(min_version) else {
            return false;
        };
        let Some(current) = ctx.current_version.and_then(parse_semver) else {
            return false;
        };
        if current < required {
            return false;
        }
    }
    let Some(platform_rollout) = policy.platforms.get(ctx.platform) else {
        return false;
    };
    let percent = platform_rollout.rollout_percent;
    if percent == 0 || percent > 100 {
        return false;
    }
    let Ok(bucket) = load_or_create_bucket(ctx.bucket_path) else {
        return false;
    };
    bucket < percent
}

/// The release opts in via rollout policy (or `SUZENT_MIGRATE_INSTALLER=1`) and
/// publishes an installer for this platform (there is no Intel Mac build).
pub(super) fn offered(paths: &UpdatePaths, tag: &str) -> bool {
    let override_choice = env_override();
    if override_choice == Some(false) {
        return false;
    }
    let bases = metadata_bases(tag);
    if override_choice == Some(true) {
        return release_checksum(&bases, &installer_asset(tag)).is_ok();
    }
    let Some(bucket_path) = default_bucket_path() else {
        return false;
    };
    let marker_bytes = network::fetch_release_file(&bases, MARKER).ok();
    let current_version = current_installed_version(paths);
    let ctx = PolicyContext {
        env_override: None,
        china_mode: network::resolved_china_mode(),
        platform: current_platform_key(),
        current_version: current_version.as_deref(),
        bucket_path: &bucket_path,
    };
    if !evaluate_policy(marker_bytes.as_deref(), &ctx) {
        return false;
    }
    release_checksum(&bases, &installer_asset(tag)).is_ok()
}

pub(super) fn installer_asset(tag: &str) -> String {
    let version = tag.trim_start_matches('v');
    if cfg!(windows) {
        format!("Suzent-{version}-win-x64.exe")
    } else if cfg!(target_os = "macos") {
        let arch = if network::is_apple_silicon_macos() {
            "arm64"
        } else {
            "x64"
        };
        format!("Suzent-{version}-mac-{arch}.dmg")
    } else {
        format!("Suzent-{version}-linux-x86_64.AppImage")
    }
}

#[derive(Serialize)]
struct Migrated<'a> {
    target_tag: &'a str,
    app: String,
    migrated_at: u64,
}

/// Shared marker written to `<data_dir>/desktop/migrated-from-source.json`
/// so the Electron app can show a first-run migration summary.
#[derive(Debug, Serialize, Deserialize, PartialEq, Eq)]
struct MigratedFromSource {
    schema: u32,
    old_root: String,
    target_tag: String,
    migrated_at: String,
    warnings: Vec<String>,
}

/// Formats Unix epoch seconds as an RFC 3339 UTC timestamp (`YYYY-MM-DDTHH:MM:SSZ`).
fn format_rfc3339_utc(epoch_secs: u64) -> String {
    let days = (epoch_secs / 86_400) as i64;
    let secs_of_day = epoch_secs % 86_400;
    let hour = secs_of_day / 3_600;
    let minute = (secs_of_day % 3_600) / 60;
    let second = secs_of_day % 60;

    // Howard Hinnant's civil-from-days algorithm (proleptic Gregorian calendar).
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe as i64 + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = y + i64::from(month <= 2);

    format!("{year:04}-{month:02}-{day:02}T{hour:02}:{minute:02}:{second:02}Z")
}

fn now_rfc3339_utc() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();
    format_rfc3339_utc(secs)
}

fn shared_migration_marker_path(install_root: &Path) -> PathBuf {
    crate::plugin_extras::resolved_data_dir(install_root)
        .join("desktop")
        .join("migrated-from-source.json")
}

fn read_status_warnings(paths: &UpdatePaths) -> Vec<String> {
    fs::read(&paths.status)
        .ok()
        .and_then(|bytes| serde_json::from_slice::<UpdateStatus>(&bytes).ok())
        .map(|status| status.warnings)
        .unwrap_or_default()
}

fn write_shared_migration_marker(
    marker_path: &Path,
    old_root: &Path,
    tag: &str,
    migrated_at: String,
    warnings: Vec<String>,
) -> Result<(), String> {
    if let Some(parent) = marker_path.parent() {
        fs::create_dir_all(parent).map_err(display_io(
            "create shared desktop migration marker directory",
        ))?;
    }
    let clean_root = crate::without_verbatim_prefix(old_root.to_path_buf());
    write_json_atomic(
        marker_path,
        &MigratedFromSource {
            schema: SUPPORTED_SCHEMA,
            old_root: clean_root.display().to_string(),
            target_tag: tag.to_string(),
            migrated_at,
            warnings,
        },
        "record the shared desktop migration marker",
    )
}

fn app_resources_dir(app: &Path) -> Option<PathBuf> {
    if cfg!(target_os = "macos") {
        app.parent()
            .and_then(Path::parent)
            .map(|contents| contents.join("Resources"))
    } else {
        app.parent().map(|dir| dir.join("resources"))
    }
}

pub(super) fn app_has_stable_runtime(app: &Path) -> bool {
    app_resources_dir(app).is_some_and(|resources| resources.join("runtime").is_dir())
}

/// Ubuntu 24.04 and later let only programs with an AppArmor profile use
/// user namespaces, which Chromium's sandbox needs; an unpacked app has no
/// profile, so its window would not open. Those desktops keep the Git install
/// until they install the .deb, which brings its own profile.
fn linux_sandbox_block_reason(has_display: bool, userns_restricted: bool) -> Option<&'static str> {
    (has_display && userns_restricted).then_some(
        "this system only lets apps with an AppArmor profile start their sandbox; \
        install the .deb package from GitHub Releases to move to the desktop app",
    )
}

#[cfg(all(unix, not(target_os = "macos")))]
fn linux_userns_restricted() -> bool {
    fs::read_to_string("/proc/sys/kernel/apparmor_restrict_unprivileged_userns")
        .is_ok_and(|value| value.trim() == "1")
}

/// Downloads and checks the installer ahead of time, so the move itself
/// only has to install. Failures here leave the existing install untouched so
/// callers can fall back to an ordinary Git update.
pub(super) fn prefetch(paths: &UpdatePaths, tag: &str) -> Result<PathBuf, String> {
    #[cfg(all(unix, not(target_os = "macos")))]
    if let Some(reason) = linux_sandbox_block_reason(linux_has_display(), linux_userns_restricted())
    {
        return Err(reason.into());
    }
    let meta_bases = metadata_bases(tag);
    let download_bases = installer_bases(tag);
    let asset = installer_asset(tag);
    write_status(
        paths,
        "download",
        10,
        "Downloading the Suzent installer",
        tag,
    )?;
    let expected = release_checksum(&meta_bases, &asset)?;
    fs::create_dir_all(&paths.staging_dir)
        .map_err(display_io("create update staging directory"))?;
    let installer = paths.staging_dir.join(&asset);
    if file_sha256(&installer).ok().as_deref() != Some(expected.as_str()) {
        let _ = fs::remove_file(&installer);
        if download_bases.is_empty() {
            return Err(format!("no HTTP release source available for {asset}"));
        }
        let mut errors = Vec::new();
        let downloaded = download_bases.iter().any(|base| {
            let url = format!("{}/{}", base.trim_end_matches('/'), asset);
            download_file(&url, &installer, paths, tag)
                .map_err(|error| errors.push(error))
                .is_ok()
        });
        if !downloaded {
            let _ = fs::remove_file(&installer);
            return Err(errors.join("; "));
        }
        let actual = file_sha256(&installer)?;
        if actual != expected {
            let _ = fs::remove_file(&installer);
            return Err(format!(
                "checksum mismatch for {asset}: expected {expected}, found {actual}"
            ));
        }
    }
    Ok(installer)
}

trait MigrationOps {
    fn service_installed(&self) -> bool;
    fn stop_service(&mut self) -> Result<(), String>;
    fn restart_service(&mut self) -> Result<(), String>;
    fn stop_processes(&mut self) -> Result<(), String>;
    fn install_app(&mut self, installer: &Path) -> Result<PathBuf, String>;
    fn app_has_stable_runtime(&self, app: &Path) -> bool;
    fn remove_old_launchers(
        &mut self,
        paths: &UpdatePaths,
        remove_shims: bool,
    ) -> Result<(), String>;
    fn uninstall_old_service(&mut self) -> Result<(), String>;
    /// Platform-specific fallback cleanup when `uninstall_old_service()` fails.
    /// Returns `Ok(true)` if the old checkout's owned service definition was
    /// removed directly, `Ok(false)` if no fallback applies, or `Err` if a
    /// foreign installation owns the definition and must not be overwritten.
    fn fallback_cleanup_old_service(&mut self) -> Result<bool, String>;
    fn install_new_service(&mut self, app: &Path) -> Result<(), String>;
    fn shared_marker_path(&self) -> PathBuf;
}

struct SystemMigrationOps<'a> {
    root: &'a Path,
}

impl MigrationOps for SystemMigrationOps<'_> {
    fn service_installed(&self) -> bool {
        service_definition_exists()
    }

    fn stop_service(&mut self) -> Result<(), String> {
        run_service_command(self.root, "stop")
    }

    fn restart_service(&mut self) -> Result<(), String> {
        run_service_command(self.root, "start")
    }

    fn stop_processes(&mut self) -> Result<(), String> {
        stop_suzent_processes(self.root)
    }

    fn install_app(&mut self, installer: &Path) -> Result<PathBuf, String> {
        install(installer, self.root)
    }

    fn app_has_stable_runtime(&self, app: &Path) -> bool {
        app_has_stable_runtime(app)
    }

    fn remove_old_launchers(
        &mut self,
        paths: &UpdatePaths,
        remove_shims: bool,
    ) -> Result<(), String> {
        remove_old_launchers(paths, remove_shims)
    }

    fn uninstall_old_service(&mut self) -> Result<(), String> {
        run_service_command(self.root, "uninstall")
    }

    fn fallback_cleanup_old_service(&mut self) -> Result<bool, String> {
        cleanup_owned_windows_service(self.root)
    }

    fn install_new_service(&mut self, app: &Path) -> Result<(), String> {
        install_service(app)
    }

    fn shared_marker_path(&self) -> PathBuf {
        shared_migration_marker_path(self.root)
    }
}

fn format_migration_install_error(error: &str, tag: &str, root: &Path) -> String {
    format!(
        "Installer migration to {tag} failed: {error}. \
        Your previous installation in {} was kept intact. \
        To recover: download the {tag} installer from \
        https://github.com/cyzus/suzent/releases/tag/{tag} and run it manually, \
        or restore your previous shortcuts with `uv run suzent shortcuts`.",
        root.display()
    )
}

/// Applies a prefetched installer and switches launchers and background service
/// onto the new app only after installation succeeds.
pub(super) fn apply(paths: &UpdatePaths, tag: &str, installer: &Path) -> Result<PathBuf, String> {
    let mut ops = SystemMigrationOps { root: &paths.root };
    apply_with(paths, tag, installer, &mut ops)
}

fn apply_with(
    paths: &UpdatePaths,
    tag: &str,
    installer: &Path,
    ops: &mut impl MigrationOps,
) -> Result<PathBuf, String> {
    write_status(paths, "stop", 45, "Stopping Suzent", tag)?;
    let service_was_installed = ops.service_installed();
    let mut service_stopped = false;
    if service_was_installed {
        match ops.stop_service() {
            Ok(()) => service_stopped = true,
            Err(error) => {
                push_status_warning(
                    paths,
                    format!("Old background service could not be stopped cleanly: {error}"),
                )?;
            }
        }
    }
    if let Err(error) = ops.stop_processes() {
        let mut detail = error;
        if service_stopped {
            if let Err(restart_err) = ops.restart_service() {
                detail.push_str(&format!(
                    "; could not restart the previous background service ({restart_err})"
                ));
            }
        }
        let message = format_migration_install_error(&detail, tag, &paths.root);
        eprintln!("{message}");
        return Err(message);
    }

    // Install BEFORE deleting old launchers, shims, or uninstalling the old
    // background service. If installation fails, the old install stays usable.
    write_status(paths, "install", 65, "Installing Suzent", tag)?;
    let app = match ops.install_app(installer) {
        Ok(app) => app,
        Err(error) => {
            let mut detail = error;
            if service_stopped {
                if let Err(restart_err) = ops.restart_service() {
                    detail.push_str(&format!(
                        "; could not restart the previous background service ({restart_err})"
                    ));
                }
            }
            let message = format_migration_install_error(&detail, tag, &paths.root);
            eprintln!("{message}");
            return Err(message);
        }
    };

    let has_stable_runtime = ops.app_has_stable_runtime(&app);

    write_status(paths, "cleanup", 80, "Removing the old launchers", tag)?;
    if let Err(error) = ops.remove_old_launchers(paths, has_stable_runtime) {
        push_status_warning(paths, format!("Old launchers not removed: {error}"))?;
    }
    if !has_stable_runtime {
        push_status_warning(
            paths,
            "Kept existing ~/.local/bin/suzent CLI shim because AppImage installs do not expose a stable external CLI path; install the .deb package for a bundled CLI and background service."
                .into(),
        )?;
    }

    if service_was_installed {
        write_status(paths, "service", 90, "Moving the background service", tag)?;
        if !has_stable_runtime {
            push_status_warning(
                paths,
                "Kept your existing background service definition because this app format cannot host an external systemd service; install the .deb package for a bundled background service, or manage the existing service from your previous checkout."
                    .into(),
            )?;
        } else {
            let mut can_install_new_service = true;
            if let Err(error) = ops.uninstall_old_service() {
                match ops.fallback_cleanup_old_service() {
                    Ok(true) => {
                        push_status_warning(
                            paths,
                            format!(
                                "Old background service CLI uninstall failed ({error}); cleared the old checkout's service definition directly."
                            ),
                        )?;
                    }
                    Ok(false) => {
                        push_status_warning(
                            paths,
                            format!("Old background service not removed: {error}"),
                        )?;
                    }
                    Err(cleanup_err) => {
                        can_install_new_service = false;
                        push_status_warning(
                            paths,
                            format!("Old background service not removed ({error}; {cleanup_err})"),
                        )?;
                    }
                }
            }
            if can_install_new_service {
                if let Err(error) = ops.install_new_service(&app) {
                    push_status_warning(
                        paths,
                        format!("Turn the background service on again in Settings: {error}"),
                    )?;
                }
            } else {
                push_status_warning(
                    paths,
                    "Skipped installing the new background service because the previous service definition could not be cleared safely. Remove the existing service first, then turn it on in Settings."
                        .into(),
                )?;
            }
        }
    }

    write_json_atomic(
        &paths.state_dir.join("migrated-to-installer.json"),
        &Migrated {
            target_tag: tag,
            app: app.display().to_string(),
            migrated_at: now_epoch_millis(),
        },
        "record the move to the standard installer",
    )?;
    let warnings = read_status_warnings(paths);
    let shared_marker = ops.shared_marker_path();
    if let Err(error) = write_shared_migration_marker(
        &shared_marker,
        &paths.root,
        tag,
        now_rfc3339_utc(),
        warnings,
    ) {
        push_status_warning(
            paths,
            format!("Desktop first-run migration marker not written: {error}"),
        )?;
    }
    let _ = fs::remove_file(installer);
    write_status(
        paths,
        "complete",
        100,
        "Suzent now runs from the standard app",
        tag,
    )?;
    Ok(app)
}

fn file_sha256(path: &Path) -> Result<String, String> {
    let mut file = fs::File::open(path).map_err(display_io("read downloaded installer"))?;
    let mut hasher = Sha256::new();
    // On the heap: Windows gives the main thread a 1 MiB stack.
    let mut buffer = vec![0_u8; 1024 * 1024];
    loop {
        let count = file
            .read(&mut buffer)
            .map_err(display_io("read downloaded installer"))?;
        if count == 0 {
            break;
        }
        hasher.update(&buffer[..count]);
    }
    Ok(format!("{:x}", hasher.finalize()))
}

fn remove_old_launchers(paths: &UpdatePaths, remove_shims: bool) -> Result<(), String> {
    let python = service_python(&paths.root);
    let old_cli_error = if python.exists() {
        run_checked(
            background_command(&python)
                .args(["-m", "suzent.cli", "shortcuts", "--remove"])
                .current_dir(&paths.root),
            "remove old shortcuts",
        )
        .err()
    } else {
        None
    };
    match remove_windows_shortcuts(&paths.root) {
        Ok(()) if cfg!(windows) => {
            // The new app's installer rewrites the same-named Suzent.lnk to point
            // at itself, so the old CLI refuses it as unrecognized. The folder
            // scan above already removed every shortcut still opening the old
            // UI, which leaves nothing for the old manifest to track.
            let _ = fs::remove_file(old_shortcut_manifest(&paths.root));
        }
        Ok(()) => {
            if let Some(error) = old_cli_error {
                push_status_warning(paths, format!("Old shortcuts not removed: {error}"))?;
            }
        }
        Err(error) => {
            push_status_warning(paths, format!("Old shortcuts not removed: {error}"))?;
        }
    }
    if remove_shims {
        if let Some(home) = dirs::home_dir().or_else(home_dir) {
            let bin = home.join(".local").join("bin");
            if let Err(error) = remove_old_shims_in(&bin, &paths.root) {
                push_status_warning(paths, format!("Old suzent command not removed: {error}"))?;
            }
        }
    }
    Ok(())
}

fn normalized_windows_path(path: &Path) -> String {
    let clean = crate::without_verbatim_prefix(path.to_path_buf());
    clean
        .to_string_lossy()
        .replace('/', "\\")
        .trim_end_matches('\\')
        .to_ascii_lowercase()
}

fn parse_python_string_literal(raw: &str) -> Option<String> {
    let bytes = raw.as_bytes();
    if bytes.len() < 2 {
        return None;
    }
    let quote = bytes[0];
    if quote != b'\'' && quote != b'"' {
        return None;
    }
    if *bytes.last()? != quote {
        return None;
    }
    let mut out = String::new();
    let mut chars = raw[1..raw.len() - 1].chars();
    while let Some(ch) = chars.next() {
        if ch == '\\' {
            match chars.next()? {
                '\\' => out.push('\\'),
                '\'' => out.push('\''),
                '"' => out.push('"'),
                other => {
                    out.push('\\');
                    out.push(other);
                }
            }
        } else {
            out.push(ch);
        }
    }
    Some(out)
}

/// Checks whether a Windows `service-supervisor.pyw` definition file belongs to
/// `root` (its `PYTHON = ...` assignment points at `root\.venv\Scripts\python.exe`).
#[allow(dead_code)]
fn windows_supervisor_owned_by_checkout(contents: &str, root: &Path) -> bool {
    let expected = normalized_windows_path(&root.join(".venv").join("Scripts").join("python.exe"));
    contents.lines().any(|line| {
        let Some(rhs) = line.trim().strip_prefix("PYTHON") else {
            return false;
        };
        let Some(rhs) = rhs.trim_start().strip_prefix('=') else {
            return false;
        };
        let Some(value) = parse_python_string_literal(rhs.trim()) else {
            return false;
        };
        normalized_windows_path(Path::new(&value)) == expected
    })
}

#[allow(dead_code)]
fn windows_autostart_owned_by_checkout(
    registered: &str,
    root: &Path,
    supervisor_owned: bool,
) -> bool {
    let lower = registered.replace('/', "\\").to_ascii_lowercase();
    let pythonw = normalized_windows_path(&root.join(".venv").join("Scripts").join("pythonw.exe"));
    if lower.contains(&pythonw) {
        return true;
    }
    supervisor_owned
        && (lower.contains("service-supervisor.pyw")
            || lower.contains("service-launcher.pyw")
            || lower.contains("service-supervisor.cmd"))
}

/// Fallback Windows service cleanup when the old checkout's `service uninstall`
/// fails: clears `service-supervisor.pyw` and `HKCU\...\Run\Suzent Service` ONLY
/// after verifying they belong to `root`, so `WindowsServiceManager.assert_definition_owned()`
/// does not block the new bundled app from installing its service. Foreign
/// installations are left untouched.
#[allow(dead_code)]
fn cleanup_owned_windows_service_with<FRead, FDelete>(
    root: &Path,
    runtime_dir: &Path,
    read_autostart: FRead,
    delete_autostart: FDelete,
) -> Result<bool, String>
where
    FRead: FnOnce() -> Option<String>,
    FDelete: FnOnce() -> Result<(), String>,
{
    let supervisor_path = runtime_dir.join("service-supervisor.pyw");
    let supervisor_exists = supervisor_path.exists();
    let supervisor_owned = if supervisor_exists {
        let contents = fs::read_to_string(&supervisor_path)
            .map_err(display_io("read Windows service definition"))?;
        windows_supervisor_owned_by_checkout(&contents, root)
    } else {
        false
    };

    let registered = read_autostart();
    if !supervisor_exists && registered.is_none() {
        return Ok(true);
    }
    if supervisor_exists && !supervisor_owned {
        return Err(
            "registered Windows service belongs to another installation; leaving it untouched"
                .into(),
        );
    }
    if let Some(ref value) = registered {
        if !windows_autostart_owned_by_checkout(value, root, supervisor_owned) {
            return Err(
                "registered Windows autostart entry belongs to another installation; leaving it untouched"
                    .into(),
            );
        }
        delete_autostart()?;
    }
    for name in [
        "service-supervisor.pyw",
        "service-supervisor.cmd",
        "service-launcher.pyw",
        "service-stop.request",
    ] {
        let path = runtime_dir.join(name);
        if let Err(error) = fs::remove_file(&path) {
            if error.kind() != io::ErrorKind::NotFound {
                return Err(format!("failed to remove {}: {error}", path.display()));
            }
        }
    }
    Ok(true)
}

#[cfg(windows)]
fn cleanup_owned_windows_service(root: &Path) -> Result<bool, String> {
    use winreg::enums::{HKEY_CURRENT_USER, KEY_SET_VALUE};
    use winreg::RegKey;

    const RUN_KEY: &str = r"Software\Microsoft\Windows\CurrentVersion\Run";
    const RUN_VALUE: &str = "Suzent Service";

    let runtime_dir = crate::plugin_extras::resolved_data_dir(root).join("runtime");
    cleanup_owned_windows_service_with(
        root,
        &runtime_dir,
        || {
            RegKey::predef(HKEY_CURRENT_USER)
                .open_subkey(RUN_KEY)
                .and_then(|key| key.get_value::<String, _>(RUN_VALUE))
                .ok()
        },
        || match RegKey::predef(HKEY_CURRENT_USER).open_subkey_with_flags(RUN_KEY, KEY_SET_VALUE) {
            Ok(key) => match key.delete_value(RUN_VALUE) {
                Ok(()) => Ok(()),
                Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
                Err(error) => Err(format!("failed to remove Windows autostart entry: {error}")),
            },
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
            Err(error) => Err(format!("failed to open Windows autostart key: {error}")),
        },
    )
}

#[cfg(not(windows))]
fn cleanup_owned_windows_service(_root: &Path) -> Result<bool, String> {
    Ok(false)
}

fn remove_old_shims_in(bin_dir: &Path, root: &Path) -> Result<(), String> {
    for name in ["suzent", "suzent.cmd"] {
        let shim = bin_dir.join(name);
        if is_checkout_shim(&shim, root) {
            fs::remove_file(&shim).map_err(display_io("remove the old suzent command"))?;
        }
    }
    Ok(())
}

fn old_shortcut_manifest(root: &Path) -> PathBuf {
    root.join(".suzent").join("shortcuts.json")
}

/// Older CLIs decoded PowerShell's output in the ANSI code page, so on a
/// Chinese Windows a redirected desktop such as `OneDrive\桌面` was recorded
/// as mojibake and `shortcuts --remove` could not find it. Ask Windows for
/// the folders again and drop any shortcut that still opens the old UI.
#[cfg(windows)]
fn remove_windows_shortcuts(root: &Path) -> Result<(), String> {
    const SCRIPT: &str = "$ErrorActionPreference = 'Stop'; \
        $shell = New-Object -ComObject WScript.Shell; \
        foreach ($folder in 'Programs', 'DesktopDirectory') { \
          $dir = [Environment]::GetFolderPath($folder); \
          if ([string]::IsNullOrWhiteSpace($dir)) { continue }; \
          Get-ChildItem -LiteralPath $dir -Filter '*.lnk' -File -ErrorAction SilentlyContinue | \
            Where-Object { $shell.CreateShortcut($_.FullName).TargetPath -eq $env:SUZENT_OLD_UI } | \
            Remove-Item -Force }";
    run_checked(
        background_command("powershell")
            .args([
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                SCRIPT,
            ])
            .env("SUZENT_OLD_UI", root.join("bin").join("suzent-ui.exe")),
        "remove old shortcuts",
    )
}

#[cfg(not(windows))]
fn remove_windows_shortcuts(_root: &Path) -> Result<(), String> {
    Ok(())
}

/// The setup scripts' `suzent` wrappers `cd` into the checkout they serve.
pub(super) fn is_checkout_shim(path: &Path, root: &Path) -> bool {
    let Ok(content) = fs::read_to_string(path) else {
        return false;
    };
    let root = root.display().to_string();
    content.contains("uv run suzent") && content.contains(root.trim_end_matches(['/', '\\']))
}

fn home_dir() -> Option<PathBuf> {
    let variable = if cfg!(windows) { "USERPROFILE" } else { "HOME" };
    std::env::var_os(variable).map(PathBuf::from)
}

fn backup_path_for(target: &Path) -> PathBuf {
    let mut name = target
        .file_name()
        .map(|name| name.to_os_string())
        .unwrap_or_else(|| std::ffi::OsString::from("SUZENT.app"));
    name.push(".bak");
    target.with_file_name(name)
}

fn remove_path_any(path: &Path) -> io::Result<()> {
    match fs::symlink_metadata(path) {
        Ok(meta) if meta.is_dir() => fs::remove_dir_all(path),
        Ok(_) => fs::remove_file(path),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error),
    }
}

/// Moves an existing bundle (such as the macOS wrapper at
/// `~/Applications/SUZENT.app`) to `<target>.bak` before installing the new
/// bundle, restoring the backup if installation fails and removing it once
/// installation succeeds.
#[allow(dead_code)]
pub(super) fn install_with_backup<F>(target: &Path, install_new: F) -> Result<(), String>
where
    F: FnOnce(&Path) -> Result<(), String>,
{
    let backup = backup_path_for(target);
    let mut moved_backup = false;
    if target.symlink_metadata().is_ok() {
        if backup.symlink_metadata().is_ok() {
            remove_path_any(&backup)
                .map_err(display_io("remove stale backup of the existing Suzent app"))?;
        }
        rename_with_retry(target, &backup, "back up the existing Suzent app")?;
        moved_backup = true;
    }
    match install_new(target) {
        Ok(()) => {
            if moved_backup {
                let _ = remove_path_any(&backup);
            }
            Ok(())
        }
        Err(error) => {
            let _ = remove_path_any(target);
            if moved_backup {
                if let Err(restore_err) =
                    rename_with_retry(&backup, target, "restore the previous Suzent app")
                {
                    return Err(format!(
                        "{error}; failed to restore backup at {} ({restore_err})",
                        backup.display()
                    ));
                }
            }
            Err(error)
        }
    }
}

#[cfg(windows)]
fn install(installer: &Path, _root: &Path) -> Result<PathBuf, String> {
    run_checked(
        background_command(installer).arg("/S"),
        "run the Suzent installer",
    )?;
    let programs = std::env::var_os("LOCALAPPDATA")
        .map(|dir| PathBuf::from(dir).join("Programs"))
        .ok_or("LOCALAPPDATA is not set")?;
    ["SUZENT", "suzent-desktop", "Suzent"]
        .iter()
        .map(|dir| programs.join(dir).join("SUZENT.exe"))
        .find(|app| app.is_file())
        .ok_or_else(|| {
            format!(
                "the installer did not put SUZENT.exe in {}",
                programs.display()
            )
        })
}

#[cfg(target_os = "macos")]
fn install(installer: &Path, _root: &Path) -> Result<PathBuf, String> {
    let mount = installer.with_extension("mount");
    let _ = fs::remove_dir_all(&mount);
    fs::create_dir_all(&mount).map_err(display_io("create disk image mount point"))?;
    run_checked(
        background_command("hdiutil")
            .args(["attach", "-nobrowse", "-readonly", "-mountpoint"])
            .arg(&mount)
            .arg(installer),
        "open the Suzent disk image",
    )?;
    let result = (|| {
        let target = applications_dir()?.join("SUZENT.app");
        install_with_backup(&target, |dest| {
            run_checked(
                background_command("ditto")
                    .arg(mount.join("SUZENT.app"))
                    .arg(dest),
                "copy Suzent to Applications",
            )
        })?;
        Ok(target.join("Contents").join("MacOS").join("SUZENT"))
    })();
    let _ = background_command("hdiutil")
        .args(["detach", "-quiet"])
        .arg(&mount)
        .status();
    let _ = fs::remove_dir(&mount);
    result
}

/// /Applications when the user may write there, else ~/Applications.
#[cfg(target_os = "macos")]
fn applications_dir() -> Result<PathBuf, String> {
    let system = PathBuf::from("/Applications");
    let probe = system.join(format!(".suzent-write-test-{}", std::process::id()));
    if fs::write(&probe, b"").is_ok() {
        let _ = fs::remove_file(&probe);
        return Ok(system);
    }
    let user = home_dir()
        .ok_or("could not find the home directory")?
        .join("Applications");
    fs::create_dir_all(&user).map_err(display_io("create ~/Applications"))?;
    Ok(user)
}

/// The same folder setup.sh unpacks the AppImage into, so the app, the
/// `suzent` command and the background service all have a fixed path, and the
/// backend can update it in place.
#[cfg(all(unix, not(target_os = "macos")))]
fn portable_app_dir(home: &Path) -> PathBuf {
    home.join(".local").join("share").join("suzent").join("app")
}

#[cfg(all(unix, not(target_os = "macos")))]
fn install(installer: &Path, root: &Path) -> Result<PathBuf, String> {
    use std::os::unix::fs::PermissionsExt;

    let home = home_dir().ok_or("could not find the home directory")?;
    let target = portable_app_dir(&home);
    let parent = target.parent().ok_or("the app folder has no parent")?;
    let staging = parent.join(".migrate-staging");
    let _ = fs::remove_dir_all(&staging);
    fs::create_dir_all(&staging).map_err(display_io("create the unpack folder"))?;
    let result = (|| {
        fs::set_permissions(installer, fs::Permissions::from_mode(0o755))
            .map_err(display_io("make the Suzent AppImage executable"))?;
        // --appimage-extract needs no FUSE, which many distributions lack.
        run_checked(
            background_command(installer)
                .arg("--appimage-extract")
                .current_dir(&staging)
                .stdin(std::process::Stdio::null())
                .stdout(std::process::Stdio::null()),
            "unpack the Suzent AppImage",
        )?;
        let unpacked = staging.join("squashfs-root");
        let cli = unpacked.join("resources").join("bin").join("suzent");
        if !cli.is_file() {
            return Err("the Suzent AppImage has no suzent command inside".into());
        }
        // Fails here, before anything of the old install is touched, if the
        // bundled runtime cannot start on this system.
        run_checked(
            background_command(&cli)
                .arg("--help")
                .stdout(std::process::Stdio::null()),
            "start the new Suzent command",
        )?;
        install_with_backup(&target, |dest| {
            rename_with_retry(&unpacked, dest, "move Suzent into place")
        })
    })();
    let _ = fs::remove_dir_all(&staging);
    result?;
    let app = target.join("suzent-desktop");
    write_app_shim(&home, root, &app, &target.join("resources"))?;
    if linux_has_display() {
        write_desktop_entry(&home, &target)?;
    }
    Ok(app)
}

/// Same marker and body as setup.sh and the app's cliShim.ts, so either can
/// take the command over later.
#[cfg(all(unix, not(target_os = "macos")))]
const APP_SHIM_MARKER: &str = "# managed-by: suzent-desktop";

#[cfg(all(unix, not(target_os = "macos")))]
fn shell_quote(path: &Path) -> String {
    format!("'{}'", path.display().to_string().replace('\'', "'\"'\"'"))
}

#[cfg(all(unix, not(target_os = "macos")))]
pub(super) fn app_shim(app: &Path, resources: &Path) -> String {
    format!(
        "#!/bin/sh\n{APP_SHIM_MARKER}\nSUZENT_RESOURCES={resources}\n\
         if [ ! -x \"$SUZENT_RESOURCES/bin/suzent\" ]; then\n\
         \x20 echo \"Suzent is no longer at $SUZENT_RESOURCES. Open the Suzent app once to fix this command.\" >&2\n\
         \x20 exit 1\n\
         fi\n\
         SUZENT_APP={app} SUZENT_RESOURCES=\"$SUZENT_RESOURCES\" exec \"$SUZENT_RESOURCES/bin/suzent\" \"$@\"\n",
        resources = shell_quote(resources),
        app = shell_quote(app),
    )
}

/// Points `suzent` at the new app. The migrating checkout's command is
/// replaced; a command that belongs to any other install is left alone.
#[cfg(all(unix, not(target_os = "macos")))]
fn write_app_shim(home: &Path, root: &Path, app: &Path, resources: &Path) -> Result<(), String> {
    use std::os::unix::fs::PermissionsExt;

    let bin = home.join(".local").join("bin");
    let target = bin.join("suzent");
    if let Ok(current) = fs::read_to_string(&target) {
        if !current.contains(APP_SHIM_MARKER) && !is_checkout_shim(&target, root) {
            return Ok(());
        }
    }
    fs::create_dir_all(&bin).map_err(display_io("create ~/.local/bin"))?;
    let temporary = bin.join(format!(".suzent.{}.tmp", std::process::id()));
    fs::write(&temporary, app_shim(app, resources))
        .map_err(display_io("write the suzent command"))?;
    fs::set_permissions(&temporary, fs::Permissions::from_mode(0o755))
        .map_err(display_io("make the suzent command executable"))?;
    rename_with_retry(&temporary, &target, "install the suzent command")
}

#[cfg(all(unix, not(target_os = "macos")))]
fn linux_has_display() -> bool {
    ["DISPLAY", "WAYLAND_DISPLAY"]
        .iter()
        .any(|name| std::env::var_os(name).is_some_and(|value| !value.is_empty()))
}

#[cfg(all(unix, not(target_os = "macos")))]
fn write_desktop_entry(home: &Path, app_dir: &Path) -> Result<(), String> {
    let entries = std::env::var_os("XDG_DATA_HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| home.join(".local").join("share"))
        .join("applications");
    fs::create_dir_all(&entries).map_err(display_io("create the applications folder"))?;
    let icon = app_dir.join("suzent-desktop.png");
    let icon = if icon.is_file() {
        icon.display().to_string()
    } else {
        "suzent-desktop".to_string()
    };
    fs::write(
        entries.join("suzent.desktop"),
        format!(
            "[Desktop Entry]\nType=Application\nName=Suzent\nComment=Your sovereign personal AI agent\nExec=\"{}\" %U\nIcon={icon}\nTerminal=false\nCategories=Utility;\nStartupWMClass=SUZENT\n",
            app_dir.join("suzent-desktop").display()
        ),
    )
    .map_err(display_io("write the Suzent menu entry"))
}

/// Runs `suzent service install` from the new app's bundled runtime.
fn install_service(app: &Path) -> Result<(), String> {
    let resources = app_resources_dir(app).ok_or("could not find the app's resources")?;
    if !resources.join("runtime").is_dir() {
        // An AppImage keeps its runtime inside the image; the app offers the
        // service again in Settings.
        return Err("this app type cannot run the service from outside".into());
    }
    let python = if cfg!(windows) {
        resources.join("runtime").join("python").join("python.exe")
    } else {
        resources
            .join("runtime")
            .join("python")
            .join("bin")
            .join("python3")
    };
    let home = dirs::home_dir().or_else(home_dir);
    let service_cwd = super::migrated_launch_dir(app, home.as_deref());
    let cli = |args: &[&str]| {
        let mut command = background_command(&python);
        command
            .args(["-m", "suzent.cli", "service"])
            .args(args)
            .env("PYTHONNOUSERSITE", "1")
            .env("PYTHONDONTWRITEBYTECODE", "1");
        // Never let the newly installed service inherit the updater's cwd
        // (the old ~/suzent checkout), or Windows keeps the old dir locked.
        if let Some(ref dir) = service_cwd {
            command.current_dir(dir);
        }
        command
    };
    run_checked(&mut cli(&["install"]), "install the background service")?;
    // The caller opens the app next. Opened before the service answers, the
    // app finds no backend and starts its own, so two would share ~/.suzent.
    let deadline = Instant::now() + SERVICE_READY_TIMEOUT;
    while Instant::now() < deadline {
        if cli(&["doctor"])
            .output()
            .is_ok_and(|output| output.status.success())
        {
            return Ok(());
        }
        thread::sleep(Duration::from_secs(2));
    }
    Err("the background service did not become ready in time".into())
}

const SERVICE_READY_TIMEOUT: Duration = Duration::from_secs(120);

#[cfg(test)]
mod tests {
    use super::*;

    fn policy_json(rollout_percent: u8, exclude_china_mirror: bool, min_version: &str) -> Vec<u8> {
        serde_json::to_vec(&serde_json::json!({
            "schema": 1,
            "min_version": min_version,
            "exclude_china_mirror": exclude_china_mirror,
            "platforms": {
                "windows-x86_64": {"rollout_percent": rollout_percent},
                "macos-aarch64": {"rollout_percent": rollout_percent},
                "linux-x86_64": {"rollout_percent": rollout_percent},
            }
        }))
        .unwrap()
    }

    #[test]
    fn empty_and_malformed_policy_never_migrates() {
        let dir = tempfile::tempdir().unwrap();
        let bucket = dir.path().join(".suzent").join(BUCKET_FILE);
        fs::create_dir_all(bucket.parent().unwrap()).unwrap();
        fs::write(&bucket, "0\n").unwrap();

        let ctx = PolicyContext {
            env_override: None,
            china_mode: false,
            platform: "windows-x86_64",
            current_version: Some("v0.29.0"),
            bucket_path: &bucket,
        };

        assert!(!evaluate_policy(None, &ctx));
        assert!(!evaluate_policy(Some(b""), &ctx));
        assert!(!evaluate_policy(Some(b"{}"), &ctx));
        assert!(!evaluate_policy(Some(b"not-json"), &ctx));
        assert!(!evaluate_policy(Some(b"null"), &ctx));
        assert!(!evaluate_policy(Some(br#"{"schema":0}"#), &ctx));
        assert!(!evaluate_policy(
            Some(br#"{"schema":2,"platforms":{"windows-x86_64":{"rollout_percent":100}}}"#),
            &ctx
        ));
        assert!(!evaluate_policy(
            Some(br#"{"schema":1,"platforms":{"windows-x86_64":{"rollout_percent":101}}}"#),
            &ctx
        ));
        assert!(!evaluate_policy(
            Some(br#"{"schema":1,"platforms":{"windows-x86_64":{"rollout_percent":-1}}}"#),
            &ctx
        ));
        // Missing platform entry or omitted rollout_percent defaults to 0 (fail-closed).
        assert!(!evaluate_policy(
            Some(br#"{"schema":1,"platforms":{"windows-x86_64":{}}}"#),
            &ctx
        ));
        assert!(!evaluate_policy(
            Some(br#"{"schema":1,"platforms":{"macos-aarch64":{"rollout_percent":100}}}"#),
            &ctx
        ));

        // min_version gate fails closed on older or missing installed versions.
        let full = policy_json(100, true, "0.18.0");
        assert!(!evaluate_policy(
            Some(&full),
            &PolicyContext {
                current_version: Some("v0.17.9"),
                ..ctx
            }
        ));
        assert!(!evaluate_policy(
            Some(&full),
            &PolicyContext {
                current_version: None,
                ..ctx
            }
        ));
        assert!(evaluate_policy(
            Some(&full),
            &PolicyContext {
                current_version: Some("v0.18.0"),
                ..ctx
            }
        ));
        assert!(evaluate_policy(Some(&full), &ctx));
    }

    #[test]
    fn rollout_percent_bucket_boundaries_and_persistence() {
        let dir = tempfile::tempdir().unwrap();
        let bucket_path = dir.path().join(".suzent").join(BUCKET_FILE);

        // First call persists a value in 0..=99; later calls stay deterministic.
        let persisted = load_or_create_bucket_with(&bucket_path, || 42).unwrap();
        assert_eq!(persisted, 42);
        assert_eq!(load_or_create_bucket_with(&bucket_path, || 99).unwrap(), 42);

        // Corrupt bucket files are replaced with a valid 0..=99 bucket.
        fs::write(&bucket_path, "not-a-bucket\n").unwrap();
        assert_eq!(load_or_create_bucket_with(&bucket_path, || 17).unwrap(), 17);
        fs::write(&bucket_path, "100\n").unwrap();
        assert_eq!(load_or_create_bucket_with(&bucket_path, || 7).unwrap(), 7);

        let eval = |rollout: u8, bucket: u8| {
            fs::write(&bucket_path, format!("{bucket}\n")).unwrap();
            let marker = policy_json(rollout, true, "0.18.0");
            evaluate_policy(
                Some(&marker),
                &PolicyContext {
                    env_override: None,
                    china_mode: false,
                    platform: "linux-x86_64",
                    current_version: Some("v0.29.0"),
                    bucket_path: &bucket_path,
                },
            )
        };

        // rollout_percent = 0 never migrates.
        for b in [0, 1, 49, 50, 99] {
            assert!(!eval(0, b), "rollout 0 must skip bucket {b}");
        }
        // rollout_percent = 50 hits 0..=49 and skips 50..=99.
        assert!(eval(50, 0));
        assert!(eval(50, 49));
        assert!(!eval(50, 50));
        assert!(!eval(50, 99));
        // rollout_percent = 100 hits every bucket 0..=99.
        for b in [0, 49, 50, 99] {
            assert!(eval(100, b), "rollout 100 must hit bucket {b}");
        }
    }

    #[test]
    fn exclude_china_mirror_skips_china_mode() {
        let dir = tempfile::tempdir().unwrap();
        let bucket_path = dir.path().join(".suzent").join(BUCKET_FILE);
        fs::create_dir_all(bucket_path.parent().unwrap()).unwrap();
        fs::write(&bucket_path, "0\n").unwrap();

        let excluded = policy_json(100, true, "0.18.0");
        let included = policy_json(100, false, "0.18.0");
        let omitted_default =
            br#"{"schema":1,"platforms":{"macos-aarch64":{"rollout_percent":100}}}"#;

        let china_ctx = PolicyContext {
            env_override: None,
            china_mode: true,
            platform: "macos-aarch64",
            current_version: Some("v0.29.0"),
            bucket_path: &bucket_path,
        };
        let global_ctx = PolicyContext {
            china_mode: false,
            ..china_ctx
        };

        assert!(!evaluate_policy(Some(&excluded), &china_ctx));
        assert!(evaluate_policy(Some(&excluded), &global_ctx));
        assert!(evaluate_policy(Some(&included), &china_ctx));
        // Omitting exclude_china_mirror defaults to true (fail-closed).
        assert!(!evaluate_policy(Some(omitted_default), &china_ctx));
        assert!(evaluate_policy(Some(omitted_default), &global_ctx));
    }

    #[test]
    fn env_override_forces_skip_or_migrate() {
        assert_eq!(parse_env_override(Some("0")), Some(false));
        assert_eq!(parse_env_override(Some(" 0 ")), Some(false));
        assert_eq!(parse_env_override(Some("false")), Some(false));
        assert_eq!(parse_env_override(Some("off")), Some(false));
        assert_eq!(parse_env_override(Some("1")), Some(true));
        assert_eq!(parse_env_override(Some(" 1 ")), Some(true));
        assert_eq!(parse_env_override(Some("true")), Some(true));
        assert_eq!(parse_env_override(Some("on")), Some(true));
        assert_eq!(parse_env_override(Some("")), None);
        assert_eq!(parse_env_override(Some("auto")), None);
        assert_eq!(parse_env_override(None), None);

        let dir = tempfile::tempdir().unwrap();
        let bucket_path = dir.path().join(".suzent").join(BUCKET_FILE);
        fs::create_dir_all(bucket_path.parent().unwrap()).unwrap();
        fs::write(&bucket_path, "0\n").unwrap();

        let full = policy_json(100, false, "0.18.0");
        let zero = policy_json(0, true, "0.18.0");

        // SUZENT_MIGRATE_INSTALLER=0 forces skip even at 100% rollout.
        assert!(!evaluate_policy(
            Some(&full),
            &PolicyContext {
                env_override: Some(false),
                china_mode: false,
                platform: "windows-x86_64",
                current_version: Some("v0.29.0"),
                bucket_path: &bucket_path,
            }
        ));

        // SUZENT_MIGRATE_INSTALLER=1 forces hit even at 0% rollout, China mode,
        // old version, or empty/missing marker.
        for marker in [None, Some(b"{}".as_slice()), Some(zero.as_slice())] {
            assert!(evaluate_policy(
                marker,
                &PolicyContext {
                    env_override: Some(true),
                    china_mode: true,
                    platform: "windows-x86_64",
                    current_version: Some("v0.10.0"),
                    bucket_path: &bucket_path,
                }
            ));
        }
    }

    struct MockMigrationOps {
        service_installed: bool,
        stable_runtime: bool,
        install_result: Result<PathBuf, String>,
        uninstall_result: Result<(), String>,
        fallback_cleanup_result: Result<bool, String>,
        bin_dir: PathBuf,
        shared_marker: PathBuf,
        events: Vec<&'static str>,
    }

    impl MockMigrationOps {
        fn new(
            service_installed: bool,
            install_result: Result<PathBuf, String>,
            bin_dir: PathBuf,
            shared_marker: PathBuf,
        ) -> Self {
            Self {
                service_installed,
                stable_runtime: true,
                install_result,
                uninstall_result: Ok(()),
                fallback_cleanup_result: Ok(false),
                bin_dir,
                shared_marker,
                events: Vec::new(),
            }
        }
    }

    impl MigrationOps for MockMigrationOps {
        fn service_installed(&self) -> bool {
            self.service_installed
        }

        fn stop_service(&mut self) -> Result<(), String> {
            self.events.push("stop_service");
            Ok(())
        }

        fn restart_service(&mut self) -> Result<(), String> {
            self.events.push("restart_service");
            Ok(())
        }

        fn stop_processes(&mut self) -> Result<(), String> {
            self.events.push("stop_processes");
            Ok(())
        }

        fn install_app(&mut self, _installer: &Path) -> Result<PathBuf, String> {
            self.events.push("install_app");
            self.install_result.clone()
        }

        fn app_has_stable_runtime(&self, _app: &Path) -> bool {
            self.stable_runtime
        }

        fn remove_old_launchers(
            &mut self,
            paths: &UpdatePaths,
            remove_shims: bool,
        ) -> Result<(), String> {
            self.events.push("remove_old_launchers");
            if remove_shims {
                remove_old_shims_in(&self.bin_dir, &paths.root)?;
            }
            Ok(())
        }

        fn uninstall_old_service(&mut self) -> Result<(), String> {
            self.events.push("uninstall_old_service");
            self.uninstall_result.clone()
        }

        fn fallback_cleanup_old_service(&mut self) -> Result<bool, String> {
            self.events.push("fallback_cleanup_old_service");
            self.fallback_cleanup_result.clone()
        }

        fn install_new_service(&mut self, _app: &Path) -> Result<(), String> {
            self.events.push("install_new_service");
            Ok(())
        }

        fn shared_marker_path(&self) -> PathBuf {
            self.shared_marker.clone()
        }
    }

    #[test]
    fn install_failure_preserves_old_launchers_service_and_reports_recovery() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().join("checkout");
        let bin_dir = dir.path().join("local-bin");
        let shared_marker = dir
            .path()
            .join("data")
            .join("desktop")
            .join("migrated-from-source.json");
        fs::create_dir_all(&root).unwrap();
        fs::create_dir_all(&bin_dir).unwrap();

        let shim = bin_dir.join("suzent");
        fs::write(
            &shim,
            format!(
                "#!/bin/sh\ncd \"{}\"\nexec uv run suzent \"$@\"\n",
                root.display()
            ),
        )
        .unwrap();

        let paths = UpdatePaths::new(root.clone(), "v0.29.0");
        fs::create_dir_all(&paths.state_dir).unwrap();
        fs::create_dir_all(&paths.staging_dir).unwrap();
        let installer = paths.staging_dir.join("Suzent-0.29.0.exe");
        fs::write(&installer, b"installer").unwrap();

        let mut ops = MockMigrationOps::new(
            true,
            Err("installer exited with code 2".into()),
            bin_dir.clone(),
            shared_marker.clone(),
        );

        let error = apply_with(&paths, "v0.29.0", &installer, &mut ops).unwrap_err();
        assert_eq!(
            ops.events,
            vec![
                "stop_service",
                "stop_processes",
                "install_app",
                "restart_service"
            ]
        );
        assert!(
            shim.is_file(),
            "old shim must not be deleted on install failure"
        );
        assert!(installer.is_file(), "staged installer stays for retry");
        assert!(!paths.state_dir.join("migrated-to-installer.json").exists());
        assert!(!shared_marker.exists());
        assert!(error.contains("installer exited with code 2"));
        assert!(error.contains("uv run suzent shortcuts"));
        assert!(error.contains("releases/tag/v0.29.0"));
    }

    #[test]
    fn install_success_cleans_up_old_launchers_and_moves_service_after_install() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().join("checkout");
        let bin_dir = dir.path().join("local-bin");
        let shared_marker = dir
            .path()
            .join("data")
            .join("desktop")
            .join("migrated-from-source.json");
        fs::create_dir_all(&root).unwrap();
        fs::create_dir_all(&bin_dir).unwrap();

        let shim = bin_dir.join("suzent");
        fs::write(
            &shim,
            format!(
                "#!/bin/sh\ncd \"{}\"\nexec uv run suzent \"$@\"\n",
                root.display()
            ),
        )
        .unwrap();

        let paths = UpdatePaths::new(root.clone(), "v0.29.0");
        fs::create_dir_all(&paths.state_dir).unwrap();
        fs::create_dir_all(&paths.staging_dir).unwrap();
        let installer = paths.staging_dir.join("Suzent-0.29.0.exe");
        fs::write(&installer, b"installer").unwrap();
        let installed_app = dir.path().join("Programs").join("SUZENT.exe");

        let mut ops = MockMigrationOps::new(
            true,
            Ok(installed_app.clone()),
            bin_dir.clone(),
            shared_marker.clone(),
        );

        let app = apply_with(&paths, "v0.29.0", &installer, &mut ops).unwrap();
        assert_eq!(app, installed_app);
        assert_eq!(
            ops.events,
            vec![
                "stop_service",
                "stop_processes",
                "install_app",
                "remove_old_launchers",
                "uninstall_old_service",
                "install_new_service",
            ]
        );
        assert!(
            !shim.exists(),
            "old checkout shim is removed after install succeeds"
        );
        assert!(paths.state_dir.join("migrated-to-installer.json").is_file());
        assert!(shared_marker.is_file());
        let shared: MigratedFromSource =
            serde_json::from_slice(&fs::read(&shared_marker).unwrap()).unwrap();
        assert_eq!(shared.schema, 1);
        assert_eq!(shared.old_root, root.display().to_string());
        assert_eq!(shared.target_tag, "v0.29.0");
        assert!(shared.migrated_at.ends_with('Z'));
        assert!(shared.migrated_at.contains('T'));
        assert!(shared.warnings.is_empty());
        assert!(!installer.exists());
    }

    #[test]
    fn format_rfc3339_utc_formats_known_timestamps() {
        assert_eq!(format_rfc3339_utc(0), "1970-01-01T00:00:00Z");
        assert_eq!(format_rfc3339_utc(951_782_400), "2000-02-29T00:00:00Z");
        assert_eq!(format_rfc3339_utc(1_709_251_199), "2024-02-29T23:59:59Z");
        assert_eq!(format_rfc3339_utc(1_796_083_200), "2026-12-01T00:00:00Z");
    }

    #[test]
    fn restricted_sandbox_blocks_only_desktops() {
        assert!(linux_sandbox_block_reason(false, true).is_none());
        assert!(linux_sandbox_block_reason(true, false).is_none());
        assert!(linux_sandbox_block_reason(false, false).is_none());
        assert!(linux_sandbox_block_reason(true, true)
            .unwrap()
            .contains(".deb"));
    }

    #[cfg(all(unix, not(target_os = "macos")))]
    #[test]
    fn app_shim_replaces_only_this_checkouts_command() {
        let dir = tempfile::tempdir().unwrap();
        let home = dir.path();
        let shim = home.join(".local").join("bin").join("suzent");
        fs::create_dir_all(shim.parent().unwrap()).unwrap();
        let app = home.join("app").join("suzent-desktop");
        let resources = home.join("app").join("resources");

        fs::write(
            &shim,
            "#!/bin/sh\ncd \"/srv/other\"\nexec uv run suzent \"$@\"\n",
        )
        .unwrap();
        write_app_shim(home, Path::new("/srv/mine"), &app, &resources).unwrap();
        assert!(fs::read_to_string(&shim).unwrap().contains("/srv/other"));

        fs::write(
            &shim,
            "#!/bin/sh\ncd \"/srv/mine\"\nexec uv run suzent \"$@\"\n",
        )
        .unwrap();
        write_app_shim(home, Path::new("/srv/mine"), &app, &resources).unwrap();
        assert_eq!(
            fs::read_to_string(&shim).unwrap(),
            app_shim(&app, &resources)
        );
    }

    #[cfg(all(unix, not(target_os = "macos")))]
    #[test]
    fn app_shim_quotes_paths_and_matches_setup_sh() {
        let shim = app_shim(
            Path::new("/home/o'neil/.local/share/suzent/app/suzent-desktop"),
            Path::new("/home/o'neil/.local/share/suzent/app/resources"),
        );
        assert!(shim.starts_with("#!/bin/sh\n# managed-by: suzent-desktop\n"));
        assert!(shim
            .contains("SUZENT_RESOURCES='/home/o'\"'\"'neil/.local/share/suzent/app/resources'\n"));
        assert!(shim.contains("  exit 1\n"));
        assert!(shim.ends_with("exec \"$SUZENT_RESOURCES/bin/suzent\" \"$@\"\n"));
    }

    #[test]
    fn linux_appimage_without_stable_runtime_preserves_cli_shim_and_service_unit() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().join("checkout");
        let bin_dir = dir.path().join("local-bin");
        let shared_marker = dir
            .path()
            .join("data")
            .join("desktop")
            .join("migrated-from-source.json");
        fs::create_dir_all(&root).unwrap();
        fs::create_dir_all(&bin_dir).unwrap();

        let shim = bin_dir.join("suzent");
        fs::write(
            &shim,
            format!(
                "#!/bin/sh\ncd \"{}\"\nexec uv run suzent \"$@\"\n",
                root.display()
            ),
        )
        .unwrap();

        let paths = UpdatePaths::new(root.clone(), "v0.29.1");
        fs::create_dir_all(&paths.state_dir).unwrap();
        fs::create_dir_all(&paths.staging_dir).unwrap();
        let installer = paths
            .staging_dir
            .join("Suzent-0.29.1-linux-x86_64.AppImage");
        fs::write(&installer, b"appimage").unwrap();
        let installed_app = dir.path().join("Applications").join("Suzent.AppImage");

        let mut ops = MockMigrationOps::new(
            true,
            Ok(installed_app.clone()),
            bin_dir.clone(),
            shared_marker.clone(),
        );
        ops.stable_runtime = false;

        let app = apply_with(&paths, "v0.29.1", &installer, &mut ops).unwrap();
        assert_eq!(app, installed_app);
        assert_eq!(
            ops.events,
            vec![
                "stop_service",
                "stop_processes",
                "install_app",
                "remove_old_launchers",
            ]
        );
        assert!(
            shim.is_file(),
            "AppImage migration must not delete the existing CLI shim"
        );
        let shared: MigratedFromSource =
            serde_json::from_slice(&fs::read(&shared_marker).unwrap()).unwrap();
        assert_eq!(shared.schema, 1);
        assert_eq!(shared.target_tag, "v0.29.1");
        assert!(shared
            .warnings
            .iter()
            .any(|w| w.contains("CLI shim") && w.contains(".deb")));
        assert!(shared
            .warnings
            .iter()
            .any(|w| w.contains("background service") && w.contains(".deb")));
    }

    #[test]
    fn windows_service_fallback_cleanup_clears_owned_checkout_and_allows_new_service_install() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().join("suzent");
        let runtime_dir = dir.path().join("data").join("runtime");
        fs::create_dir_all(&runtime_dir).unwrap();

        let old_python = root.join(".venv").join("Scripts").join("python.exe");
        let old_pythonw = root.join(".venv").join("Scripts").join("pythonw.exe");
        let supervisor = runtime_dir.join("service-supervisor.pyw");
        fs::write(
            &supervisor,
            format!(
                "import subprocess\nPYTHON = '{}'\n",
                old_python.display().to_string().replace('\\', "\\\\")
            ),
        )
        .unwrap();
        let legacy_cmd = runtime_dir.join("service-supervisor.cmd");
        fs::write(&legacy_cmd, "@echo off\n").unwrap();

        let autostart = format!("\"{}\" \"{}\"", old_pythonw.display(), supervisor.display());
        let mut deleted = false;
        let cleared = cleanup_owned_windows_service_with(
            &root,
            &runtime_dir,
            || Some(autostart.clone()),
            || {
                deleted = true;
                Ok(())
            },
        )
        .unwrap();
        assert!(cleared);
        assert!(deleted);
        assert!(!supervisor.exists());
        assert!(!legacy_cmd.exists());

        // End-to-end in apply_with: uninstall fails, fallback clears owned service,
        // and install_new_service proceeds cleanly.
        let paths = UpdatePaths::new(root.clone(), "v0.29.1");
        fs::create_dir_all(&paths.state_dir).unwrap();
        fs::create_dir_all(&paths.staging_dir).unwrap();
        let installer = paths.staging_dir.join("Suzent-0.29.1-win-x64.exe");
        fs::write(&installer, b"installer").unwrap();
        let installed_app = dir.path().join("Programs").join("SUZENT.exe");
        let shared_marker = dir
            .path()
            .join("data")
            .join("desktop")
            .join("migrated-from-source.json");

        let mut ops = MockMigrationOps::new(
            true,
            Ok(installed_app.clone()),
            dir.path().join("bin"),
            shared_marker.clone(),
        );
        ops.uninstall_result = Err("old venv python missing".into());
        ops.fallback_cleanup_result = Ok(true);

        apply_with(&paths, "v0.29.1", &installer, &mut ops).unwrap();
        assert_eq!(
            ops.events,
            vec![
                "stop_service",
                "stop_processes",
                "install_app",
                "remove_old_launchers",
                "uninstall_old_service",
                "fallback_cleanup_old_service",
                "install_new_service",
            ]
        );
        let shared: MigratedFromSource =
            serde_json::from_slice(&fs::read(&shared_marker).unwrap()).unwrap();
        assert!(shared
            .warnings
            .iter()
            .any(|w| w.contains("cleared the old checkout's service definition directly")));
    }

    #[test]
    fn windows_service_fallback_cleanup_refuses_foreign_installation() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().join("suzent");
        let other = dir.path().join("other-suzent");
        let runtime_dir = dir.path().join("data").join("runtime");
        fs::create_dir_all(&runtime_dir).unwrap();

        let other_python = other.join(".venv").join("Scripts").join("python.exe");
        let other_pythonw = other.join(".venv").join("Scripts").join("pythonw.exe");
        let supervisor = runtime_dir.join("service-supervisor.pyw");
        fs::write(
            &supervisor,
            format!(
                "PYTHON = '{}'\n",
                other_python.display().to_string().replace('\\', "\\\\")
            ),
        )
        .unwrap();

        let autostart = format!(
            "\"{}\" \"{}\"",
            other_pythonw.display(),
            supervisor.display()
        );
        let mut deleted = false;
        let err = cleanup_owned_windows_service_with(
            &root,
            &runtime_dir,
            || Some(autostart.clone()),
            || {
                deleted = true;
                Ok(())
            },
        )
        .unwrap_err();
        assert!(err.contains("another installation"));
        assert!(!deleted);
        assert!(
            supervisor.is_file(),
            "foreign supervisor file must remain untouched"
        );

        // In apply_with: when fallback reports a foreign service, install_new_service is skipped.
        let paths = UpdatePaths::new(root.clone(), "v0.29.1");
        fs::create_dir_all(&paths.state_dir).unwrap();
        fs::create_dir_all(&paths.staging_dir).unwrap();
        let installer = paths.staging_dir.join("Suzent-0.29.1-win-x64.exe");
        fs::write(&installer, b"installer").unwrap();
        let installed_app = dir.path().join("Programs").join("SUZENT.exe");
        let shared_marker = dir
            .path()
            .join("data")
            .join("desktop")
            .join("migrated-from-source.json");

        let mut ops = MockMigrationOps::new(
            true,
            Ok(installed_app),
            dir.path().join("bin"),
            shared_marker.clone(),
        );
        ops.uninstall_result = Err("belongs to another installation".into());
        ops.fallback_cleanup_result = Err(err);

        apply_with(&paths, "v0.29.1", &installer, &mut ops).unwrap();
        assert_eq!(
            ops.events,
            vec![
                "stop_service",
                "stop_processes",
                "install_app",
                "remove_old_launchers",
                "uninstall_old_service",
                "fallback_cleanup_old_service",
            ]
        );
        let shared: MigratedFromSource =
            serde_json::from_slice(&fs::read(&shared_marker).unwrap()).unwrap();
        assert!(shared
            .warnings
            .iter()
            .any(|w| w.contains("Skipped installing the new background service")));
    }

    #[test]
    fn install_with_backup_restores_previous_bundle_on_failure_and_removes_backup_on_success() {
        let dir = tempfile::tempdir().unwrap();
        let apps = dir.path().join("Applications");
        let target = apps.join("SUZENT.app");
        let backup = apps.join("SUZENT.app.bak");
        let marker_file = target.join("Contents").join("MacOS").join("SUZENT");
        fs::create_dir_all(marker_file.parent().unwrap()).unwrap();
        fs::write(&marker_file, "old-wrapper").unwrap();

        // Failure leaves no partial install and restores the original wrapper.
        let err = install_with_backup(&target, |dest| {
            assert!(
                backup.is_dir(),
                "existing app must be moved to .bak before install"
            );
            fs::create_dir_all(dest).unwrap();
            fs::write(dest.join("partial"), "broken").unwrap();
            Err("ditto failed".into())
        })
        .unwrap_err();
        assert_eq!(err, "ditto failed");
        assert!(!backup.exists());
        assert!(!target.join("partial").exists());
        assert_eq!(fs::read_to_string(&marker_file).unwrap(), "old-wrapper");

        // Success replaces target and cleans up .bak.
        install_with_backup(&target, |dest| {
            assert!(backup.is_dir());
            let new_bin = dest.join("Contents").join("MacOS").join("SUZENT");
            fs::create_dir_all(new_bin.parent().unwrap()).unwrap();
            fs::write(&new_bin, "new-electron-app").unwrap();
            Ok(())
        })
        .unwrap();
        assert!(!backup.exists());
        assert_eq!(
            fs::read_to_string(&marker_file).unwrap(),
            "new-electron-app"
        );
    }

    #[test]
    fn metadata_bases_keep_npm_in_china_mode_while_installer_bases_use_http() {
        // Guard against SUZENT_RELEASE_BASE_URL overriding release_bases in the host env.
        if std::env::var_os("SUZENT_RELEASE_BASE_URL").is_some() {
            return;
        }
        let meta = metadata_bases_for(true, "v0.29.0");
        assert!(meta.iter().any(|base| network::is_npm_base(base)));
        let installers = installer_bases_for(true, "v0.29.0");
        assert!(installers.iter().all(|base| !network::is_npm_base(base)));
        assert!(!installers.is_empty());
    }

    #[test]
    fn hashing_an_installer_fits_a_small_thread_stack() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().join("installer");
        fs::write(&file, b"suzent").unwrap();
        let hash = std::thread::Builder::new()
            .stack_size(256 * 1024)
            .spawn(move || file_sha256(&file))
            .unwrap()
            .join()
            .unwrap()
            .unwrap();
        assert_eq!(hash, network::sha256_hex(b"suzent"));
    }

    #[test]
    fn installer_names_match_electron_builder() {
        let name = installer_asset("v1.2.3");
        if cfg!(windows) {
            assert_eq!(name, "Suzent-1.2.3-win-x64.exe");
        } else if cfg!(target_os = "macos") {
            assert!(name == "Suzent-1.2.3-mac-arm64.dmg" || name == "Suzent-1.2.3-mac-x64.dmg");
        } else {
            assert_eq!(name, "Suzent-1.2.3-linux-x86_64.AppImage");
        }
    }

    #[test]
    fn only_setup_script_shims_for_this_checkout_are_removed() {
        let dir = tempfile::tempdir().unwrap();
        let root = Path::new("/home/me/suzent");
        let ours = dir.path().join("ours");
        fs::write(
            &ours,
            "#!/usr/bin/env bash\ncd \"/home/me/suzent\"\nexec uv run suzent \"$@\"\n",
        )
        .unwrap();
        let other = dir.path().join("other");
        fs::write(
            &other,
            "#!/bin/sh\ncd \"/home/me/elsewhere\"\nexec uv run suzent \"$@\"\n",
        )
        .unwrap();
        let managed = dir.path().join("managed");
        fs::write(&managed, "#!/bin/sh\n# managed-by: suzent-desktop\n").unwrap();
        assert!(is_checkout_shim(&ours, root));
        assert!(!is_checkout_shim(&other, root));
        assert!(!is_checkout_shim(&managed, root));
        assert!(!is_checkout_shim(&dir.path().join("missing"), root));
    }
}
