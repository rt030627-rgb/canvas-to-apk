#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::{create_dir_all, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::{mpsc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use tauri::webview::DownloadEvent;
use tauri::{AppHandle, Manager, RunEvent, Runtime, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;

#[cfg(windows)]
struct WindowsKillOnCloseJob(windows_sys::Win32::Foundation::HANDLE);

#[cfg(windows)]
unsafe impl Send for WindowsKillOnCloseJob {}

#[cfg(windows)]
unsafe impl Sync for WindowsKillOnCloseJob {}

#[cfg(windows)]
impl WindowsKillOnCloseJob {
    fn attach(pid: u32) -> std::io::Result<Self> {
        use std::mem::size_of;
        use std::ptr;
        use windows_sys::Win32::{
            Foundation::CloseHandle,
            System::{
                JobObjects::{
                    AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
                    SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
                    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
                },
                Threading::{OpenProcess, PROCESS_SET_QUOTA, PROCESS_TERMINATE},
            },
        };

        let handle = unsafe { CreateJobObjectW(ptr::null(), ptr::null()) };
        if handle.is_null() {
            return Err(std::io::Error::last_os_error());
        }
        let job = Self(handle);
        let mut limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        let configured = unsafe {
            SetInformationJobObject(
                job.0,
                JobObjectExtendedLimitInformation,
                &limits as *const _ as *const std::ffi::c_void,
                size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            )
        };
        if configured == 0 {
            return Err(std::io::Error::last_os_error());
        }

        let process = unsafe { OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, 0, pid) };
        if process.is_null() {
            return Err(std::io::Error::last_os_error());
        }
        let assigned = unsafe { AssignProcessToJobObject(job.0, process) };
        let error = (assigned == 0).then(std::io::Error::last_os_error);
        unsafe { CloseHandle(process) };
        if let Some(error) = error {
            return Err(error);
        }
        Ok(job)
    }
}

#[cfg(windows)]
impl Drop for WindowsKillOnCloseJob {
    fn drop(&mut self) {
        unsafe { windows_sys::Win32::Foundation::CloseHandle(self.0) };
    }
}

struct SidecarChild {
    child: Mutex<Option<CommandChild>>,
    #[cfg(windows)]
    job: Mutex<Option<WindowsKillOnCloseJob>>,
}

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

fn normalize_desktop_language(value: &str) -> Option<String> {
    let language = value.trim().to_ascii_lowercase();
    (language == "en" || language == "ko").then_some(language)
}

fn desktop_language_override() -> Option<String> {
    std::env::var("C2A_LANG")
        .ok()
        .and_then(|value| normalize_desktop_language(&value))
}

fn expand_user_path(path: PathBuf, home: Option<&Path>) -> PathBuf {
    let Some(home) = home else {
        return path;
    };
    let text = path.to_string_lossy();
    if text == "~" {
        return home.to_path_buf();
    }
    if let Some(rest) = text.strip_prefix("~/").or_else(|| text.strip_prefix("~\\")) {
        return home.join(rest);
    }
    path
}

fn default_desktop_c2a_home(
    system: &str,
    user_home: &Path,
    local_app_data: Option<&Path>,
    xdg_data_home: Option<&Path>,
) -> PathBuf {
    match system {
        "windows" => local_app_data
            .map(Path::to_path_buf)
            .unwrap_or_else(|| user_home.join("AppData").join("Local"))
            .join("c2a"),
        "macos" => user_home
            .join("Library")
            .join("Application Support")
            .join("c2a"),
        _ => xdg_data_home
            .filter(|path| path.is_absolute())
            .map(Path::to_path_buf)
            .unwrap_or_else(|| user_home.join(".local").join("share"))
            .join("c2a"),
    }
}

fn language_setting_path() -> Option<PathBuf> {
    let user_home = std::env::var_os("USERPROFILE")
        .or_else(|| std::env::var_os("HOME"))
        .map(PathBuf::from);
    if let Some(home) = std::env::var_os("C2A_HOME").filter(|value| !value.is_empty()) {
        let configured = expand_user_path(PathBuf::from(home), user_home.as_deref());
        let resolved = if configured.is_absolute() {
            configured
        } else {
            std::env::current_dir().ok()?.join(configured)
        };
        return Some(resolved.join("language"));
    }
    let user_home = user_home?;
    let local_app_data = std::env::var_os("LOCALAPPDATA")
        .filter(|value| !value.is_empty())
        .map(PathBuf::from);
    let xdg_data_home = std::env::var_os("XDG_DATA_HOME")
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .map(|path| expand_user_path(path, Some(&user_home)));
    Some(
        default_desktop_c2a_home(
            std::env::consts::OS,
            &user_home,
            local_app_data.as_deref(),
            xdg_data_home.as_deref(),
        )
        .join("language"),
    )
}

fn read_language_file(path: &std::path::Path) -> Option<String> {
    std::fs::read_to_string(path)
        .ok()
        .and_then(|value| normalize_desktop_language(&value))
}

fn desktop_language_from(
    language_file: Option<&std::path::Path>,
    env_override: Option<&str>,
) -> String {
    if let Some(value) = env_override {
        return normalize_desktop_language(value).unwrap_or_else(|| "en".to_owned());
    }
    language_file
        .and_then(read_language_file)
        .unwrap_or_else(|| "en".to_owned())
}

fn desktop_language() -> String {
    let env_override = std::env::var("C2A_LANG").ok();
    desktop_language_from(language_setting_path().as_deref(), env_override.as_deref())
}

fn append_language_override(parsed: &mut url::Url, language: Option<&str>) {
    if let Some(language) = language {
        parsed.query_pairs_mut().append_pair("lang", language);
    }
}

fn append_desktop_mode(parsed: &mut url::Url) {
    parsed.query_pairs_mut().append_pair("desktop", "1");
}

fn download_notification_payload(success: bool, path: Option<&Path>) -> serde_json::Value {
    serde_json::json!({
        "success": success,
        "path": path.map(|value| value.to_string_lossy().into_owned()),
    })
}

fn stop_sidecar<R: Runtime>(app: &AppHandle<R>) {
    let Some(state) = app.try_state::<SidecarChild>() else {
        return;
    };
    match state.child.lock() {
        Ok(mut child_slot) => {
            if let Some(child) = child_slot.take() {
                match child.kill() {
                    Ok(()) => println!("SIDECAR_TERMINATED"),
                    Err(error) => {
                        eprintln!("SIDECAR_STOP_ERROR {error}");
                        log_desktop_error(&format!("SIDECAR_STOP_ERROR {error}"));
                    }
                }
            }
        }
        Err(_) => {
            eprintln!("SIDECAR_STOP_ERROR mutex poisoned");
            log_desktop_error("SIDECAR_STOP_ERROR mutex poisoned");
        }
    };
    #[cfg(windows)]
    if let Ok(mut job_slot) = state.job.lock() {
        job_slot.take();
    };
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
            let language_from_home = std::env::var_os("C2A_LANG").is_none();
            let (mut events, child) = command
                .args(["--host", "127.0.0.1", "--port", "0", "--preview-port", "0"])
                .env("C2A_PARENT_PID", std::process::id().to_string())
                .env("C2A_LANG", desktop_language())
                .env("C2A_LANG_FROM_HOME", if language_from_home { "1" } else { "0" })
                .env("PYTHONUTF8", "1")
                .env("PYTHONIOENCODING", "utf-8")
                .set_process_group(true)
                .spawn()
                .map_err(|error| {
                    log_desktop_error(&format!("SIDECAR_SPAWN_ERROR {error}"));
                    std::io::Error::other(error.to_string())
                })?;
            #[cfg(windows)]
            let job = match WindowsKillOnCloseJob::attach(child.pid()) {
                Ok(job) => job,
                Err(error) => {
                    let _ = child.kill();
                    log_desktop_error(&format!("SIDECAR_JOB_OBJECT_ERROR {error}"));
                    return Err(error.into());
                }
            };
            app.manage(SidecarChild {
                child: Mutex::new(Some(child)),
                #[cfg(windows)]
                job: Mutex::new(Some(job)),
            });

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
                                let message = "The sidecar exited before it was ready";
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
                    return Err(std::io::Error::other(format!("Sidecar startup timed out: {error}")).into());
                }
            };
            let mut parsed = match url::Url::parse(&target) {
                Ok(parsed) => parsed,
                Err(error) => {
                    log_desktop_error(&format!("SIDECAR_INVALID_URL {target}: {error}"));
                    stop_sidecar(&app.handle());
                    return Err(std::io::Error::other(error).into());
                }
            };
            append_language_override(&mut parsed, desktop_language_override().as_deref());
            append_desktop_mode(&mut parsed);
            if parsed.scheme() != "http"
                || parsed.host_str() != Some("127.0.0.1")
                || parsed.query_pairs().all(|(key, value)| key != "t" || value.is_empty())
            {
                let message = "The sidecar returned an unsafe UI URL";
                log_desktop_error(&format!("SIDECAR_UNSAFE_URL {target}: {message}"));
                stop_sidecar(&app.handle());
                return Err(std::io::Error::other(message).into());
            }

            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::External(parsed))
                .title("c2a")
                .inner_size(1320.0, 900.0)
                .min_inner_size(1120.0, 780.0)
                .resizable(true)
                .on_download(|webview, event| match event {
                    DownloadEvent::Requested { .. } => true,
                    DownloadEvent::Finished { path, success, .. } => {
                        let payload = download_notification_payload(success, path.as_deref());
                        let script = format!(
                            "window.dispatchEvent(new CustomEvent('c2a:download-result', {{ detail: {payload} }}));"
                        );
                        if let Err(error) = webview.eval(&script) {
                            log_desktop_error(&format!("DOWNLOAD_NOTICE_ERROR {error}"));
                        }
                        true
                    }
                    _ => true,
                })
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

#[cfg(test)]
mod tests {
    use super::{
        append_desktop_mode, append_language_override, default_desktop_c2a_home,
        desktop_language_from, download_notification_payload, expand_user_path,
        normalize_desktop_language,
    };
    use std::path::{Path, PathBuf};

    #[test]
    fn desktop_language_override_accepts_only_en_and_ko() {
        assert_eq!(normalize_desktop_language("en"), Some("en".to_owned()));
        assert_eq!(normalize_desktop_language(" ko "), Some("ko".to_owned()));
        assert_eq!(normalize_desktop_language("fr"), None);
        assert_eq!(normalize_desktop_language(""), None);
    }

    #[test]
    fn desktop_data_home_matches_sidecar_platform_defaults() {
        let user_home = Path::new("/home/test");
        assert_eq!(
            default_desktop_c2a_home(
                "windows",
                user_home,
                Some(Path::new("/users/test/AppData/Local")),
                None,
            ),
            PathBuf::from("/users/test/AppData/Local/c2a")
        );
        assert_eq!(
            default_desktop_c2a_home("windows", user_home, None, None),
            PathBuf::from("/home/test/AppData/Local/c2a")
        );
        assert_eq!(
            default_desktop_c2a_home("macos", user_home, None, None),
            PathBuf::from("/home/test/Library/Application Support/c2a")
        );
        assert_eq!(
            default_desktop_c2a_home("linux", user_home, None, Some(Path::new("/tmp/c2a-xdg")),),
            PathBuf::from("/tmp/c2a-xdg/c2a")
        );
        assert_eq!(
            default_desktop_c2a_home("linux", user_home, None, Some(Path::new("relative/path")),),
            PathBuf::from("/home/test/.local/share/c2a")
        );
        assert_eq!(
            expand_user_path(PathBuf::from("~/custom"), Some(user_home)),
            PathBuf::from("/home/test/custom")
        );
    }

    #[test]
    fn desktop_language_reads_saved_file_and_prefers_environment() {
        let unique = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let root = std::env::temp_dir().join(format!("c2a-language-{unique}"));
        std::fs::create_dir_all(&root).unwrap();
        let path = root.join("language");
        std::fs::write(&path, "ko\n").unwrap();

        assert_eq!(desktop_language_from(Some(&path), None), "ko");
        assert_eq!(desktop_language_from(Some(&path), Some("en")), "en");
        assert_eq!(desktop_language_from(Some(&path), Some("fr")), "en");

        std::fs::write(&path, "unsupported\n").unwrap();
        assert_eq!(desktop_language_from(Some(&path), None), "en");
        std::fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn desktop_ui_url_only_gets_language_when_override_is_present() {
        let mut url = url::Url::parse("http://127.0.0.1/?t=token").unwrap();
        append_language_override(&mut url, None);
        assert_eq!(url.query(), Some("t=token"));

        append_language_override(&mut url, Some("ko"));
        assert_eq!(url.query(), Some("t=token&lang=ko"));
        append_desktop_mode(&mut url);
        assert_eq!(url.query(), Some("t=token&lang=ko&desktop=1"));
    }

    #[test]
    fn download_notice_distinguishes_complete_from_incomplete_and_includes_path() {
        let success =
            download_notification_payload(true, Some(Path::new("C:/Users/A/Downloads/c2a.zip")));
        assert_eq!(success["success"], true);
        assert_eq!(success["path"], "C:/Users/A/Downloads/c2a.zip");

        let incomplete = download_notification_payload(false, None);
        assert_eq!(incomplete["success"], false);
        assert!(incomplete["path"].is_null());
    }
}
