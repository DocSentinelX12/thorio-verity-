#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde_json::Value;
use std::io::{Read, Write};
use std::process::{Command, Stdio};
use tauri::{path::BaseDirectory, AppHandle, Manager};

const MAX_REQUEST_BYTES: usize = 1024 * 1024;
const MAX_RESPONSE_BYTES: usize = 5 * 1024 * 1024;

#[tauri::command]
fn engine_request(app: AppHandle, request: Value) -> Result<Value, String> {
    let request_object = request
        .as_object()
        .ok_or_else(|| "Engine request must be a JSON object.".to_string())?;
    if !request_object.contains_key("id") || !request_object.contains_key("action") {
        return Err("Engine request requires an id and action.".to_string());
    }

    let mut payload = serde_json::to_vec(&request)
        .map_err(|_| "Engine request could not be serialized.".to_string())?;
    if payload.len() > MAX_REQUEST_BYTES {
        return Err("Engine request exceeds the 1 MiB size limit.".to_string());
    }
    payload.push(b'\n');

    let mut command = if let Ok(path) = std::env::var("THORIO_VERITY_ENGINE") {
        if path.trim().is_empty() {
            return Err("THORIO_VERITY_ENGINE cannot be empty.".to_string());
        }
        Command::new(path)
    } else {
        let binary_name = if cfg!(windows) { "verity-engine.exe" } else { "verity-engine" };
        let binary_path = app
            .path()
            .resolve(binary_name, BaseDirectory::Resource)
            .map_err(|_| "The packaged local engine was not found. Install a complete Thorio Verity build.".to_string())?;
        Command::new(binary_path)
    };

    let mut child = command
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "The local engine could not be started.".to_string())?;

    let mut stdin = child.stdin.take().ok_or_else(|| "Engine input pipe is unavailable.".to_string())?;
    stdin.write_all(&payload).map_err(|_| "The request could not be sent to the local engine.".to_string())?;
    drop(stdin);

    let mut stdout = child.stdout.take().ok_or_else(|| "Engine output pipe is unavailable.".to_string())?;
    let mut output = Vec::new();
    stdout
        .take((MAX_RESPONSE_BYTES + 1) as u64)
        .read_to_end(&mut output)
        .map_err(|_| "The local engine response could not be read.".to_string())?;

    if output.len() > MAX_RESPONSE_BYTES {
        let _ = child.kill();
        let _ = child.wait();
        return Err("The local engine response exceeds the 5 MiB size limit.".to_string());
    }

    let status = child.wait().map_err(|_| "The local engine process did not exit cleanly.".to_string())?;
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
        .invoke_handler(tauri::generate_handler![engine_request])
        .run(tauri::generate_context!())
        .expect("error while running Thorio Verity");
}
