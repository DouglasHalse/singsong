use serde::Serialize;
use std::collections::BTreeMap;
use std::ffi::OsStr;
use std::fs::{self, OpenOptions};
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
#[cfg(unix)]
use std::time::{Duration, Instant};
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, State};

const DATA_DIR_NAME: &str = "SingSongData";
const SIDECAR_BINARY_NAME: &str = if cfg!(windows) {
    "singsong-server.exe"
} else {
    "singsong-server"
};
const SIDECAR_ARCHIVE_NAME: &str = "singsong-server.tar.gz";

// Native Google Chrome ranks above native Chromium, and snap Chromium ranks last: a snap
// browser cannot read a profile under ~/.local/share and drags snap confinement into the
// window process.
const LINUX_CHROME_GOOGLE_NAMES: [&str; 2] = ["google-chrome", "google-chrome-stable"];
const LINUX_CHROME_GOOGLE_PATHS: [&str; 5] = [
    "/usr/local/bin/google-chrome",
    "/usr/local/bin/google-chrome-stable",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/opt/google/chrome/chrome",
];
const LINUX_CHROME_NATIVE_NAMES: [&str; 2] = ["chromium", "chromium-browser"];
const LINUX_CHROME_NATIVE_PATHS: [&str; 4] = [
    "/usr/local/bin/chromium",
    "/usr/local/bin/chromium-browser",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
];
const LINUX_CHROME_SNAP_PATHS: [&str; 1] = ["/snap/bin/chromium"];
const LINUX_SNAP_PREFIX: &str = "/snap";
const LINUX_CHROMIUM_WRAPPER: &str = "/usr/bin/chromium-browser";
const LINUX_SNAP_CHROMIUM_LAUNCHER: &str = "/snap/bin/chromium";
const CHROME_SNIFF_BYTES: usize = 8192;
#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
const SNAP_CHROME_HELP: &str = "Chromium is installed as a snap. SingSong keeps its browser \
     profile under ~/snap/chromium/common/SingSongData/chrome-profile so the confined browser \
     can use it. If the karaoke window still fails to open or cannot save your YouTube \
     sign-in, install Google Chrome (google-chrome-stable) and reopen SingSong.";

// Variables the AppImage runtime, its AppRun helper and the GTK hook export into the app;
// children inherit them and then load AppDir libraries or read AppDir data paths that do not
// match the host.
const LINUX_APPIMAGE_ENV_VARS: [&str; 16] = [
    "LD_LIBRARY_PATH",
    "LD_PRELOAD",
    "APPIMAGE",
    "OWD",
    "APPDIR",
    "GTK_DATA_PREFIX",
    "GTK_EXE_PREFIX",
    "GTK_PATH",
    "GTK_IM_MODULE_FILE",
    "GDK_PIXBUF_MODULE_FILE",
    "GSETTINGS_SCHEMA_DIR",
    "GI_TYPELIB_PATH",
    "GIO_MODULE_DIR",
    "GTK_THEME",
    "PYTHONHOME",
    "PYTHONDONTWRITEBYTECODE",
];
// These keep a host value after an AppDir entry, so only the AppDir entries are dropped.
const LINUX_APPIMAGE_FILTERED_VARS: [&str; 7] = [
    "XDG_DATA_DIRS",
    "PATH",
    "PYTHONPATH",
    "PERLLIB",
    "QT_PLUGIN_PATH",
    "GST_PLUGIN_SYSTEM_PATH",
    "GST_PLUGIN_SYSTEM_PATH_1_0",
];

struct ServerState {
    child: Mutex<Option<Child>>,
    last_error: Mutex<Option<String>>,
}

#[derive(Serialize)]
struct DesktopStatus {
    app_version: String,
    platform: String,
    os_name: Option<String>,
    server_running: bool,
    server_version: Option<String>,
    setup_complete: bool,
    busy: bool,
    now_playing_title: Option<String>,
    queue_length: usize,
    chrome_path: Option<String>,
    chrome_help: Option<String>,
    chrome_profile: Option<String>,
    sidecar_path: Option<String>,
    can_self_update: bool,
    update_hint: Option<String>,
    data_dir: String,
    logs_dir: String,
    server_error: Option<String>,
}

fn current_platform() -> &'static str {
    if cfg!(windows) {
        "windows"
    } else if cfg!(target_os = "macos") {
        "macos"
    } else {
        "linux"
    }
}

fn platform_label(platform: &str) -> &'static str {
    match platform {
        "windows" => "Windows",
        "macos" => "macOS",
        _ => "Linux",
    }
}

fn data_dir_in(base: &Path) -> PathBuf {
    base.join(DATA_DIR_NAME)
}

fn data_root(app: &AppHandle) -> Result<PathBuf, String> {
    let dir = data_dir_in(&app.path().local_data_dir().map_err(|e| e.to_string())?);
    fs::create_dir_all(dir.join("logs")).map_err(|e| e.to_string())?;
    fs::create_dir_all(dir.join("chrome-profile")).map_err(|e| e.to_string())?;
    Ok(dir)
}

fn which_in_path(name: &str) -> Option<PathBuf> {
    let path = std::env::var_os("PATH")?;
    for dir in std::env::split_paths(&path) {
        let candidate = dir.join(name);
        if !candidate.is_file() {
            continue;
        }
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            if let Ok(meta) = candidate.metadata() {
                if meta.permissions().mode() & 0o111 == 0 {
                    continue;
                }
            }
        }
        return Some(candidate);
    }
    None
}

fn push_unique(candidates: &mut Vec<PathBuf>, candidate: PathBuf) {
    if !candidates.contains(&candidate) {
        candidates.push(candidate);
    }
}

fn is_snap_path(path: &Path) -> bool {
    path.starts_with(LINUX_SNAP_PREFIX)
}

fn read_prefix(path: &Path) -> Option<String> {
    let mut file = fs::File::open(path).ok()?;
    let mut buffer = vec![0u8; CHROME_SNIFF_BYTES];
    let read = file.read(&mut buffer).ok()?;
    buffer.truncate(read);
    Some(String::from_utf8_lossy(&buffer).into_owned())
}

/// Snap Chromium is either a path inside `/snap` or Canonical's transitional
/// `/usr/bin/chromium-browser` wrapper script that execs `/snap/bin/chromium`.
fn chrome_is_snap_with(path: &Path, read: &dyn Fn(&Path) -> Option<String>) -> bool {
    if is_snap_path(path) {
        return true;
    }
    if path == Path::new(LINUX_CHROMIUM_WRAPPER) {
        return read(path)
            .map(|content| content.contains(LINUX_SNAP_CHROMIUM_LAUNCHER))
            .unwrap_or(false);
    }
    false
}

fn chrome_is_snap(path: &Path) -> bool {
    chrome_is_snap_with(path, &read_prefix)
}

/// Snap confinement cannot reach `~/.local/share`, so snap Chromium gets its profile inside
/// the snap's own `common` directory. Native Chrome/Chromium keeps the data root.
fn chrome_profile_dir(data_root: &Path, chrome: &Path, home: Option<&Path>) -> PathBuf {
    if chrome_is_snap(chrome) {
        if let Some(home) = home {
            return home
                .join("snap")
                .join("chromium")
                .join("common")
                .join(DATA_DIR_NAME)
                .join("chrome-profile");
        }
    }
    data_root.join("chrome-profile")
}

fn chrome_candidates_for(
    platform: &str,
    env_roots: &[String],
    path_lookup: &dyn Fn(&str) -> Option<PathBuf>,
) -> Vec<PathBuf> {
    let mut candidates = Vec::new();
    match platform {
        "windows" => {
            for root in env_roots {
                candidates.push(Path::new(root).join(r"Google\Chrome\Application\chrome.exe"));
            }
        }
        "macos" => {
            candidates.push(PathBuf::from(
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            ));
        }
        _ => {
            let _ = env_roots;
            for name in LINUX_CHROME_GOOGLE_NAMES {
                if let Some(found) = path_lookup(name).filter(|path| !is_snap_path(path)) {
                    push_unique(&mut candidates, found);
                }
            }
            for fixed in LINUX_CHROME_GOOGLE_PATHS {
                push_unique(&mut candidates, PathBuf::from(fixed));
            }
            for name in LINUX_CHROME_NATIVE_NAMES {
                if let Some(found) = path_lookup(name).filter(|path| !is_snap_path(path)) {
                    push_unique(&mut candidates, found);
                }
            }
            for fixed in LINUX_CHROME_NATIVE_PATHS {
                push_unique(&mut candidates, PathBuf::from(fixed));
            }
            for fixed in LINUX_CHROME_SNAP_PATHS {
                push_unique(&mut candidates, PathBuf::from(fixed));
            }
        }
    }
    candidates
}

fn chrome_candidates() -> Vec<PathBuf> {
    let roots: Vec<String> = ["PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"]
        .iter()
        .filter_map(|key| std::env::var(key).ok())
        .collect();
    chrome_candidates_for(current_platform(), &roots, &which_in_path)
}

fn chrome_path() -> Option<PathBuf> {
    chrome_candidates()
        .into_iter()
        .find(|candidate| candidate.is_file())
}

fn chrome_help(found: Option<&Path>) -> Option<String> {
    if let Some(path) = found {
        #[cfg(target_os = "linux")]
        {
            if chrome_is_snap(path) {
                return Some(SNAP_CHROME_HELP.to_string());
            }
        }
        let _ = path;
        return None;
    }
    Some(match current_platform() {
        "windows" => {
            "Google Chrome is required for the karaoke host window (YouTube Premium, microphones, \
             Cast). Install Chrome and reopen SingSong."
                .to_string()
        }
        "macos" => {
            "Google Chrome is required for the karaoke host window (YouTube Premium, microphones, \
             Cast). Install Google Chrome and reopen SingSong."
                .to_string()
        }
        _ => {
            "Google Chrome or Chromium is required for the karaoke host window (YouTube Premium, \
             microphones, Cast). Install google-chrome-stable (recommended) or chromium and \
             reopen SingSong."
                .to_string()
        }
    })
}

fn sidecar_binary_name() -> &'static str {
    SIDECAR_BINARY_NAME
}

fn sidecar_candidates(resource_dir: Option<&Path>, manifest_dir: Option<&Path>) -> Vec<PathBuf> {
    let mut candidates = Vec::new();
    if let Some(resource) = resource_dir {
        candidates.push(
            resource
                .join("resources")
                .join("singsong-server")
                .join(sidecar_binary_name()),
        );
        candidates.push(
            resource
                .join("singsong-server")
                .join(sidecar_binary_name()),
        );
    }
    if let Some(manifest) = manifest_dir {
        candidates.push(
            manifest
                .join("resources")
                .join("singsong-server")
                .join(sidecar_binary_name()),
        );
    }
    candidates
}

fn debug_manifest_dir() -> Option<&'static Path> {
    if cfg!(debug_assertions) {
        Some(Path::new(env!("CARGO_MANIFEST_DIR")))
    } else {
        None
    }
}

fn sidecar_executable(app: &AppHandle) -> Result<PathBuf, String> {
    let resource = app.path().resource_dir().ok();
    let candidates = sidecar_candidates(resource.as_deref(), debug_manifest_dir());
    for candidate in &candidates {
        if candidate.is_file() {
            return Ok(candidate.clone());
        }
    }
    #[cfg(target_os = "linux")]
    {
        return ensure_sidecar_extracted(app);
    }
    #[cfg(not(target_os = "linux"))]
    Err(format!(
        "{} not found; checked {:?}",
        sidecar_binary_name(),
        candidates
    ))
}

#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
fn sidecar_archive_candidates(resource_dir: Option<&Path>, manifest_dir: Option<&Path>) -> Vec<PathBuf> {
    let mut candidates = Vec::new();
    if let Some(resource) = resource_dir {
        candidates.push(resource.join("resources").join(SIDECAR_ARCHIVE_NAME));
        candidates.push(resource.join(SIDECAR_ARCHIVE_NAME));
    }
    if let Some(manifest) = manifest_dir {
        candidates.push(manifest.join("resources").join(SIDECAR_ARCHIVE_NAME));
    }
    candidates
}

#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
fn runtime_sidecar_dir(data_root: &Path, version: &str) -> PathBuf {
    data_root.join("runtime").join(version).join("singsong-server")
}

#[cfg(target_os = "linux")]
fn extract_sidecar_archive(archive: &Path, target: &Path) -> Result<(), String> {
    let file = fs::File::open(archive).map_err(|e| e.to_string())?;
    let decoder = flate2::read::GzDecoder::new(std::io::BufReader::new(file));
    let mut bundle = tar::Archive::new(decoder);
    bundle.unpack(target).map_err(|e| e.to_string())
}

#[cfg(target_os = "linux")]
fn ensure_sidecar_extracted(app: &AppHandle) -> Result<PathBuf, String> {
    let resource = app.path().resource_dir().ok();
    let candidates = sidecar_archive_candidates(resource.as_deref(), debug_manifest_dir());
    let archive = candidates
        .iter()
        .find(|candidate| candidate.is_file())
        .cloned()
        .ok_or_else(|| {
            format!(
                "{} not found; checked sidecar directory and archive candidates {:?}",
                sidecar_binary_name(),
                candidates
            )
        })?;
    let root = data_root(app)?;
    let version = app.package_info().version.to_string();
    let runtime = root.join("runtime");
    let target = runtime.join(&version);
    let exe = runtime_sidecar_dir(&root, &version).join(sidecar_binary_name());
    let marker = target.join(".extracted");

    let meta = fs::metadata(&archive).map_err(|e| e.to_string())?;
    let modified = meta
        .modified()
        .ok()
        .and_then(|time| time.duration_since(std::time::UNIX_EPOCH).ok())
        .map(|duration| duration.as_secs())
        .unwrap_or(0);
    let stamp = format!("{}:{}", meta.len(), modified);
    let current = fs::read_to_string(&marker).unwrap_or_default();
    if !exe.is_file() || current.trim() != stamp {
        if target.exists() {
            fs::remove_dir_all(&target).map_err(|e| e.to_string())?;
        }
        fs::create_dir_all(&target).map_err(|e| e.to_string())?;
        extract_sidecar_archive(&archive, &target)?;
        fs::write(&marker, &stamp).map_err(|e| e.to_string())?;
        if let Ok(entries) = fs::read_dir(&runtime) {
            for entry in entries.flatten() {
                let path = entry.path();
                if path != target && path.is_dir() {
                    let _ = fs::remove_dir_all(&path);
                }
            }
        }
    }
    if !exe.is_file() {
        return Err(format!(
            "bundled server archive did not contain {} (checked {})",
            sidecar_binary_name(),
            exe.display()
        ));
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        if let Ok(meta) = fs::metadata(&exe) {
            let mut permissions = meta.permissions();
            if permissions.mode() & 0o111 == 0 {
                permissions.set_mode(0o755);
                let _ = fs::set_permissions(&exe, permissions);
            }
        }
    }
    Ok(exe)
}

struct UpdateSupport {
    can_self_update: bool,
    hint: Option<String>,
}

fn update_support(platform: &str, appimage: Option<&str>) -> UpdateSupport {
    match platform {
        "windows" => UpdateSupport {
            can_self_update: true,
            hint: None,
        },
        "linux" => {
            let is_appimage = appimage.map(|value| !value.trim().is_empty()).unwrap_or(false);
            if is_appimage {
                UpdateSupport {
                    can_self_update: true,
                    hint: None,
                }
            } else {
                UpdateSupport {
                    can_self_update: false,
                    hint: Some(
                        "This SingSong was installed from a .deb package. In-app install only \
                         supports the AppImage: download the latest .deb or AppImage from GitHub \
                         Releases and install it with your package manager \
                         (sudo apt install ./SingSong_<version>_amd64.deb)."
                            .to_string(),
                    ),
                }
            }
        }
        _ => UpdateSupport {
            can_self_update: false,
            hint: Some(
                "In-app updates are supported on Windows and Linux AppImage builds only."
                    .to_string(),
            ),
        },
    }
}

fn current_update_support() -> UpdateSupport {
    let appimage = std::env::var("APPIMAGE").ok();
    update_support(current_platform(), appimage.as_deref())
}

#[cfg(target_os = "linux")]
fn linux_distro_name(content: &str) -> Option<String> {
    content.lines().find_map(|line| {
        line.strip_prefix("PRETTY_NAME=")
            .map(|value| value.trim().trim_matches('"').to_string())
            .filter(|value| !value.is_empty())
    })
}

fn os_name() -> Option<String> {
    #[cfg(target_os = "linux")]
    {
        fs::read_to_string("/etc/os-release")
            .ok()
            .and_then(|content| linux_distro_name(&content))
    }
    #[cfg(not(target_os = "linux"))]
    {
        None
    }
}

/// Environment for external children of the AppImage: the variables the AppImage runtime, its
/// AppRun helper and the GTK hook export are removed and AppDir entries are filtered out of
/// the list variables (`PATH`, `XDG_DATA_DIRS`, `PYTHONPATH`, …), so host binaries
/// (`xdg-open`, Chrome, `kill`, the sidecar) do not load AppDir libraries or GTK data paths.
/// Without `APPDIR` (deb and dev runs) the environment is returned unchanged.
#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
fn sanitize_child_env(env: &BTreeMap<String, String>) -> BTreeMap<String, String> {
    let appdir = env
        .get("APPDIR")
        .map(String::as_str)
        .filter(|value| !value.is_empty());
    let Some(appdir) = appdir else {
        return env.clone();
    };
    let mut sanitized = env.clone();
    for key in LINUX_APPIMAGE_ENV_VARS {
        sanitized.remove(key);
    }
    for key in LINUX_APPIMAGE_FILTERED_VARS {
        let Some(value) = sanitized.get(key).cloned() else {
            continue;
        };
        match filter_appdir_entries(&value, appdir) {
            Some(filtered) => {
                sanitized.insert(key.to_string(), filtered);
            }
            None => {
                sanitized.remove(key);
            }
        }
    }
    sanitized
}

#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
fn filter_appdir_entries(value: &str, appdir: &str) -> Option<String> {
    let appdir = appdir.trim_end_matches('/');
    let kept: Vec<&str> = value
        .split(':')
        .filter(|entry| !entry.is_empty() && !entry_inside_dir(entry, appdir))
        .collect();
    if kept.is_empty() {
        None
    } else {
        Some(kept.join(":"))
    }
}

/// Path boundary check: `/tmp/.mount_A/usr/lib` is under `/tmp/.mount_A`, `/tmp/.mount_AB` is not.
#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
fn entry_inside_dir(entry: &str, dir: &str) -> bool {
    if dir.is_empty() {
        return false;
    }
    match entry.strip_prefix(dir) {
        Some("") => true,
        Some(rest) => rest.starts_with('/'),
        None => false,
    }
}

#[cfg(target_os = "linux")]
fn current_env_map() -> BTreeMap<String, String> {
    std::env::vars_os()
        .filter_map(|(key, value)| Some((key.into_string().ok()?, value.into_string().ok()?)))
        .collect()
}

#[cfg(target_os = "linux")]
fn apply_child_env_sanitization(command: &mut Command, env: &BTreeMap<String, String>) {
    command.env_clear();
    command.envs(sanitize_child_env(env));
}

/// Every external process the control center launches goes through here. On Linux the child
/// gets the sanitized environment; the app's own environment is left alone (WebKit and the
/// AppImage self-update read `APPIMAGE`/`APPDIR` from it).
fn sanitized_command(program: impl AsRef<OsStr>) -> Command {
    #[cfg(target_os = "linux")]
    {
        let mut command = Command::new(program);
        apply_child_env_sanitization(&mut command, &current_env_map());
        command
    }
    #[cfg(not(target_os = "linux"))]
    {
        Command::new(program)
    }
}

fn spawn_server(app: &AppHandle) -> Result<Child, String> {
    let root = data_root(app)?;
    let exe = sidecar_executable(app)?;
    let log = OpenOptions::new()
        .create(true)
        .append(true)
        .open(root.join("logs").join("server.log"))
        .map_err(|e| e.to_string())?;
    let log_err = log.try_clone().map_err(|e| e.to_string())?;
    let mut command = sanitized_command(exe);
    command
        .arg("--data-dir")
        .arg(&root)
        .arg("--port")
        .arg("8765")
        .stdin(Stdio::null())
        .stdout(Stdio::from(log))
        .stderr(Stdio::from(log_err));
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000); // CREATE_NO_WINDOW
    }
    command.spawn().map_err(|e| e.to_string())
}

#[cfg(unix)]
fn terminate_child(child: &mut Child) {
    // uvicorn shuts down cleanly on SIGTERM; fall back to SIGKILL after a grace period.
    let _ = sanitized_command("kill")
        .arg("-TERM")
        .arg(child.id().to_string())
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
    let deadline = Instant::now() + Duration::from_secs(5);
    loop {
        match child.try_wait() {
            Ok(Some(_)) => return,
            Ok(None) if Instant::now() < deadline => {
                std::thread::sleep(Duration::from_millis(50));
            }
            _ => break,
        }
    }
    let _ = child.kill();
    let _ = child.wait();
}

#[cfg(not(unix))]
fn terminate_child(child: &mut Child) {
    let _ = child.kill();
    let _ = child.wait();
}

fn stop_child(state: &ServerState) {
    if let Ok(mut guard) = state.child.lock() {
        if let Some(mut child) = guard.take() {
            terminate_child(&mut child);
        }
    }
}

fn open_folder(path: &Path) -> Result<(), String> {
    fs::create_dir_all(path).map_err(|e| e.to_string())?;
    #[cfg(windows)]
    let result = sanitized_command("explorer").arg(path).spawn();
    #[cfg(target_os = "macos")]
    let result = sanitized_command("open").arg(path).spawn();
    #[cfg(all(unix, not(target_os = "macos")))]
    let result = sanitized_command("xdg-open").arg(path).spawn();
    result.map(|_| ()).map_err(|e| e.to_string())
}

fn open_in_chrome(app: &AppHandle, page: &str) -> Result<(), String> {
    let chrome = chrome_path().ok_or_else(|| {
        chrome_help(None)
            .unwrap_or_else(|| "Google Chrome was not found.".to_string())
    })?;
    let root = data_root(app)?;
    let home = app.path().home_dir().ok();
    let profile = chrome_profile_dir(&root, &chrome, home.as_deref());
    fs::create_dir_all(&profile).map_err(|e| e.to_string())?;
    let version = app.package_info().version.to_string();
    let separator = if page.contains('?') { '&' } else { '?' };
    sanitized_command(&chrome)
        .arg(format!("--app=http://localhost:8765{page}{separator}v={version}"))
        .arg(format!("--user-data-dir={}", profile.display()))
        .arg("--no-first-run")
        .arg("--no-default-browser-check")
        .spawn()
        .map_err(|e| e.to_string())?;
    Ok(())
}

fn show_main(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.set_focus();
    }
}

#[tauri::command]
async fn desktop_status(
    app: AppHandle,
    state: State<'_, ServerState>,
) -> Result<DesktopStatus, String> {
    let root = data_root(&app)?;
    let mut server_running = false;
    let mut server_version = None;
    let mut setup_complete = false;
    let mut busy = false;
    let mut now_playing_title = None;
    let mut queue_length = 0usize;
    let server_error = state.last_error.lock().ok().and_then(|g| g.clone());

    if let Ok(client) = reqwest::Client::builder()
        .timeout(std::time::Duration::from_millis(800))
        .build()
    {
        if let Ok(response) = client.get("http://127.0.0.1:8765/api/health").send().await {
            if response.status().is_success() {
                if let Ok(health) = response.json::<serde_json::Value>().await {
                    server_running =
                        health.get("app").and_then(|v| v.as_str()) == Some("singsong");
                    server_version = health
                        .get("server_version")
                        .and_then(|v| v.as_str())
                        .map(str::to_string);
                }
            }
        }
        if server_running {
            if let Ok(response) = client.get("http://127.0.0.1:8765/api/room").send().await {
                if response.status().is_success() {
                    if let Ok(room) = response.json::<serde_json::Value>().await {
                        setup_complete = room
                            .get("setup_complete")
                            .and_then(|v| v.as_bool())
                            .unwrap_or(false);
                        if let Some(now) = room.pointer("/state/now_playing") {
                            if !now.is_null() {
                                busy = true;
                                now_playing_title = now
                                    .get("title")
                                    .and_then(|v| v.as_str())
                                    .map(str::to_string);
                            }
                        }
                        queue_length = room
                            .pointer("/state/queue")
                            .and_then(|v| v.as_array())
                            .map(|a| a.len())
                            .unwrap_or(0);
                        if queue_length > 0 {
                            busy = true;
                        }
                    }
                }
            }
        }
    }

    let chrome = chrome_path();
    let home = app.path().home_dir().ok();
    let chrome_profile = chrome
        .as_ref()
        .map(|path| chrome_profile_dir(&root, path, home.as_deref()));
    let support = current_update_support();
    let platform = current_platform();
    Ok(DesktopStatus {
        app_version: app.package_info().version.to_string(),
        platform: platform_label(platform).to_string(),
        os_name: os_name(),
        server_running,
        server_version,
        setup_complete,
        busy,
        now_playing_title,
        queue_length,
        chrome_path: chrome.as_ref().map(|p| p.display().to_string()),
        chrome_help: chrome_help(chrome.as_deref()),
        chrome_profile: chrome_profile.as_ref().map(|p| p.display().to_string()),
        sidecar_path: sidecar_executable(&app)
            .ok()
            .map(|p| p.display().to_string()),
        can_self_update: support.can_self_update,
        update_hint: support.hint,
        data_dir: root.display().to_string(),
        logs_dir: root.join("logs").display().to_string(),
        server_error,
    })
}

#[tauri::command]
fn open_host(app: AppHandle) -> Result<(), String> {
    open_in_chrome(&app, "/host")
}

#[tauri::command]
fn open_setup(app: AppHandle) -> Result<(), String> {
    open_in_chrome(&app, "/start")
}

#[tauri::command]
fn open_data_dir(app: AppHandle) -> Result<(), String> {
    open_folder(&data_root(&app)?)
}

#[tauri::command]
fn open_logs(app: AppHandle) -> Result<(), String> {
    open_folder(&data_root(&app)?.join("logs"))
}

#[tauri::command]
fn stop_server(state: State<'_, ServerState>) {
    stop_child(&state);
}

#[tauri::command]
fn start_server(app: AppHandle, state: State<'_, ServerState>) -> Result<(), String> {
    if state.child.lock().map(|g| g.is_some()).unwrap_or(false) {
        return Ok(());
    }
    let child = spawn_server(&app)?;
    if let Ok(mut guard) = state.child.lock() {
        *guard = Some(child);
    }
    if let Ok(mut err) = state.last_error.lock() {
        *err = None;
    }
    Ok(())
}

#[tauri::command]
fn quit_app(app: AppHandle, state: State<'_, ServerState>) {
    stop_child(&state);
    app.exit(0);
}

#[tauri::command]
fn clear_cache(app: AppHandle, kind: String) -> Result<(), String> {
    let name = match kind.as_str() {
        "audio" => "audio_cache",
        "prep" => "prep_cache",
        _ => return Err("Unknown cache kind.".to_string()),
    };
    let dir = data_root(&app)?.join(name);
    if dir.exists() {
        fs::remove_dir_all(&dir).map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
async fn diagnostics(
    app: AppHandle,
    state: State<'_, ServerState>,
) -> Result<String, String> {
    let s = desktop_status(app, state).await?;
    let platform_line = match s.os_name {
        Some(ref os) => format!("{} ({})", s.platform, os),
        None => s.platform.clone(),
    };
    let update_line = if s.can_self_update {
        "in-app (signed GitHub Releases)".to_string()
    } else {
        "package-managed (install releases manually)".to_string()
    };
    Ok(format!(
        "SingSong {}\nPlatform: {}\nServer running: {}\nServer version: {}\nSetup complete: {}\nParty busy: {}\nNow playing: {}\nQueue length: {}\nChrome: {}\nChrome note: {}\nChrome profile: {}\nSidecar: {}\nSelf-update: {}\nUpdate note: {}\nData: {}\nLogs: {}\nServer error: {}\n",
        s.app_version,
        platform_line,
        s.server_running,
        s.server_version.unwrap_or_else(|| "n/a".into()),
        s.setup_complete,
        s.busy,
        s.now_playing_title.unwrap_or_else(|| "none".into()),
        s.queue_length,
        s.chrome_path.unwrap_or_else(|| "not found".into()),
        s.chrome_help.unwrap_or_else(|| "none".into()),
        s.chrome_profile.unwrap_or_else(|| "not found".into()),
        s.sidecar_path.unwrap_or_else(|| "not found".into()),
        update_line,
        s.update_hint.unwrap_or_else(|| "none".into()),
        s.data_dir,
        s.logs_dir,
        s.server_error.unwrap_or_else(|| "none".into()),
    ))
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_autostart::init(
            tauri_plugin_autostart::MacosLauncher::LaunchAgent,
            Some(vec!["--hidden"]),
        ))
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.show();
                let _ = window.set_focus();
            }
        }))
        .invoke_handler(tauri::generate_handler![
            desktop_status,
            open_host,
            open_setup,
            open_data_dir,
            open_logs,
            stop_server,
            start_server,
            quit_app,
            clear_cache,
            diagnostics
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            let (child, error) = match spawn_server(&handle) {
                Ok(child) => (Some(child), None),
                Err(err) => (None, Some(err)),
            };
            app.manage(ServerState {
                child: Mutex::new(child),
                last_error: Mutex::new(error),
            });

            let show = MenuItem::with_id(app, "show", "Open SingSong", true, None::<&str>)?;
            let host = MenuItem::with_id(app, "host", "Start party", true, None::<&str>)?;
            let setup = MenuItem::with_id(app, "setup", "Open setup", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Quit SingSong", true, None::<&str>)?;
            let menu = Menu::with_items(
                app,
                &[&show, &host, &setup, &PredefinedMenuItem::separator(app)?, &quit],
            )?;
            let icon = app
                .default_window_icon()
                .cloned()
                .ok_or("missing application icon")?;
            // A Linux desktop without an AppIndicator host has no tray; keep the app usable.
            let tray = TrayIconBuilder::with_id("main-tray")
                .icon(icon)
                .tooltip("SingSong")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "show" => show_main(app),
                    "host" => {
                        let _ = open_in_chrome(app, "/host");
                    }
                    "setup" => {
                        let _ = open_in_chrome(app, "/start");
                    }
                    "quit" => {
                        stop_child(app.state::<ServerState>().inner());
                        app.exit(0);
                    }
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        show_main(tray.app_handle());
                    }
                })
                .build(app);
            if let Err(err) = tray {
                eprintln!("SingSong tray icon unavailable: {err}");
            }

            if std::env::args().any(|arg| arg == "--hidden") {
                if let Some(window) = app.get_webview_window("main") {
                    let _ = window.hide();
                }
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building SingSong")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                let state = app.state::<ServerState>();
                stop_child(state.inner());
            }
        });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sidecar_binary_name_matches_platform_suffix() {
        let expected = if cfg!(windows) {
            "singsong-server.exe"
        } else {
            "singsong-server"
        };
        assert_eq!(sidecar_binary_name(), expected);
    }

    #[test]
    fn sidecar_candidates_use_resource_and_dev_paths() {
        let resource = Path::new("/opt/singsong/resources");
        let manifest = Path::new("/dev/singsong/desktop/src-tauri");
        let candidates = sidecar_candidates(Some(resource), Some(manifest));
        assert_eq!(candidates.len(), 3);
        assert_eq!(
            candidates[0],
            resource
                .join("resources")
                .join("singsong-server")
                .join(sidecar_binary_name())
        );
        assert_eq!(
            candidates[1],
            resource.join("singsong-server").join(sidecar_binary_name())
        );
        assert_eq!(
            candidates[2],
            manifest
                .join("resources")
                .join("singsong-server")
                .join(sidecar_binary_name())
        );
        assert_eq!(sidecar_candidates(Some(resource), None).len(), 2);
        assert_eq!(sidecar_candidates(None, Some(manifest)).len(), 1);
    }

    #[test]
    fn data_dir_in_appends_product_data_folder() {
        assert_eq!(
            data_dir_in(Path::new("/home/user/.local/share")),
            PathBuf::from("/home/user/.local/share/SingSongData")
        );
        assert_eq!(
            data_dir_in(Path::new(r"C:\Users\user\AppData\Local")),
            PathBuf::from(r"C:\Users\user\AppData\Local").join("SingSongData")
        );
    }

    #[test]
    fn chrome_candidates_windows_uses_program_roots() {
        let roots = vec![
            r"C:\Program Files".to_string(),
            r"C:\Users\me\AppData\Local".to_string(),
        ];
        let candidates = chrome_candidates_for("windows", &roots, &|_| None);
        assert_eq!(candidates.len(), 2);
        assert!(candidates[0]
            .to_string_lossy()
            .ends_with(r"Google\Chrome\Application\chrome.exe"));
        assert!(candidates[1]
            .to_string_lossy()
            .starts_with(r"C:\Users\me\AppData\Local"));
    }

    #[test]
    fn chrome_candidates_linux_ranks_native_before_snap() {
        let lookup = |name: &str| {
            if name == "google-chrome-stable" {
                Some(PathBuf::from("/usr/bin/google-chrome-stable"))
            } else {
                None
            }
        };
        let candidates = chrome_candidates_for("linux", &[], &lookup);
        assert_eq!(candidates[0], PathBuf::from("/usr/bin/google-chrome-stable"));
        assert!(candidates.contains(&PathBuf::from("/opt/google/chrome/chrome")));
        assert!(candidates.contains(&PathBuf::from("/snap/bin/chromium")));
        assert_eq!(
            candidates
                .iter()
                .filter(|candidate| **candidate == PathBuf::from("/usr/bin/google-chrome-stable"))
                .count(),
            1
        );
        assert_eq!(
            candidates.len(),
            LINUX_CHROME_GOOGLE_PATHS.len()
                + LINUX_CHROME_NATIVE_PATHS.len()
                + LINUX_CHROME_SNAP_PATHS.len()
        );
    }

    #[test]
    fn chrome_candidates_linux_prefers_native_chrome_over_snap() {
        let lookup = |name: &str| match name {
            "chromium" => Some(PathBuf::from("/snap/bin/chromium")),
            "chromium-browser" => Some(PathBuf::from("/usr/bin/chromium-browser")),
            _ => None,
        };
        let candidates = chrome_candidates_for("linux", &[], &lookup);
        let snap = PathBuf::from("/snap/bin/chromium");
        assert_eq!(candidates.last(), Some(&snap));
        assert_eq!(
            candidates.iter().filter(|candidate| **candidate == snap).count(),
            1,
            "a PATH result under /snap must not be added as a native candidate"
        );
        let index = |path: &str| {
            candidates
                .iter()
                .position(|candidate| candidate == Path::new(path))
                .unwrap_or_else(|| panic!("{path} missing from {candidates:?}"))
        };
        assert!(index("/usr/bin/chromium-browser") < index("/snap/bin/chromium"));
        assert!(index("/usr/bin/google-chrome") < index("/usr/bin/chromium-browser"));
        assert!(index("/snap/bin/chromium") == candidates.len() - 1);
    }

    #[test]
    fn chrome_candidates_linux_never_rank_snap_paths_as_native() {
        let lookup = |_: &str| Some(PathBuf::from("/snap/bin/chromium"));
        let candidates = chrome_candidates_for("linux", &[], &lookup);
        let snap = PathBuf::from("/snap/bin/chromium");
        assert_eq!(candidates.iter().filter(|candidate| **candidate == snap).count(), 1);
        assert_eq!(candidates.last(), Some(&snap));
        let index = |path: &str| {
            candidates
                .iter()
                .position(|candidate| candidate == Path::new(path))
                .unwrap()
        };
        assert!(index("/opt/google/chrome/chrome") < index("/usr/bin/chromium"));
        assert!(index("/usr/bin/chromium") < candidates.len() - 1);
    }

    #[test]
    fn chrome_candidates_linux_keeps_non_snap_path_results() {
        let lookup = |name: &str| {
            if name == "chromium" {
                Some(PathBuf::from("/home/douglas/.local/bin/chromium"))
            } else {
                None
            }
        };
        let candidates = chrome_candidates_for("linux", &[], &lookup);
        let index = |path: &str| {
            candidates
                .iter()
                .position(|candidate| candidate == Path::new(path))
                .unwrap()
        };
        assert!(index("/home/douglas/.local/bin/chromium") < index("/usr/bin/chromium"));
        assert!(index("/usr/bin/chromium") < index("/snap/bin/chromium"));
    }

    #[test]
    fn update_support_distinguishes_appimage_and_deb() {
        let appimage = update_support("linux", Some("/home/me/Downloads/SingSong.AppImage"));
        assert!(appimage.can_self_update);
        assert!(appimage.hint.is_none());
        let deb = update_support("linux", None);
        assert!(!deb.can_self_update);
        let hint = deb.hint.unwrap_or_default();
        assert!(hint.contains(".deb"));
        assert!(hint.contains("AppImage"));
        let empty = update_support("linux", Some("  "));
        assert!(!empty.can_self_update);
        let windows = update_support("windows", None);
        assert!(windows.can_self_update);
    }

    #[test]
    fn chrome_help_is_none_when_chrome_found() {
        assert!(chrome_help(Some(Path::new("/usr/bin/google-chrome"))).is_none());
        assert!(chrome_help(None).is_some());
    }

    #[test]
    fn snap_chrome_help_names_the_snap_profile_and_chrome_fallback() {
        let help = SNAP_CHROME_HELP;
        assert!(help.contains("snap/chromium/common/SingSongData/chrome-profile"), "{help}");
        assert!(help.contains("google-chrome-stable"), "{help}");
    }

    #[test]
    fn chrome_is_snap_detects_snap_paths_and_transitional_wrapper() {
        let wrapper = |_: &Path| Some("#!/bin/sh\nexec /snap/bin/chromium \"$@\"\n".to_string());
        let binary = |_: &Path| Some("\u{7f}ELF native chromium".to_string());
        let unreadable = |_: &Path| None;
        assert!(is_snap_path(Path::new("/snap/bin/chromium")));
        assert!(!is_snap_path(Path::new("/snapshot/chromium")));
        assert!(!is_snap_path(Path::new("/usr/bin/chromium-browser")));
        assert!(chrome_is_snap_with(Path::new("/snap/bin/chromium"), &wrapper));
        assert!(chrome_is_snap_with(Path::new("/snap/bin/chromium"), &unreadable));
        assert!(chrome_is_snap_with(Path::new("/usr/bin/chromium-browser"), &wrapper));
        assert!(!chrome_is_snap_with(Path::new("/usr/bin/chromium-browser"), &binary));
        assert!(!chrome_is_snap_with(Path::new("/usr/bin/chromium-browser"), &unreadable));
        assert!(!chrome_is_snap_with(Path::new("/usr/bin/chromium"), &wrapper));
        assert!(!chrome_is_snap_with(Path::new("/usr/bin/google-chrome"), &wrapper));
    }

    #[test]
    fn chrome_profile_dir_uses_snap_common_for_snap_chromium() {
        let data_root = Path::new("/home/douglas/.local/share/SingSongData");
        let home = Path::new("/home/douglas");
        assert_eq!(
            chrome_profile_dir(data_root, Path::new("/usr/bin/google-chrome"), Some(home)),
            data_root.join("chrome-profile")
        );
        assert_eq!(
            chrome_profile_dir(data_root, Path::new("/snap/bin/chromium"), Some(home)),
            PathBuf::from("/home/douglas/snap/chromium/common/SingSongData/chrome-profile")
        );
        assert_eq!(
            chrome_profile_dir(data_root, Path::new("/snap/bin/chromium"), None),
            data_root.join("chrome-profile")
        );
    }

    fn env_map(pairs: &[(&str, &str)]) -> BTreeMap<String, String> {
        pairs
            .iter()
            .map(|(key, value)| (key.to_string(), value.to_string()))
            .collect()
    }

    #[test]
    fn sanitize_child_env_removes_appimage_pollution() {
        let appdir = "/tmp/.mount_SingSoNmBmEb";
        let env = env_map(&[
            ("APPDIR", appdir),
            ("APPIMAGE", "/home/douglas/Downloads/SingSong_0.1.0_amd64.AppImage"),
            ("OWD", "/home/douglas/Downloads"),
            ("LD_LIBRARY_PATH", "/tmp/.mount_SingSoNmBmEb/usr/lib"),
            ("LD_PRELOAD", "/tmp/.mount_SingSoNmBmEb/usr/lib/libpreload.so"),
            ("GTK_DATA_PREFIX", appdir),
            ("GTK_EXE_PREFIX", "/tmp/.mount_SingSoNmBmEb//usr"),
            ("GTK_PATH", "/tmp/.mount_SingSoNmBmEb//usr/lib/gtk-3.0"),
            (
                "GTK_IM_MODULE_FILE",
                "/tmp/.mount_SingSoNmBmEb//usr/lib/gtk-3.0/3.0.0/immodules.cache",
            ),
            (
                "GDK_PIXBUF_MODULE_FILE",
                "/tmp/.mount_SingSoNmBmEb//usr/lib/gdk-pixbuf-2.0/2.10.0/loaders.cache",
            ),
            ("GSETTINGS_SCHEMA_DIR", "/tmp/.mount_SingSoNmBmEb//usr/share/glib-2.0/schemas"),
            ("GI_TYPELIB_PATH", "/tmp/.mount_SingSoNmBmEb//usr/lib/girepository-1.0"),
            ("GIO_MODULE_DIR", "/tmp/.mount_SingSoNmBmEb//usr/lib/gio/modules"),
            ("GTK_THEME", "Adwaita:dark"),
            (
                "PATH",
                "/tmp/.mount_SingSoNmBmEb/usr/bin:/usr/local/bin:/snap/bin:/usr/bin:/bin",
            ),
            (
                "XDG_DATA_DIRS",
                "/tmp/.mount_SingSoNmBmEb/usr/share:/usr/share/ubuntu:/var/lib/snapd/desktop:/usr/share",
            ),
            ("HOME", "/home/douglas"),
            ("USER", "douglas"),
            ("DISPLAY", ":0"),
            ("WAYLAND_DISPLAY", "wayland-0"),
            ("XDG_RUNTIME_DIR", "/run/user/1000"),
            ("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1000/bus"),
            ("XAUTHORITY", "/home/douglas/.Xauthority"),
            ("LANG", "en_US.UTF-8"),
            ("PULSE_SERVER", "unix:/run/user/1000/pulse/native"),
            ("PYTHONHOME", "/tmp/.mount_SingSoNmBmEb/usr/"),
            ("PYTHONDONTWRITEBYTECODE", "1"),
            ("PYTHONPATH", "/tmp/.mount_SingSoNmBmEb/usr/share/pyshared/:/home/douglas/pylibs"),
            ("PERLLIB", "/tmp/.mount_SingSoNmBmEb/usr/share/perl5/:"),
            ("QT_PLUGIN_PATH", "/tmp/.mount_SingSoNmBmEb/usr/lib/qt5/plugins/"),
            ("GST_PLUGIN_SYSTEM_PATH", "/tmp/.mount_SingSoNmBmEb/usr/lib/gstreamer:"),
            ("GST_PLUGIN_SYSTEM_PATH_1_0", "/tmp/.mount_SingSoNmBmEb/usr/lib/gstreamer-1.0:"),
        ]);
        let sanitized = sanitize_child_env(&env);
        for key in LINUX_APPIMAGE_ENV_VARS {
            assert!(!sanitized.contains_key(key), "{key} must not reach children");
        }
        assert!(!sanitized.contains_key("QT_PLUGIN_PATH"));
        assert!(!sanitized.contains_key("GST_PLUGIN_SYSTEM_PATH"));
        assert!(!sanitized.contains_key("GST_PLUGIN_SYSTEM_PATH_1_0"));
        assert!(!sanitized.contains_key("PERLLIB"));
        assert_eq!(
            sanitized.get("PYTHONPATH").map(String::as_str),
            Some("/home/douglas/pylibs"),
            "host PYTHONPATH entries survive AppDir filtering"
        );
        assert_eq!(
            sanitized.get("PATH").map(String::as_str),
            Some("/usr/local/bin:/snap/bin:/usr/bin:/bin")
        );
        assert_eq!(
            sanitized.get("XDG_DATA_DIRS").map(String::as_str),
            Some("/usr/share/ubuntu:/var/lib/snapd/desktop:/usr/share")
        );
        for key in [
            "HOME",
            "USER",
            "DISPLAY",
            "WAYLAND_DISPLAY",
            "XDG_RUNTIME_DIR",
            "DBUS_SESSION_BUS_ADDRESS",
            "XAUTHORITY",
            "LANG",
            "PULSE_SERVER",
        ] {
            assert_eq!(sanitized.get(key), env.get(key), "{key} must be preserved");
        }
        let mut surviving: Vec<&str> = sanitized.keys().map(String::as_str).collect();
        surviving.sort();
        assert_eq!(
            surviving,
            vec![
                "DBUS_SESSION_BUS_ADDRESS",
                "DISPLAY",
                "HOME",
                "LANG",
                "PATH",
                "PULSE_SERVER",
                "PYTHONPATH",
                "USER",
                "WAYLAND_DISPLAY",
                "XAUTHORITY",
                "XDG_DATA_DIRS",
                "XDG_RUNTIME_DIR",
            ]
        );
        assert_eq!(env.get("APPDIR").map(String::as_str), Some(appdir));
    }

    #[test]
    fn sanitize_child_env_keeps_entries_outside_the_mount() {
        let env = env_map(&[
            ("APPDIR", "/tmp/.mount_SingSoNmBmEb/"),
            (
                "PATH",
                "/tmp/.mount_Other/usr/bin:/tmp/.mount_SingSoNmBmEb2/usr/bin:/usr/bin",
            ),
            ("XDG_DATA_DIRS", "/tmp/.mount_SingSoNmBmEbx/share:/usr/share"),
        ]);
        let sanitized = sanitize_child_env(&env);
        assert_eq!(
            sanitized.get("PATH").map(String::as_str),
            Some("/tmp/.mount_Other/usr/bin:/tmp/.mount_SingSoNmBmEb2/usr/bin:/usr/bin")
        );
        assert_eq!(
            sanitized.get("XDG_DATA_DIRS").map(String::as_str),
            Some("/tmp/.mount_SingSoNmBmEbx/share:/usr/share")
        );
    }

    #[test]
    fn sanitize_child_env_drops_list_vars_that_only_pointed_into_the_mount() {
        let env = env_map(&[
            ("APPDIR", "/tmp/.mount_SingSoNmBmEb"),
            ("PATH", "/tmp/.mount_SingSoNmBmEb/usr/bin::"),
            ("XDG_DATA_DIRS", "/tmp/.mount_SingSoNmBmEb/usr/share"),
        ]);
        assert!(sanitize_child_env(&env).is_empty());
    }

    #[test]
    fn sanitize_child_env_leaves_non_appimage_runs_untouched() {
        let env = env_map(&[
            ("GTK_THEME", "Adwaita:dark"),
            ("LD_LIBRARY_PATH", "/opt/vendor/lib"),
            ("XDG_DATA_DIRS", "/usr/share"),
            ("PATH", "/usr/bin:/bin"),
        ]);
        assert_eq!(sanitize_child_env(&env), env);
        let bare = env_map(&[("APPDIR", "/tmp/.mount_SingSoNmBmEb"), ("HOME", "/home/douglas")]);
        assert_eq!(sanitize_child_env(&bare), env_map(&[("HOME", "/home/douglas")]));
        assert!(sanitize_child_env(&BTreeMap::new()).is_empty());
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn linux_command_carries_the_sanitized_environment() {
        let env = env_map(&[
            ("APPDIR", "/tmp/.mount_SingSoNmBmEb"),
            ("APPIMAGE", "/home/douglas/Downloads/SingSong_0.1.0_amd64.AppImage"),
            ("LD_LIBRARY_PATH", "/tmp/.mount_SingSoNmBmEb/usr/lib"),
            ("GTK_DATA_PREFIX", "/tmp/.mount_SingSoNmBmEb"),
            ("GTK_THEME", "Adwaita:dark"),
            ("PATH", "/tmp/.mount_SingSoNmBmEb/usr/bin:/usr/bin:/bin"),
            ("XDG_DATA_DIRS", "/tmp/.mount_SingSoNmBmEb/usr/share:/usr/share"),
            ("HOME", "/home/douglas"),
        ]);
        let mut command = Command::new("true");
        apply_child_env_sanitization(&mut command, &env);
        let applied: BTreeMap<String, String> = command
            .get_envs()
            .filter_map(|(key, value)| {
                Some((
                    key.to_string_lossy().into_owned(),
                    value?.to_string_lossy().into_owned(),
                ))
            })
            .collect();
        assert_eq!(applied, sanitize_child_env(&env));
        assert!(!applied.contains_key("APPDIR"));
        assert!(!applied.contains_key("LD_LIBRARY_PATH"));
        assert_eq!(applied.get("PATH").map(String::as_str), Some("/usr/bin:/bin"));
        assert_eq!(applied.get("XDG_DATA_DIRS").map(String::as_str), Some("/usr/share"));
        assert_eq!(applied.get("HOME").map(String::as_str), Some("/home/douglas"));
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn linux_distro_name_reads_pretty_name() {
        let content = "NAME=\"Ubuntu\"\nPRETTY_NAME=\"Ubuntu 24.04.3 LTS\"\nID=ubuntu\n";
        assert_eq!(
            linux_distro_name(content),
            Some("Ubuntu 24.04.3 LTS".to_string())
        );
        assert_eq!(linux_distro_name("NAME=\"NoPretty\""), None);
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn chrome_help_warns_about_snap_chromium() {
        let help = chrome_help(Some(Path::new("/snap/bin/chromium"))).unwrap_or_default();
        assert!(help.contains("snap"), "snap note must mention the snap: {help}");
        assert!(
            help.contains("snap/chromium/common/SingSongData/chrome-profile"),
            "snap note must name the snap-writable profile: {help}"
        );
        assert!(
            help.contains("google-chrome-stable"),
            "snap note must still recommend Google Chrome: {help}"
        );
    }

    #[test]
    fn platform_label_covers_known_platforms() {
        assert_eq!(platform_label("windows"), "Windows");
        assert_eq!(platform_label("linux"), "Linux");
        assert_eq!(platform_label("macos"), "macOS");
    }

    #[test]
    fn sidecar_archive_candidates_cover_resource_and_dev_paths() {
        let resource = Path::new("/opt/singsong/resources");
        let manifest = Path::new("/dev/singsong/desktop/src-tauri");
        let candidates = sidecar_archive_candidates(Some(resource), Some(manifest));
        assert_eq!(candidates.len(), 3);
        assert_eq!(candidates[0], resource.join("resources").join(SIDECAR_ARCHIVE_NAME));
        assert_eq!(candidates[1], resource.join(SIDECAR_ARCHIVE_NAME));
        assert_eq!(candidates[2], manifest.join("resources").join(SIDECAR_ARCHIVE_NAME));
        assert_eq!(sidecar_archive_candidates(Some(resource), None).len(), 2);
        assert_eq!(sidecar_archive_candidates(None, Some(manifest)).len(), 1);
    }

    #[test]
    fn runtime_sidecar_dir_is_versioned_under_data_root() {
        let root = Path::new("/home/user/.local/share/SingSongData");
        let dir = runtime_sidecar_dir(root, "0.1.0");
        assert_eq!(
            dir,
            root.join("runtime").join("0.1.0").join("singsong-server")
        );
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn extract_sidecar_archive_unpacks_executables() {
        use flate2::write::GzEncoder;
        use flate2::Compression;
        use std::os::unix::fs::PermissionsExt;

        let base = std::env::temp_dir().join(format!("singsong-archive-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&base);
        fs::create_dir_all(&base).unwrap();
        let archive_path = base.join(SIDECAR_ARCHIVE_NAME);
        {
            let file = fs::File::create(&archive_path).unwrap();
            let encoder = GzEncoder::new(file, Compression::fast());
            let mut builder = tar::Builder::new(encoder);
            let source = base.join("singsong-server");
            fs::create_dir_all(source.join("_internal")).unwrap();
            let exe = source.join("singsong-server");
            fs::write(&exe, b"#!/bin/sh\necho ok\n").unwrap();
            let mut permissions = fs::metadata(&exe).unwrap().permissions();
            permissions.set_mode(0o755);
            fs::set_permissions(&exe, permissions).unwrap();
            fs::write(source.join("_internal").join("marker.txt"), b"data").unwrap();
            builder.append_dir_all("singsong-server", &source).unwrap();
            builder.into_inner().unwrap().finish().unwrap();
        }
        let target = base.join("runtime");
        fs::create_dir_all(&target).unwrap();
        extract_sidecar_archive(&archive_path, &target).unwrap();
        let extracted = target.join("singsong-server").join("singsong-server");
        assert!(extracted.is_file());
        let mode = fs::metadata(&extracted).unwrap().permissions().mode();
        assert!(mode & 0o111 != 0, "extracted sidecar must stay executable");
        assert_eq!(
            fs::read_to_string(target.join("singsong-server").join("_internal").join("marker.txt"))
                .unwrap(),
            "data"
        );
        let _ = fs::remove_dir_all(&base);
    }
}
