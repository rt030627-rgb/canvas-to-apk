#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use c2a_desktop_template::{
    entry_url_path, read_manifest, resolve_asset_path, resolve_icon_path, AssetError,
};
use http::{header, Method, Request, Response, StatusCode};
use std::fs;
use std::path::{Path, PathBuf};
use tauri::{Manager, WebviewUrl, WebviewWindowBuilder};
use url::Url;

const URI_SCHEME: &str = "c2a-desktop";

fn uses_frameless_close_route(frameless: bool, path: &str) -> bool {
    frameless && path == "/__close-window"
}

fn disable_native_shadow(transparent: bool, frameless: bool) -> bool {
    transparent && frameless
}

fn respond(status: StatusCode, content_type: &str, body: Vec<u8>) -> Response<Vec<u8>> {
    Response::builder()
        .status(status)
        .header(header::CONTENT_TYPE, content_type)
        .header(header::X_CONTENT_TYPE_OPTIONS, "nosniff")
        .header(header::CACHE_CONTROL, "no-store")
        .body(body)
        .expect("static HTTP response is valid")
}

fn text_response(status: StatusCode, message: &str) -> Response<Vec<u8>> {
    respond(
        status,
        "text/plain; charset=utf-8",
        message.as_bytes().to_vec(),
    )
}

fn serve_icon(app_dir: &Path, request: &Request<Vec<u8>>) -> Response<Vec<u8>> {
    if request.method() != Method::GET && request.method() != Method::HEAD {
        return text_response(StatusCode::METHOD_NOT_ALLOWED, "method not allowed");
    }
    match resolve_icon_path(app_dir)
        .and_then(|path| fs::read(path).map_err(|_| AssetError::NotFound))
    {
        Ok(bytes) => {
            if request.method() == Method::HEAD {
                respond(StatusCode::OK, "image/png", Vec::new())
            } else {
                respond(StatusCode::OK, "image/png", bytes)
            }
        }
        Err(error) => text_response(error.status(), "app icon unavailable"),
    }
}

fn mime_type(path: &Path) -> &'static str {
    match path
        .extension()
        .and_then(|extension| extension.to_str())
        .unwrap_or_default()
    {
        "html" | "htm" => "text/html; charset=utf-8",
        "js" | "mjs" => "text/javascript; charset=utf-8",
        "json" => "application/json; charset=utf-8",
        "wasm" => "application/wasm",
        "css" => "text/css; charset=utf-8",
        "png" => "image/png",
        "svg" => "image/svg+xml",
        "txt" => "text/plain; charset=utf-8",
        _ => "application/octet-stream",
    }
}

fn serve_www(www_root: &Path, request: &Request<Vec<u8>>) -> Response<Vec<u8>> {
    if request.method() != Method::GET && request.method() != Method::HEAD {
        return text_response(StatusCode::METHOD_NOT_ALLOWED, "method not allowed");
    }
    let path = match resolve_asset_path(www_root, request.uri().path()) {
        Ok(path) => path,
        Err(error) => return text_response(error.status(), "asset path rejected or not found"),
    };
    match fs::read(&path) {
        Ok(bytes) => {
            if request.method() == Method::HEAD {
                respond(StatusCode::OK, mime_type(&path), Vec::new())
            } else {
                respond(StatusCode::OK, mime_type(&path), bytes)
            }
        }
        Err(_) => text_response(StatusCode::NOT_FOUND, "asset not found"),
    }
}

fn serve_request(app_dir: &Path, www_root: &Path, request: Request<Vec<u8>>) -> Response<Vec<u8>> {
    if request.uri().path() == "/__icon.png" {
        serve_icon(app_dir, &request)
    } else {
        serve_www(www_root, &request)
    }
}

fn app_directory() -> Result<PathBuf, String> {
    let executable =
        std::env::current_exe().map_err(|error| format!("cannot locate executable: {error}"))?;
    let parent = executable
        .parent()
        .ok_or_else(|| "executable has no parent directory".to_owned())?;
    parent
        .join("app")
        .canonicalize()
        .map_err(|error| format!("cannot resolve app directory: {error}"))
}

fn show_startup_error(message: &str) {
    eprintln!("C2A_DESKTOP_STARTUP_ERROR: {message}");
    #[cfg(windows)]
    show_windows_error(message);
    #[cfg(target_os = "linux")]
    show_linux_error(message);
}

#[cfg(windows)]
#[allow(unsafe_code)]
fn show_windows_error(message: &str) {
    use std::iter::once;
    use windows_sys::Win32::UI::WindowsAndMessaging::{MessageBoxW, MB_ICONERROR, MB_OK};
    let title: Vec<u16> = "c2a Desktop".encode_utf16().chain(once(0)).collect();
    let body: Vec<u16> = message.encode_utf16().chain(once(0)).collect();
    // SAFETY: both UTF-16 vectors are NUL-terminated and valid for this synchronous call;
    // null owner is intentional because no Tauri window exists on startup failure.
    unsafe {
        MessageBoxW(
            std::ptr::null_mut(),
            body.as_ptr(),
            title.as_ptr(),
            MB_OK | MB_ICONERROR,
        )
    };
}

#[cfg(target_os = "linux")]
fn show_linux_error(message: &str) {
    use std::process::Command;
    for (program, args) in [
        (
            "zenity",
            vec!["--error", "--title=c2a Desktop", "--text", message],
        ),
        (
            "kdialog",
            vec!["--error", message, "--title", "c2a Desktop"],
        ),
        (
            "notify-send",
            vec!["--urgency=critical", "c2a Desktop", message],
        ),
    ] {
        if Command::new(program)
            .args(&args)
            .status()
            .map(|status| status.success())
            .unwrap_or(false)
        {
            return;
        }
    }
}

fn run() -> Result<(), String> {
    let app_dir = app_directory()?;
    let manifest = read_manifest(&app_dir)?;
    let icon_path = resolve_icon_path(&app_dir)
        .map_err(|error| format!("app/icon.png is unavailable: {error:?}"))?;
    let icon_bytes =
        fs::read(icon_path).map_err(|error| format!("cannot read app/icon.png: {error}"))?;
    let window_icon = tauri::image::Image::from_bytes(&icon_bytes)
        .map_err(|error| format!("cannot decode app/icon.png: {error}"))?;
    let www_root = app_dir.join("www");
    let entry = manifest.entry;
    c2a_desktop_template::validate_entry(&entry)
        .map_err(|error| format!("invalid app/desktop.json entry: {error}"))?;
    let entry_url_path = entry_url_path(&entry)
        .map_err(|error| format!("invalid app/desktop.json entry: {error}"))?;
    resolve_asset_path(&www_root, &entry_url_path)
        .map_err(|error| format!("app/www/entry is unavailable: {error:?}"))?;
    let id = manifest.id;
    let title = manifest
        .name
        .filter(|name| !name.trim().is_empty())
        .unwrap_or_else(|| id.clone());
    let protocol_app_dir = app_dir.clone();
    let protocol_www_root = www_root.clone();
    let frameless = manifest.window.frameless;
    let transparent = manifest.window.transparent;
    let always_on_top = manifest.window.always_on_top;

    tauri::Builder::default()
        .register_uri_scheme_protocol(URI_SCHEME, move |context, request| {
            if uses_frameless_close_route(frameless, request.uri().path()) {
                if request.method() != Method::POST {
                    return text_response(StatusCode::METHOD_NOT_ALLOWED, "method not allowed");
                }
                return match context.app_handle().get_webview_window("main") {
                    Some(window) => match window.close() {
                        Ok(()) => respond(
                            StatusCode::NO_CONTENT,
                            "text/plain; charset=utf-8",
                            Vec::new(),
                        ),
                        Err(_) => text_response(
                            StatusCode::INTERNAL_SERVER_ERROR,
                            "window could not be closed",
                        ),
                    },
                    None => text_response(StatusCode::NOT_FOUND, "window not found"),
                };
            }
            serve_request(&protocol_app_dir, &protocol_www_root, request)
        })
        .setup(move |app| {
            let apps_root = app
                .path()
                .app_local_data_dir()
                .map_err(|error| std::io::Error::other(error.to_string()))?
                .join("apps");
            let data_directory = c2a_desktop_template::data_directory_for(&apps_root, &id)
                .map_err(std::io::Error::other)?;
            fs::create_dir_all(&data_directory)?;
            #[cfg(windows)]
            let page = format!("http://{URI_SCHEME}.localhost{entry_url_path}");
            #[cfg(not(windows))]
            let page = format!("{URI_SCHEME}://localhost{entry_url_path}");
            let page_url = Url::parse(&page).map_err(std::io::Error::other)?;
            let mut builder =
                WebviewWindowBuilder::new(app, "main", WebviewUrl::External(page_url))
                    .title(title)
                    .inner_size(960.0, 720.0)
                    .data_directory(data_directory)
                    .decorations(!frameless)
                    .transparent(transparent)
                    .always_on_top(always_on_top)
                    .icon(window_icon.clone())
                    .map_err(|error| std::io::Error::other(error.to_string()))?;
            if disable_native_shadow(transparent, frameless) {
                builder = builder.shadow(false);
            }
            builder.build()?;
            Ok(())
        })
        .run(tauri::generate_context!())
        .map_err(|error| format!("Tauri runtime failed: {error}"))
}

fn main() {
    if let Err(error) = run() {
        show_startup_error(&error);
        std::process::exit(2);
    }
}

#[cfg(test)]
mod tests {
    use super::{disable_native_shadow, uses_frameless_close_route};

    #[test]
    fn transparent_frameless_window_disables_shadow_only_for_that_combination() {
        assert!(disable_native_shadow(true, true));
        assert!(!disable_native_shadow(true, false));
        assert!(!disable_native_shadow(false, true));
    }

    #[test]
    fn close_route_is_reserved_only_for_frameless_windows() {
        assert!(uses_frameless_close_route(true, "/__close-window"));
        assert!(!uses_frameless_close_route(false, "/__close-window"));
        assert!(!uses_frameless_close_route(true, "/index.html"));
    }

    #[test]
    fn custom_origin_is_not_file_scheme() {
        #[cfg(windows)]
        let page = url::Url::parse("http://c2a-desktop.localhost/index.html").unwrap();
        #[cfg(not(windows))]
        let page = url::Url::parse("c2a-desktop://localhost/index.html").unwrap();
        assert_ne!(page.scheme(), "file");
    }
}
