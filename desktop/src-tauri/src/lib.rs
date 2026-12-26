use serde::Serialize;
use std::fs::{self, OpenOptions};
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

const LINUX_CHROME_NAMES: [&str; 4] = [
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
];
const LINUX_CHROME_PATHS: [&str; 7] = [
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/local/bin/google-chrome",
    "/opt/google/chrome/chrome",
    "/snap/bin/chromium",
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
            for name in LINUX_CHROME_NAMES {
                if let Some(found) = path_lookup(name) {
                    candidates.push(found);
                }
            }
            for fixed in LINUX_CHROME_PATHS {
                candidates.push(PathBuf::from(fixed));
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
            if path.starts_with("/snap") {
                return Some(
                    "Chromium is installed as a snap. Snap confinement can block a browser \
                     profile under ~/.local/share; if the karaoke window does not open or \
                     cannot save your YouTube sign-in, install Google Chrome (google-chrome-stable) \
                     and reopen SingSong."
                        .to_string(),
                );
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

fn spawn_server(app: &AppHandle) -> Result<Child, String> {
    let root = data_root(app)?;
    let exe = sidecar_executable(app)?;
    let log = OpenOptions::new()
        .create(true)
        .append(true)
        .open(root.join("logs").join("server.log"))
        .map_err(|e| e.to_string())?;
    let log_err = log.try_clone().map_err(|e| e.to_string())?;
    let mut command = Command::new(exe);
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
    let _ = Command::new("kill")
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
    let result = Command::new("explorer").arg(path).spawn();
    #[cfg(target_os = "macos")]
    let result = Command::new("open").arg(path).spawn();
    #[cfg(all(unix, not(target_os = "macos")))]
    let result = Command::new("xdg-open").arg(path).spawn();
    result.map(|_| ()).map_err(|e| e.to_string())
}

fn open_in_chrome(app: &AppHandle, page: &str) -> Result<(), String> {
    let chrome = chrome_path().ok_or_else(|| {
        chrome_help(None)
            .unwrap_or_else(|| "Google Chrome was not found.".to_string())
    })?;
    let root = data_root(app)?;
    let profile = root.join("chrome-profile");
    fs::create_dir_all(&profile).map_err(|e| e.to_string())?;
    Command::new(chrome)
        .arg(format!("--app=http://localhost:8765{page}"))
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
        "SingSong {}\nPlatform: {}\nServer running: {}\nServer version: {}\nSetup complete: {}\nParty busy: {}\nNow playing: {}\nQueue length: {}\nChrome: {}\nChrome note: {}\nSidecar: {}\nSelf-update: {}\nUpdate note: {}\nData: {}\nLogs: {}\nServer error: {}\n",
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
    fn chrome_candidates_linux_searches_path_and_fixed_paths() {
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
        assert!(candidates.len() >= LINUX_CHROME_PATHS.len() + 1);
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
        assert!(help.contains("snap"));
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
