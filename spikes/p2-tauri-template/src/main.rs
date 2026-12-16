use c2a_p2_tauri_spike::{
    data_directory_for, read_manifest, resolve_asset_path, resolve_icon_path, AssetError,
};
use http::{header, Method, Request, Response, StatusCode};
use std::fs;
use std::path::{Path, PathBuf};
use tauri::{Manager, WebviewUrl, WebviewWindowBuilder};
use url::Url;

const URI_SCHEME: &str = "c2a-spike";
const SPIKE_REPORT_ROUTE: &str = "/__c2a_spike/report";
const MAX_REPORT_BYTES: usize = 64 * 1024;

#[derive(Debug, Default)]
struct Options {
    app_dir: Option<PathBuf>,
    data_root: Option<PathBuf>,
    spike_test: Option<String>,
    report_file: Option<PathBuf>,
}

impl Options {
    fn parse() -> Result<Self, String> {
        let mut options = Self::default();
        let mut args = std::env::args().skip(1);
        while let Some(arg) = args.next() {
            let value = |args: &mut std::iter::Skip<std::env::Args>, flag: &str| {
                args.next()
                    .ok_or_else(|| format!("{flag} requires a value"))
            };
            match arg.as_str() {
                "--app-dir" => {
                    options.app_dir = Some(PathBuf::from(value(&mut args, "--app-dir")?))
                }
                "--data-root" => {
                    options.data_root = Some(PathBuf::from(value(&mut args, "--data-root")?))
                }
                "--spike-test" => options.spike_test = Some(value(&mut args, "--spike-test")?),
                "--report-file" => {
                    options.report_file = Some(PathBuf::from(value(&mut args, "--report-file")?))
                }
                "--help" | "-h" => {
                    println!("Usage: c2a-p2-spike [--app-dir APP_DIR] [--data-root DATA_ROOT] [--spike-test GATE] [--report-file PATH]");
                    std::process::exit(0);
                }
                other => return Err(format!("unknown argument: {other}")),
            }
        }
        if options.spike_test.is_some() != options.report_file.is_some() {
            return Err("--spike-test and --report-file must be supplied together".to_owned());
        }
        Ok(options)
    }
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

fn serve_report(
    request: &Request<Vec<u8>>,
    report_file: Option<&Path>,
    test_mode: Option<&str>,
) -> Response<Vec<u8>> {
    if request.method() != Method::POST || report_file.is_none() || test_mode.is_none() {
        return text_response(StatusCode::NOT_FOUND, "not found");
    }
    if request.body().len() > MAX_REPORT_BYTES {
        return text_response(StatusCode::PAYLOAD_TOO_LARGE, "report too large");
    }
    if serde_json::from_slice::<serde_json::Value>(request.body()).is_err() {
        return text_response(StatusCode::BAD_REQUEST, "invalid JSON report");
    }
    let path = report_file.expect("checked above");
    if let Some(parent) = path.parent() {
        if let Err(error) = fs::create_dir_all(parent) {
            return text_response(
                StatusCode::INTERNAL_SERVER_ERROR,
                &format!("cannot create report directory: {error}"),
            );
        }
    }
    match fs::write(path, request.body()) {
        Ok(()) => respond(
            StatusCode::CREATED,
            "application/json",
            br#"{"ok":true}"#.to_vec(),
        ),
        Err(error) => text_response(
            StatusCode::INTERNAL_SERVER_ERROR,
            &format!("cannot write report: {error}"),
        ),
    }
}

fn mime_type(path: &Path) -> &'static str {
    match path
        .extension()
        .and_then(|extension| extension.to_str())
        .unwrap_or_default()
        .to_ascii_lowercase()
        .as_str()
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

fn serve_request(
    app_dir: &Path,
    www_root: &Path,
    request: Request<Vec<u8>>,
    report_file: Option<&Path>,
    test_mode: Option<&str>,
) -> Response<Vec<u8>> {
    let path = request.uri().path();
    match path {
        "/__icon.png" => serve_icon(app_dir, &request),
        SPIKE_REPORT_ROUTE => serve_report(&request, report_file, test_mode),
        _ => serve_www(www_root, &request),
    }
}

fn app_directory(options: &Options) -> Result<PathBuf, String> {
    let path = if let Some(path) = &options.app_dir {
        path.clone()
    } else {
        std::env::current_exe()
            .map_err(|error| format!("cannot locate executable: {error}"))?
            .parent()
            .ok_or_else(|| "executable has no parent directory".to_owned())?
            .join("app")
    };
    path.canonicalize()
        .map_err(|error| format!("cannot resolve app directory {}: {error}", path.display()))
}

fn run() -> Result<(), String> {
    let options = Options::parse()?;
    let app_dir = app_directory(&options)?;
    let manifest = read_manifest(&app_dir)?;
    resolve_icon_path(&app_dir)
        .map_err(|error| format!("app/icon.png is unavailable: {error:?}"))?;
    let www_root = app_dir.join("www");
    let index = resolve_asset_path(&www_root, "/")
        .map_err(|error| format!("app/www/index.html is unavailable: {error:?}"))?;
    if index.file_name().and_then(|name| name.to_str()) != Some("index.html") {
        return Err("app/www/ must resolve to index.html".to_owned());
    }
    let id = manifest.id;
    let title = manifest
        .name
        .filter(|name| !name.trim().is_empty())
        .unwrap_or_else(|| id.clone());
    let test_mode = options.spike_test.clone();
    let report_file = options.report_file.clone();
    let protocol_app_dir = app_dir.clone();
    let protocol_www_root = www_root.clone();
    let protocol_test_mode = test_mode.clone();
    let protocol_report_file = report_file.clone();

    tauri::Builder::default()
        .register_uri_scheme_protocol(URI_SCHEME, move |_context, request| {
            serve_request(
                &protocol_app_dir,
                &protocol_www_root,
                request,
                protocol_report_file.as_deref(),
                protocol_test_mode.as_deref(),
            )
        })
        .setup(move |app| {
            let apps_root = if let Some(root) = &options.data_root {
                root.clone()
            } else {
                app.path().app_local_data_dir()?.join("apps")
            };
            let data_directory =
                data_directory_for(&apps_root, &id).map_err(std::io::Error::other)?;
            fs::create_dir_all(&data_directory)?;

            let mut page_url = Url::parse(&format!("{URI_SCHEME}://localhost/index.html"))
                .map_err(std::io::Error::other)?;
            if let Some(mode) = &test_mode {
                page_url.query_pairs_mut().append_pair("spikeTest", mode);
            }
            WebviewWindowBuilder::new(app, "main", WebviewUrl::External(page_url))
                .title(title)
                .inner_size(960.0, 720.0)
                .data_directory(data_directory)
                .build()?;
            Ok(())
        })
        .run(tauri::generate_context!())
        .map_err(|error| format!("Tauri runtime failed: {error}"))
}

fn main() {
    if let Err(error) = run() {
        eprintln!("C2A_P2_SPIKE_STARTUP_ERROR: {error}");
        std::process::exit(2);
    }
}
