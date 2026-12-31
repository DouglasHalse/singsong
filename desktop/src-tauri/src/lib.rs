use std::collections::BTreeMap;
use std::ffi::OsStr;
use std::fs::{self, OpenOptions};
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, State};
use tauri_plugin_updater::UpdaterExt;

const DATA_DIR_NAME: &str = "SingSongData";
const UPDATE_API: &str = "http://127.0.0.1:8765/api/update";
const UPDATE_POLL_INTERVAL: Duration = Duration::from_millis(500);
const UPDATE_PROGRESS_INTERVAL: Duration = Duration::from_millis(300);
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

fn current_platform() -> &'static str {
    if cfg!(windows) {
        "windows"
    } else if cfg!(target_os = "macos") {
        "macos"
    } else {
        "linux"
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
            // Edge ships with Windows and opens the same Chromium app window; Cast needs Chrome.
            for root in env_roots {
                push_unique(
                    &mut candidates,
                    Path::new(root).join(r"Microsoft\Edge\Application\msedge.exe"),
                );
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
            "Google Chrome or Microsoft Edge is required for the karaoke host window (YouTube \
             Premium, microphones). Install Chrome or Edge and reopen SingSong."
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

/// Every external process the desktop shell launches goes through here. On Linux the child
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

fn server_args(
    data_root: &Path,
    app_exe: Option<&Path>,
    chrome: Option<&Path>,
    chrome_profile: Option<&Path>,
    chrome_note: Option<&str>,
) -> Vec<String> {
    let mut args: Vec<String> = vec![
        "--data-dir".to_string(),
        data_root.display().to_string(),
        "--port".to_string(),
        "8765".to_string(),
    ];
    if let Some(exe) = app_exe {
        args.push("--app-exe".to_string());
        args.push(exe.display().to_string());
    }
    if let Some(chrome) = chrome {
        args.push("--chrome-path".to_string());
        args.push(chrome.display().to_string());
    }
    if let Some(profile) = chrome_profile {
        args.push("--chrome-profile".to_string());
        args.push(profile.display().to_string());
    }
    if let Some(note) = chrome_note.filter(|note| !note.is_empty()) {
        args.push("--chrome-note".to_string());
        args.push(note.to_string());
    }
    args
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
    let chrome = chrome_path();
    let home = app.path().home_dir().ok();
    let chrome_profile = chrome
        .as_ref()
        .map(|path| chrome_profile_dir(&root, path, home.as_deref()));
    let chrome_note = chrome_help(chrome.as_deref());
    let app_exe = std::env::current_exe().ok();
    let args = server_args(
        &root,
        app_exe.as_deref(),
        chrome.as_deref(),
        chrome_profile.as_deref(),
        chrome_note.as_deref(),
    );
    let mut command = sanitized_command(exe);
    command
        .args(&args)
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
    // `Child::kill` ends only the sidecar itself. Its children (prep ffmpeg/ffprobe, the vocal
    // remover) run from the install directory and keep their exe open, which stops the NSIS
    // updater from replacing it: end the whole tree.
    if let Some(taskkill) = system_tool("taskkill.exe") {
        let pid = child.id().to_string();
        let _ = sanitized_command(taskkill)
            .args(["/F", "/T", "/PID", pid.as_str()])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
    }
    let _ = child.kill();
    let _ = child.wait();
}

#[cfg(not(unix))]
fn system_tool(name: &str) -> Option<PathBuf> {
    let root = std::env::var_os("SystemRoot")?;
    let path = Path::new(&root).join("System32").join(name);
    path.is_file().then_some(path)
}

fn stop_child(state: &ServerState) -> bool {
    if let Ok(mut guard) = state.child.lock() {
        if let Some(mut child) = guard.take() {
            terminate_child(&mut child);
            return true;
        }
    }
    false
}

fn start_child(app: &AppHandle) -> Result<(), String> {
    let child = spawn_server(app)?;
    let state = app.state::<ServerState>();
    match state.child.lock() {
        Ok(mut guard) => *guard = Some(child),
        Err(_) => return Err("The server state is unavailable.".to_string()),
    }
    if let Ok(mut error) = state.last_error.lock() {
        *error = None;
    }
    Ok(())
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
        // Lets the sidecar verify the YouTube sign-in over the browser's DevTools endpoint
        // (random loopback port written to <profile>/DevToolsActivePort).
        .arg("--remote-debugging-port=0")
        // Remote debugging sets navigator.webdriver = true, and Google's sign-in refuses
        // such a browser with "This browser or app may not be secure".
        .arg("--disable-blink-features=AutomationControlled")
        // Chrome lists --disable-blink-features under its bad-flag infobar ("unsupported
        // command-line flag"); --test-type is the documented way to switch that bar off.
        .arg("--test-type")
        .arg("--no-first-run")
        .arg("--no-default-browser-check")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| e.to_string())?;
    Ok(())
}

fn open_host_window(app: &AppHandle) -> Result<(), String> {
    open_in_chrome(app, "/host")?;
    if let Some(window) = app.get_webview_window("fallback") {
        let _ = window.destroy();
    }
    Ok(())
}

fn try_open_host(app: &AppHandle) {
    if let Err(message) = open_host_window(app) {
        if app.get_webview_window("fallback").is_none() {
            show_fallback_window(app, "chrome", &message);
        }
    }
}

fn show_fallback_window(app: &AppHandle, kind: &str, message: &str) {
    if let Some(existing) = app.get_webview_window("fallback") {
        let _ = existing.destroy();
        for _ in 0..40 {
            if app.get_webview_window("fallback").is_none() {
                break;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
    }
    let logs_dir = data_root(app)
        .map(|root| root.join("logs").display().to_string())
        .unwrap_or_default();
    let payload = serde_json::json!({
        "kind": kind,
        "message": message,
        "logsDir": logs_dir,
    });
    let script = format!("window.__SINGSONG_BOOT_ERROR__ = {payload};");
    let result =
        tauri::WebviewWindowBuilder::new(app, "fallback", tauri::WebviewUrl::App("index.html".into()))
            .title("SingSong")
            .inner_size(640.0, 460.0)
            .resizable(false)
            .initialization_script(script.as_str())
            .build();
    if let Err(err) = result {
        eprintln!("SingSong fallback window unavailable: {err}");
    }
}

fn wait_for_health(timeout: Duration) -> bool {
    let client = match reqwest::blocking::Client::builder()
        .timeout(Duration::from_millis(800))
        .build()
    {
        Ok(client) => client,
        Err(_) => return false,
    };
    let deadline = Instant::now() + timeout;
    loop {
        if let Ok(response) = client.get("http://127.0.0.1:8765/api/health").send() {
            if response.status().is_success() {
                if let Ok(health) = response.json::<serde_json::Value>() {
                    if health.get("app").and_then(|value| value.as_str()) == Some("singsong") {
                        return true;
                    }
                }
            }
        }
        if Instant::now() >= deadline {
            return false;
        }
        std::thread::sleep(Duration::from_millis(250));
    }
}

fn hidden_in_args() -> bool {
    std::env::args().any(|arg| arg == "--hidden")
}

fn update_http_client() -> Option<reqwest::blocking::Client> {
    reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(2))
        .build()
        .ok()
}

fn update_state(client: &reqwest::blocking::Client) -> Option<serde_json::Value> {
    let response = client.get(UPDATE_API).send().ok()?;
    if !response.status().is_success() {
        return None;
    }
    response.json::<serde_json::Value>().ok()
}

fn report_update(client: &reqwest::blocking::Client, body: serde_json::Value) {
    let _ = client
        .post(format!("{UPDATE_API}/report"))
        .json(&body)
        .send();
}

fn update_failed(client: &reqwest::blocking::Client, busy: &AtomicBool, message: String) {
    report_update(client, serde_json::json!({ "state": "error", "error": message }));
    busy.store(false, Ordering::SeqCst);
}

/// Restarts the app for an in-app update: spawns the AppImage (or current binary) with detached
/// stdio. `app.restart()` passes our stdout/stderr down, and the new instance dies on SIGPIPE
/// when the old process's pipes close (its first GTK warning is enough).
fn relaunch_process(app: &AppHandle) -> ! {
    let binary = std::env::var_os("APPIMAGE")
        .map(PathBuf::from)
        .or_else(|| std::env::current_exe().ok());
    if let Some(binary) = binary {
        let args: Vec<std::ffi::OsString> = std::env::args_os().skip(1).collect();
        let mut command = sanitized_command(&binary);
        command
            .args(&args)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        let _ = command.spawn();
    }
    app.exit(0);
    std::thread::sleep(Duration::from_millis(200));
    std::process::exit(0);
}

/// The signed updater rewrites the AppImage named by `APPIMAGE` (the file this process was
/// started from). Renaming or moving that file while SingSong runs leaves the install nothing
/// to replace, and it only fails after the download.
fn update_blocker() -> Option<String> {
    #[cfg(target_os = "linux")]
    {
        appimage_update_blocker(std::env::var_os("APPIMAGE").as_deref())
    }
    #[cfg(not(target_os = "linux"))]
    {
        None
    }
}

#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
fn appimage_update_blocker(appimage: Option<&OsStr>) -> Option<String> {
    let path = Path::new(appimage?);
    if path.is_file() {
        return None;
    }
    Some(format!(
        "Update failed: the AppImage SingSong was started from ({}) was moved or renamed. Quit SingSong, open the AppImage from its new location and install the update again.",
        path.display()
    ))
}

/// Picks up a pending `/api/update/install` request from the sidecar (the host page's update
/// card writes it), runs the signed Tauri update, reports progress back through the sidecar and
/// restarts the app when the install succeeded.
fn spawn_update(
    app: AppHandle,
    client: Arc<reqwest::blocking::Client>,
    busy: Arc<AtomicBool>,
) {
    if busy.swap(true, Ordering::SeqCst) {
        return;
    }
    tauri::async_runtime::spawn(async move {
        if let Some(message) = update_blocker() {
            update_failed(&client, &busy, message);
            return;
        }
        let updater = match app.updater() {
            Ok(updater) => updater,
            Err(err) => {
                update_failed(&client, &busy, format!("Could not prepare the updater: {err}"));
                return;
            }
        };
        let update = match updater.check().await {
            Ok(Some(update)) => update,
            Ok(None) => {
                update_failed(&client, &busy, "SingSong is already up to date.".to_string());
                return;
            }
            Err(err) => {
                update_failed(&client, &busy, format!("Could not check for updates: {err}"));
                return;
            }
        };
        report_update(
            &client,
            serde_json::json!({
                "state": "downloading",
                "version": update.version,
                "downloaded": 0,
                "total": 0,
            }),
        );
        let chunk_client = client.clone();
        let finish_client = client.clone();
        let mut last_report = Instant::now()
            .checked_sub(UPDATE_PROGRESS_INTERVAL)
            .unwrap_or_else(Instant::now);
        let mut downloaded: u64 = 0;
        let bytes = match update
            .download(
                move |chunk_length, content_length| {
                    downloaded += chunk_length as u64;
                    if last_report.elapsed() >= UPDATE_PROGRESS_INTERVAL {
                        last_report = Instant::now();
                        report_update(
                            &chunk_client,
                            serde_json::json!({
                                "state": "downloading",
                                "downloaded": downloaded,
                                "total": content_length.unwrap_or(0),
                            }),
                        );
                    }
                },
                move || {
                    report_update(&finish_client, serde_json::json!({ "state": "installing" }));
                },
            )
            .await
        {
            Ok(bytes) => bytes,
            Err(err) => {
                update_failed(&client, &busy, format!("Update failed: {err}"));
                return;
            }
        };
        // On Windows `install` starts the NSIS installer and ends this process, and the installer
        // rewrites `resources\singsong-server` in the install directory where the running sidecar
        // has its exe and `_internal` DLLs mapped: the update stops on "Error opening file for
        // writing" for every locked file unless the sidecar is gone first.
        let stopped = cfg!(windows) && stop_child(app.state::<ServerState>().inner());
        match update.install(bytes) {
            Ok(()) => {
                report_update(&client, serde_json::json!({ "state": "restarting" }));
                stop_child(app.state::<ServerState>().inner());
                relaunch_process(&app);
            }
            Err(err) => {
                if stopped {
                    // The sidecar is already down: bring the current version back up.
                    let _ = start_child(&app);
                }
                update_failed(&client, &busy, format!("Update failed: {err}"));
            }
        }
    });
}

fn watch_update_requests(app: AppHandle) {
    std::thread::spawn(move || {
        let Some(client) = update_http_client() else {
            return;
        };
        let client = Arc::new(client);
        let busy = Arc::new(AtomicBool::new(false));
        loop {
            std::thread::sleep(UPDATE_POLL_INTERVAL);
            if busy.load(Ordering::SeqCst) {
                continue;
            }
            let Some(state) = update_state(&client) else {
                continue;
            };
            if state.get("shell").and_then(|value| value.as_bool()) != Some(true) {
                continue;
            }
            if state.get("state").and_then(|value| value.as_str()) == Some("requested") {
                spawn_update(app.clone(), client.clone(), busy.clone());
            }
        }
    });
}

#[tauri::command]
fn quit_app(app: AppHandle, state: State<'_, ServerState>) {
    stop_child(&state);
    app.exit(0);
}

#[tauri::command(async)]
fn retry_host(app: AppHandle, state: State<'_, ServerState>) -> Result<(), String> {
    let needs_start = state.child.lock().map(|guard| guard.is_none()).unwrap_or(false);
    if needs_start {
        start_child(&app)?;
        if !wait_for_health(Duration::from_secs(20)) {
            return Err("SingSong's local server did not start within 20 s.".to_string());
        }
    }
    open_host_window(&app)
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            try_open_host(app);
        }))
        .plugin(tauri_plugin_updater::Builder::new().build())
        .invoke_handler(tauri::generate_handler![quit_app, retry_host])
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

            let open = MenuItem::with_id(app, "open", "Open SingSong", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Quit SingSong", true, None::<&str>)?;
            let menu = Menu::with_items(
                app,
                &[&open, &PredefinedMenuItem::separator(app)?, &quit],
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
                    "open" => try_open_host(app),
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
                        try_open_host(tray.app_handle());
                    }
                })
                .build(app);
            if let Err(err) = tray {
                eprintln!("SingSong tray icon unavailable: {err}");
            }

            let hidden = hidden_in_args();
            let launcher = handle.clone();
            std::thread::spawn(move || {
                let startup_error = launcher
                    .state::<ServerState>()
                    .last_error
                    .lock()
                    .ok()
                    .and_then(|guard| guard.clone());
                if let Some(message) = startup_error {
                    show_fallback_window(&launcher, "server", &message);
                    return;
                }
                if !wait_for_health(Duration::from_secs(60)) {
                    show_fallback_window(
                        &launcher,
                        "server",
                        "SingSong's local server did not start within 60 s.",
                    );
                    return;
                }
                if hidden {
                    return;
                }
                if let Err(message) = open_host_window(&launcher) {
                    show_fallback_window(&launcher, "chrome", &message);
                }
            });

            let monitor = handle.clone();
            std::thread::spawn(move || loop {
                std::thread::sleep(Duration::from_millis(500));
                let state = monitor.state::<ServerState>();
                let outcome = {
                    let mut guard = match state.child.lock() {
                        Ok(guard) => guard,
                        Err(_) => continue,
                    };
                    let status = match guard.as_mut() {
                        Some(child) => child.try_wait(),
                        None => continue,
                    };
                    match status {
                        Ok(Some(status)) => {
                            guard.take();
                            Some(status.success())
                        }
                        Ok(None) => None,
                        Err(_) => {
                            guard.take();
                            Some(false)
                        }
                    }
                };
                match outcome {
                    None => {}
                    Some(true) => {
                        monitor.exit(0);
                        break;
                    }
                    Some(false) => {
                        show_fallback_window(
                            &monitor,
                            "server",
                            "The SingSong server stopped unexpectedly.",
                        );
                    }
                }
            });
            watch_update_requests(handle.clone());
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
        assert_eq!(candidates.len(), 4);
        assert!(candidates[0]
            .to_string_lossy()
            .ends_with(r"Google\Chrome\Application\chrome.exe"));
        assert!(candidates[1]
            .to_string_lossy()
            .starts_with(r"C:\Users\me\AppData\Local"));
        assert!(candidates[2]
            .to_string_lossy()
            .ends_with(r"Microsoft\Edge\Application\msedge.exe"));
        assert!(candidates[3]
            .to_string_lossy()
            .starts_with(r"C:\Users\me\AppData\Local"));
    }

    #[test]
    fn chrome_candidates_windows_ranks_chrome_before_edge() {
        let roots = vec![r"C:\Program Files".to_string()];
        let candidates = chrome_candidates_for("windows", &roots, &|_| None);
        let names: Vec<String> = candidates
            .iter()
            .map(|path| path.to_string_lossy().into_owned())
            .collect();
        assert!(names[0].ends_with(r"Google\Chrome\Application\chrome.exe"));
        assert!(names[1].ends_with(r"Microsoft\Edge\Application\msedge.exe"));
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

    #[test]
    fn server_args_include_shell_context() {
        let root = Path::new("/home/user/.local/share/SingSongData");
        let exe = Path::new("/opt/singsong/singsong");
        let chrome = Path::new("/usr/bin/google-chrome");
        let profile = Path::new("/home/user/.local/share/SingSongData/chrome-profile");
        let args = server_args(root, Some(exe), Some(chrome), Some(profile), Some("snap note"));
        assert_eq!(
            args,
            vec![
                "--data-dir",
                "/home/user/.local/share/SingSongData",
                "--port",
                "8765",
                "--app-exe",
                "/opt/singsong/singsong",
                "--chrome-path",
                "/usr/bin/google-chrome",
                "--chrome-profile",
                "/home/user/.local/share/SingSongData/chrome-profile",
                "--chrome-note",
                "snap note",
            ]
        );
    }

    #[test]
    fn stop_child_reports_whether_it_stopped_a_server() {
        let state = |child: Option<Child>| ServerState {
            child: Mutex::new(child),
            last_error: Mutex::new(None),
        };
        assert!(!stop_child(&state(None)));

        #[cfg(windows)]
        let spawn = || {
            Command::new("ping")
                .args(["-n", "30", "127.0.0.1"])
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .spawn()
                .expect("spawn ping")
        };
        #[cfg(not(windows))]
        let spawn = || {
            Command::new("sleep")
                .arg("30")
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .spawn()
                .expect("spawn sleep")
        };

        let state = state(Some(spawn()));
        assert!(stop_child(&state));
        assert!(!stop_child(&state), "the child is gone after the first stop");
    }

    #[test]
    fn server_args_omit_missing_shell_context() {
        let root = Path::new(r"C:\Users\me\AppData\Local\SingSongData");
        let args = server_args(root, None, None, None, None);
        assert_eq!(
            args,
            vec![
                "--data-dir",
                r"C:\Users\me\AppData\Local\SingSongData",
                "--port",
                "8765",
            ]
        );
        let blank_note = server_args(root, None, None, None, Some(""));
        assert_eq!(blank_note, args);
    }

    #[test]
    fn appimage_update_blocker_requires_the_launch_file_to_exist() {
        let dir = std::env::temp_dir().join(format!("singsong-appimage-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let appimage = dir.join("SingSong.AppImage");
        fs::write(&appimage, b"elf").unwrap();
        assert_eq!(appimage_update_blocker(None), None);
        assert_eq!(appimage_update_blocker(Some(appimage.as_os_str())), None);
        let renamed = dir.join("SingSong-0.7.0.AppImage");
        let message = appimage_update_blocker(Some(renamed.as_os_str())).unwrap();
        assert!(message.contains("SingSong-0.7.0.AppImage"), "{message}");
        assert!(message.contains("moved or renamed"), "{message}");
        assert!(message.contains("Quit SingSong"), "{message}");
        let _ = fs::remove_dir_all(&dir);
    }
}
