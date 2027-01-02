#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde_json::{json, Value};
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};
use tauri::{path::BaseDirectory, AppHandle, Manager};
use zeroize::{Zeroize, Zeroizing};

mod credential_vault;

const MAX_REQUEST_BYTES: usize = 1024 * 1024;
const MAX_RESPONSE_BYTES: usize = 5 * 1024 * 1024;
const ENGINE_GRACE_PERIOD: Duration = Duration::from_secs(5);
const BROWSER_URL: &str = "http://127.0.0.1:8765/";

struct BrowserService(Mutex<Option<Child>>);

#[tauri::command]
fn start_browser_service(
    app: AppHandle,
    service: tauri::State<'_, BrowserService>,
    database_path: Option<String>,
) -> Result<String, String> {
    let mut child_slot = service
        .0
        .lock()
        .map_err(|_| "Browser service state is unavailable.".to_string())?;
    if let Some(child) = child_slot.as_mut() {
        match child.try_wait() {
            Ok(None) => return Ok(BROWSER_URL.to_string()),
            Ok(Some(_)) => *child_slot = None,
            Err(_) => {
                return Err("The existing browser service status could not be checked.".to_string())
            }
        }
    }

    let binary_name = if cfg!(windows) {
        "verity-browser.exe"
    } else {
        "verity-browser"
    };
    let binary_path = app
        .path()
        .resolve(binary_name, BaseDirectory::Resource)
        .map_err(|_| {
            "The browser service component is missing from this installation.".to_string()
        })?;
    let listener = TcpListener::bind("127.0.0.1:8765")
        .map_err(|_| "The local browser port 8765 is already in use. Close the other local service and try again.".to_string())?;
    drop(listener);
    let mut command = Command::new(binary_path);
    command.args(["--host", "127.0.0.1", "--port", "8765"]);
    if let Some(path) = database_path.filter(|value| !value.trim().is_empty()) {
        if !Path::new(&path).is_absolute() {
            return Err("The selected evidence database path must be absolute.".to_string());
        }
        command.arg("--database-path").arg(path);
    }
    let mut child = command
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "The local browser service could not be started.".to_string())?;
    let ready_deadline = Instant::now() + Duration::from_secs(8);
    let mut ready = false;
    while Instant::now() < ready_deadline {
        if child
            .try_wait()
            .map_err(|_| "The browser service status could not be checked.".to_string())?
            .is_some()
        {
            let _ = child.wait();
            return Err("The browser service stopped before it became ready. The local port may already be in use.".to_string());
        }
        if TcpStream::connect_timeout(
            &"127.0.0.1:8765".parse().expect("static loopback address"),
            Duration::from_millis(150),
        )
        .is_ok()
        {
            ready = true;
            break;
        }
        thread::sleep(Duration::from_millis(100));
    }
    if !ready {
        let _ = child.kill();
        let _ = child.wait();
        return Err("The browser service did not become ready within 8 seconds.".to_string());
    }
    *child_slot = Some(child);

    #[cfg(target_os = "windows")]
    let _ = Command::new("cmd")
        .args(["/C", "start", "", BROWSER_URL])
        .spawn();
    #[cfg(target_os = "macos")]
    let _ = Command::new("open").arg(BROWSER_URL).spawn();
    #[cfg(all(unix, not(target_os = "macos")))]
    let _ = Command::new("xdg-open").arg(BROWSER_URL).spawn();

    Ok(BROWSER_URL.to_string())
}

#[tauri::command]
fn stop_browser_service(service: tauri::State<'_, BrowserService>) -> Result<(), String> {
    let mut child_slot = service
        .0
        .lock()
        .map_err(|_| "Browser service state is unavailable.".to_string())?;
    if let Some(mut child) = child_slot.take() {
        let _ = child.kill();
        let _ = child.wait();
    }
    Ok(())
}

fn request_timeout(request: &Value) -> Duration {
    let action = request
        .get("action")
        .and_then(Value::as_str)
        .unwrap_or_default();
    let default_seconds = match action {
        "run_agent_scenario" => 45.0,
        "run_agent_suite" | "run_agent_workflow" => 600.0,
        "discover_mcp" | "call_mcp_tool" => 10.0,
        _ => 15.0,
    };
    let requested = request
        .get("timeout_seconds")
        .and_then(Value::as_f64)
        .filter(|value| value.is_finite())
        .unwrap_or(default_seconds)
        .clamp(0.05, 600.0);
    Duration::from_secs_f64(requested) + ENGINE_GRACE_PERIOD
}

#[tauri::command]
fn pick_open_file(kind: String) -> Result<Option<String>, String> {
    let dialog = match kind.as_str() {
        "scenario" => rfd::FileDialog::new().add_filter("Scenario JSON", &["json"]),
        "workflow" => rfd::FileDialog::new().add_filter("Thorio Verity workflow JSON", &["json"]),
        "snapshot" => rfd::FileDialog::new().add_filter("Thorio Verity suite snapshot", &["json"]),
        "passport" => {
            rfd::FileDialog::new().add_filter("Thorio Verity Evidence Passport", &["json"])
        }
        "trace" => rfd::FileDialog::new().add_filter("OpenTelemetry JSON", &["json"]),
        "database" => rfd::FileDialog::new().add_filter("SQLite database", &["sqlite3", "db"]),
        "installation-backup" => rfd::FileDialog::new().add_filter(
            "Encrypted Thorio Verity installation backup",
            &["veritybackup"],
        ),
        "executable" => rfd::FileDialog::new(),
        _ => return Err("Unsupported file selection type.".to_string()),
    };
    Ok(dialog
        .pick_file()
        .map(|path| path.to_string_lossy().into_owned()))
}

#[tauri::command]
fn pick_save_file(kind: String) -> Result<Option<String>, String> {
    let dialog = match kind.as_str() {
        "database" => rfd::FileDialog::new()
            .set_file_name("verity-evidence.sqlite3")
            .add_filter("SQLite database", &["sqlite3"]),
        "backup" => rfd::FileDialog::new()
            .set_file_name("verity-evidence-backup.sqlite3")
            .add_filter("SQLite database backup", &["sqlite3"]),
        "installation-backup" => rfd::FileDialog::new()
            .set_file_name("thorio-verity-installation.veritybackup")
            .add_filter(
                "Encrypted Thorio Verity installation backup",
                &["veritybackup"],
            ),
        "report" => rfd::FileDialog::new()
            .set_file_name("verity-evidence-report.html")
            .add_filter("HTML report", &["html"]),
        "snapshot" => rfd::FileDialog::new()
            .set_file_name("verity-suite-snapshot.json")
            .add_filter("JSON snapshot", &["json"]),
        "workflow" => rfd::FileDialog::new()
            .set_file_name("verity-workflow.json")
            .add_filter("Thorio Verity workflow JSON", &["json"]),
        "passport" => rfd::FileDialog::new()
            .set_file_name("verity-evidence-passport.json")
            .add_filter("Evidence Passport", &["json"]),
        _ => return Err("Unsupported save selection type.".to_string()),
    };
    Ok(dialog
        .save_file()
        .map(|path| path.to_string_lossy().into_owned()))
}

fn authorize_credential_access(
    app: AppHandle,
    account_session: &str,
    workspace_id: Option<Value>,
) -> Result<(), String> {
    let response = engine_request(
        app,
        json!({
            "id": "credential-access-check",
            "action": "manage_credentials",
            "account_session": account_session,
            "workspace_id": workspace_id,
        }),
    )?;
    if response.get("ok") != Some(&Value::Bool(true)) {
        return Err(
            "Customer account is not authorized to manage saved credentials.".to_string(),
        );
    }
    Ok(())
}

#[tauri::command]
fn save_agent_credential(
    app: AppHandle,
    id: String,
    mut secret: String,
    account_session: String,
) -> Result<(), String> {
    if let Err(error) = authorize_credential_access(app, &account_session, None) {
        secret.zeroize();
        return Err(error);
    }
    let result = credential_vault::save(&id, &secret);
    secret.zeroize();
    result
}

#[tauri::command]
fn delete_agent_credential(
    app: AppHandle,
    id: String,
    account_session: String,
) -> Result<(), String> {
    authorize_credential_access(app, &account_session, None)?;
    credential_vault::delete(&id)
}

#[tauri::command]
fn engine_request(app: AppHandle, mut request: Value) -> Result<Value, String> {
    if matches!(
        request.get("action").and_then(Value::as_str),
        Some("run_agent_scenario" | "run_agent_suite" | "run_agent_workflow")
    ) {
        let credential_id = request
            .get("credential_id")
            .map(|value| {
                value
                    .as_str()
                    .map(str::to_owned)
                    .ok_or_else(|| "Saved credential identifier is invalid.".to_string())
            })
            .transpose()?;

        if let Some(credential_id) = credential_id {
            let session = request
                .get("account_session")
                .and_then(Value::as_str)
                .ok_or_else(|| {
                    "Customer sign-in is required before using a saved credential.".to_string()
                })?;
            let workspace_id = request.get("workspace_id").cloned();
            authorize_credential_access(app.clone(), session, workspace_id)?;
            let has_temporary_key = request.get("api_key").map_or(false, |value| {
                if value.is_null() {
                    false
                } else {
                    value.as_str().map_or(true, |key| !key.is_empty())
                }
            });
            if has_temporary_key {
                return Err(
                    "Choose either a saved credential or a temporary API key, not both."
                        .to_string(),
                );
            }

            let secret = credential_vault::get(&credential_id)?;
            let object = request
                .as_object_mut()
                .ok_or_else(|| "Engine request must be a JSON object.".to_string())?;
            object.remove("credential_id");
            object.insert("api_key".to_string(), Value::String(secret));
        }
    }

    let request_object = request
        .as_object()
        .ok_or_else(|| "Engine request must be a JSON object.".to_string())?;
    if !request_object.contains_key("id") || !request_object.contains_key("action") {
        return Err("Engine request requires an id and action.".to_string());
    }

    let mut payload = Zeroizing::new(
        serde_json::to_vec(&request)
            .map_err(|_| "Engine request could not be serialized.".to_string())?,
    );
    if let Some(Value::String(secret)) = request
        .as_object_mut()
        .and_then(|object| object.get_mut("api_key"))
    {
        secret.zeroize();
    }
    if payload.len() > MAX_REQUEST_BYTES {
        return Err("Engine request exceeds the 1 MiB size limit.".to_string());
    }
    payload.push(b'\n');

    #[cfg(debug_assertions)]
    let mut command = if let Ok(path) = std::env::var("THORIO_VERITY_ENGINE") {
        if path.trim().is_empty() {
            return Err("THORIO_VERITY_ENGINE cannot be empty.".to_string());
        }
        Command::new(path)
    } else {
        let binary_name = if cfg!(windows) {
            "verity-engine.exe"
        } else {
            "verity-engine"
        };
        let binary_path = app
            .path()
            .resolve(binary_name, BaseDirectory::Resource)
            .map_err(|_| {
                "The packaged local engine was not found. Install a complete Thorio Verity build."
                    .to_string()
            })?;
        Command::new(binary_path)
    };

    #[cfg(not(debug_assertions))]
    let mut command = {
        let binary_name = if cfg!(windows) {
            "verity-engine.exe"
        } else {
            "verity-engine"
        };
        let binary_path = app
            .path()
            .resolve(binary_name, BaseDirectory::Resource)
            .map_err(|_| {
                "The packaged local engine was not found. Install a complete Thorio Verity build."
                    .to_string()
            })?;
        Command::new(binary_path)
    };

    let mut child = command
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "The local engine could not be started.".to_string())?;

    let stdout = match child.stdout.take() {
        Some(stdout) => stdout,
        None => {
            let _ = child.kill();
            let _ = child.wait();
            return Err("Engine output pipe is unavailable.".to_string());
        }
    };
    let reader = thread::spawn(move || {
        let mut output = Vec::new();
        stdout
            .take((MAX_RESPONSE_BYTES + 1) as u64)
            .read_to_end(&mut output)
            .map(|_| output)
    });

    let mut stdin = match child.stdin.take() {
        Some(stdin) => stdin,
        None => {
            let _ = child.kill();
            let _ = child.wait();
            let _ = reader.join();
            return Err("Engine input pipe is unavailable.".to_string());
        }
    };
    if stdin.write_all(payload.as_slice()).is_err() {
        drop(stdin);
        let _ = child.kill();
        let _ = child.wait();
        let _ = reader.join();
        return Err("The request could not be sent to the local engine.".to_string());
    }
    drop(stdin);

    let engine_timeout = request_timeout(&request);
    let deadline = Instant::now() + engine_timeout;
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break status,
            Ok(None) if Instant::now() < deadline => {
                thread::sleep(Duration::from_millis(10));
            }
            Ok(None) => {
                let _ = child.kill();
                let _ = child.wait();
                let _ = reader.join();
                return Err(format!(
                    "The local engine did not respond within {:.0} seconds.",
                    engine_timeout.as_secs_f64()
                ));
            }
            Err(_) => {
                let _ = child.kill();
                let _ = child.wait();
                let _ = reader.join();
                return Err("The local engine process status could not be read.".to_string());
            }
        }
    };

    let output = reader
        .join()
        .map_err(|_| "The local engine output reader stopped unexpectedly.".to_string())?
        .map_err(|_| "The local engine response could not be read.".to_string())?;

    if output.len() > MAX_RESPONSE_BYTES {
        return Err("The local engine response exceeds the 5 MiB size limit.".to_string());
    }
    if !status.success() {
        return Err("The local engine exited unexpectedly.".to_string());
    }

    let response: Value = serde_json::from_slice(&output)
        .map_err(|_| "The local engine returned invalid JSON.".to_string())?;
    if response.get("id") != request.get("id") || response.get("ok") != Some(&Value::Bool(true)) {
        let message = response
            .pointer("/error/message")
            .and_then(Value::as_str)
            .unwrap_or("The local engine rejected the request.");
        return Err(message.to_string());
    }
    Ok(response)
}

fn main() {
    tauri::Builder::default()
        .manage(BrowserService(Mutex::new(None)))
        .on_window_event(|window, event| {
            if matches!(event, tauri::WindowEvent::Destroyed) {
                let service = window.app_handle().state::<BrowserService>();
                if let Ok(mut child_slot) = service.0.lock() {
                    if let Some(mut child) = child_slot.take() {
                        let _ = child.kill();
                        let _ = child.wait();
                    }
                };
            }
        })
        .invoke_handler(tauri::generate_handler![
            start_browser_service,
            stop_browser_service,
            engine_request,
            pick_open_file,
            pick_save_file,
            save_agent_credential,
            delete_agent_credential
        ])
        .run(tauri::generate_context!())
        .expect("error while running Thorio Verity");
}
