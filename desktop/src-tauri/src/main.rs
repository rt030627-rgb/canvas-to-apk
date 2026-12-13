#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::{create_dir_all, OpenOptions};
use std::io::Write;
use std::path::PathBuf;
use std::sync::{mpsc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use tauri::{AppHandle, Manager, RunEvent, Runtime, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;

struct SidecarChild(Mutex<Option<CommandChild>>);

fn log_desktop_message(message: &str) {
    let Some(local_app_data) = std::env::var_os("LOCALAPPDATA") else {
        eprintln!("DESKTOP_LOG_UNAVAILABLE LOCALAPPDATA is not set; {message}");
        return;
    };
    let log_dir = PathBuf::from(local_app_data).join("c2a");
    if let Err(error) = create_dir_all(&log_dir) {
        eprintln!(
            "DESKTOP_LOG_UNAVAILABLE could not create {}: {error}; {message}",
            log_dir.display()
        );
        return;
    }
    let log_path = log_dir.join("desktop.log");
    let timestamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_secs())
        .unwrap_or_default();
    match OpenOptions::new().create(true).append(true).open(&log_path) {
        Ok(mut file) => {
            if let Err(error) = writeln!(file, "{timestamp} {message}") {
                eprintln!(
                    "DESKTOP_LOG_WRITE_ERROR {}: {error}; {message}",
                    log_path.display()
                );
            }
        }
        Err(error) => eprintln!(
            "DESKTOP_LOG_OPEN_ERROR {}: {error}; {message}",
            log_path.display()
        ),
    }
}

fn log_desktop_error(message: &str) {
    log_desktop_message(&format!("ERROR {message}"));
}

fn stop_sidecar<R: Runtime>(app: &AppHandle<R>) {
    let Some(state) = app.try_state::<SidecarChild>() else {
        return;
    };
    let Ok(mut child_slot) = state.0.lock() else {
        eprintln!("SIDECAR_STOP_ERROR mutex poisoned");
        log_desktop_error("SIDECAR_STOP_ERROR mutex poisoned");
        return;
    };
    let Some(child) = child_slot.take() else {
        return;
    };
    match child.kill() {
        Ok(()) => println!("SIDECAR_TERMINATED"),
        Err(error) => {
            eprintln!("SIDECAR_STOP_ERROR {error}");
            log_desktop_error(&format!("SIDECAR_STOP_ERROR {error}"));
        }
    }
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .on_window_event(|window, event| {
            if matches!(event, WindowEvent::CloseRequested { .. }) {
                stop_sidecar(&window.app_handle());
            }
        })
        .setup(|app| {
            let command = app.shell().sidecar("c2a-sidecar").map_err(|error| {
                log_desktop_error(&format!("SIDECAR_RESOLVE_ERROR {error}"));
                std::io::Error::other(error.to_string())
            })?;
            let (mut events, child) = command
                .args(["--host", "127.0.0.1", "--port", "0", "--preview-port", "0"])
                .set_process_group(true)
                .spawn()
                .map_err(|error| {
                    log_desktop_error(&format!("SIDECAR_SPAWN_ERROR {error}"));
                    std::io::Error::other(error.to_string())
                })?;
            app.manage(SidecarChild(Mutex::new(Some(child))));

            let (ready_sender, ready_receiver) = mpsc::channel::<Result<String, String>>();
            tauri::async_runtime::spawn(async move {
                let mut stdout_buffer = String::new();
                let mut ready_sent = false;
                while let Some(event) = events.recv().await {
                    match event {
                        CommandEvent::Stdout(bytes) => {
                            stdout_buffer.push_str(&String::from_utf8_lossy(&bytes));
                            while let Some(newline) = stdout_buffer.find('\n') {
                                let line = stdout_buffer[..newline].trim().to_owned();
                                stdout_buffer.drain(..=newline);
                                if line.is_empty() {
                                    continue;
                                }
                                match serde_json::from_str::<serde_json::Value>(&line) {
                                    Ok(value)
                                        if value.get("event").and_then(|v| v.as_str())
                                            == Some("ready") =>
                                    {
                                        let url = value
                                            .get("url")
                                            .and_then(|v| v.as_str())
                                            .map(str::to_owned);
                                        let pid = value
                                            .get("pid")
                                            .and_then(|v| v.as_u64())
                                            .unwrap_or_default();
                                        let api_port = value
                                            .get("apiPort")
                                            .and_then(|v| v.as_u64())
                                            .unwrap_or_default();
                                        let preview_port = value
                                            .get("previewPort")
                                            .and_then(|v| v.as_u64())
                                            .unwrap_or_default();
                                        if let Some(url) = url {
                                            let _ = ready_sender.send(Ok(url));
                                            ready_sent = true;
                                            println!("SIDECAR_READY pid={pid} api_port={api_port} preview_port={preview_port}");
                                        }
                                    }
                                    Ok(value)
                                        if value.get("event").and_then(|v| v.as_str())
                                            == Some("stopped") =>
                                    {
                                        println!("SIDECAR_EXIT_CONFIRMED");
                                    }
                                    Ok(value)
                                        if value.get("event").and_then(|v| v.as_str())
                                            == Some("error") =>
                                    {
                                        let message = value
                                            .get("error")
                                            .and_then(|v| v.as_str())
                                            .unwrap_or("unknown startup error");
                                        eprintln!("SIDECAR_ERROR {message}");
                                        log_desktop_error(&format!("SIDECAR_ERROR {message}"));
                                        if !ready_sent {
                                            let _ = ready_sender.send(Err(message.to_owned()));
                                            ready_sent = true;
                                        }
                                    }
                                    _ => {
                                        eprintln!("SIDECAR_STDOUT {line}");
                                        log_desktop_message(&format!("SIDECAR_STDOUT {line}"));
                                    }
                                }
                            }
                        }
                        CommandEvent::Stderr(bytes) => {
                            let message = String::from_utf8_lossy(&bytes);
                            if !message.trim().is_empty() {
                                eprintln!("SIDECAR_STDERR {}", message.trim());
                                log_desktop_message(&format!("SIDECAR_STDERR {}", message.trim()));
                            }
                        }
                        CommandEvent::Error(error) => {
                            eprintln!("SIDECAR_EVENT_ERROR {error}");
                            log_desktop_error(&format!("SIDECAR_EVENT_ERROR {error}"));
                            if !ready_sent {
                                let _ = ready_sender.send(Err(error));
                                ready_sent = true;
                            }
                        }
                        CommandEvent::Terminated(_) => {
                            if !ready_sent {
                                let message = "사이드카가 준비되기 전에 종료됐습니다";
                                log_desktop_error(&format!("SIDECAR_TERMINATED_BEFORE_READY {message}"));
                                let _ = ready_sender.send(Err(message.to_owned()));
                            }
                            println!("SIDECAR_PROCESS_EXITED");
                            break;
                        }
                        _ => {}
                    }
                }
            });

            let target = match ready_receiver.recv_timeout(Duration::from_secs(30)) {
                Ok(Ok(url)) => url,
                Ok(Err(error)) => {
                    log_desktop_error(&format!("SIDECAR_STARTUP_FAILED {error}"));
                    stop_sidecar(&app.handle());
                    return Err(std::io::Error::other(error).into());
                }
                Err(error) => {
                    log_desktop_error(&format!("SIDECAR_STARTUP_TIMEOUT {error}"));
                    stop_sidecar(&app.handle());
                    return Err(std::io::Error::other(format!("사이드카 준비 시간 초과: {error}")).into());
                }
            };
            let parsed = match url::Url::parse(&target) {
                Ok(parsed) => parsed,
                Err(error) => {
                    log_desktop_error(&format!("SIDECAR_INVALID_URL {target}: {error}"));
                    stop_sidecar(&app.handle());
                    return Err(std::io::Error::other(error).into());
                }
            };
            if parsed.scheme() != "http"
                || parsed.host_str() != Some("127.0.0.1")
                || parsed.query_pairs().all(|(key, value)| key != "t" || value.is_empty())
            {
                let message = "사이드카가 안전하지 않은 UI URL을 반환했습니다";
                log_desktop_error(&format!("SIDECAR_UNSAFE_URL {target}: {message}"));
                stop_sidecar(&app.handle());
                return Err(std::io::Error::other(message).into());
            }

            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::External(parsed))
                .title("c2a")
                .inner_size(1320.0, 900.0)
                .min_inner_size(1120.0, 780.0)
                .resizable(true)
                .build();
            if let Err(error) = window {
                log_desktop_error(&format!("SIDECAR_WINDOW_CREATE_ERROR {error}"));
                stop_sidecar(&app.handle());
                return Err(error.into());
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("c2a Tauri app build failed");

    app.run(|app_handle, event| match event {
        RunEvent::ExitRequested { .. } | RunEvent::Exit => stop_sidecar(app_handle),
        _ => {}
    });
}
