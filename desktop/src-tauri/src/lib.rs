use serde::Serialize;
use std::fs::{self, OpenOptions};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use tauri::{AppHandle, Manager, State};

struct ServerState {
    child: Mutex<Option<Child>>,
    last_error: Mutex<Option<String>>,
}

#[derive(Serialize)]
struct DesktopStatus {
    app_version: String,
    server_running: bool,
    server_version: Option<String>,
    setup_complete: bool,
    busy: bool,
    now_playing_title: Option<String>,
    queue_length: usize,
    chrome_path: Option<String>,
    data_dir: String,
    logs_dir: String,
    server_error: Option<String>,
}

fn data_root(app: &AppHandle) -> Result<PathBuf, String> {
    let dir = app
        .path()
        .local_data_dir()
        .map_err(|e| e.to_string())?
        .join("SingSong");
    fs::create_dir_all(dir.join("logs")).map_err(|e| e.to_string())?;
    Ok(dir)
}

fn chrome_path() -> Option<PathBuf> {
    let roots = [
        std::env::var("PROGRAMFILES").ok(),
        std::env::var("PROGRAMFILES(X86)").ok(),
        std::env::var("LOCALAPPDATA").ok(),
    ];
    for root in roots.into_iter().flatten() {
        let candidate = Path::new(&root)
            .join(r"Google\Chrome\Application\chrome.exe");
        if candidate.exists() {
            return Some(candidate);
        }
    }
    None
}

fn sidecar_executable(app: &AppHandle) -> Result<PathBuf, String> {
    let mut candidates = Vec::new();
    if let Ok(resource) = app.path().resource_dir() {
        candidates.push(
            resource
                .join("resources")
                .join("singsong-server")
                .join("singsong-server.exe"),
        );
        candidates.push(
            resource
                .join("singsong-server")
                .join("singsong-server.exe"),
        );
    }
    candidates.push(
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("resources")
            .join("singsong-server")
            .join("singsong-server.exe"),
    );
    for candidate in &candidates {
        if candidate.exists() {
            return Ok(candidate.clone());
        }
    }
    Err(format!("singsong-server.exe not found; checked {:?}", candidates))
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

fn stop_child(state: &ServerState) {
    if let Ok(mut guard) = state.child.lock() {
        if let Some(mut child) = guard.take() {
            let _ = child.kill();
            let _ = child.wait();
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
        "Google Chrome was not found. Install Chrome to run the karaoke host.".to_string()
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

    Ok(DesktopStatus {
        app_version: app.package_info().version.to_string(),
        server_running,
        server_version,
        setup_complete,
        busy,
        now_playing_title,
        queue_length,
        chrome_path: chrome_path().map(|p| p.display().to_string()),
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

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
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
            quit_app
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
