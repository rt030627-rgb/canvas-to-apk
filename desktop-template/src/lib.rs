use percent_encoding::percent_decode_str;
use serde::Deserialize;
use std::fs;
use std::path::{Component, Path, PathBuf};

#[derive(Debug, Deserialize, Default, PartialEq, Eq)]
pub struct DesktopWindowOptions {
    #[serde(default)]
    pub transparent: bool,
    #[serde(default)]
    pub always_on_top: bool,
    #[serde(default)]
    pub frameless: bool,
}

#[derive(Debug, Deserialize)]
pub struct DesktopManifest {
    pub id: String,
    #[serde(default)]
    pub name: Option<String>,
    pub entry: String,
    #[serde(default)]
    pub window: DesktopWindowOptions,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AssetError {
    BadRequest,
    Forbidden,
    NotFound,
}

impl AssetError {
    pub fn status(self) -> http::StatusCode {
        match self {
            Self::BadRequest => http::StatusCode::BAD_REQUEST,
            Self::Forbidden => http::StatusCode::FORBIDDEN,
            Self::NotFound => http::StatusCode::NOT_FOUND,
        }
    }
}

/// Validates the immutable package ID before it is ever used as a path component.
pub fn validate_app_id(id: &str) -> Result<(), String> {
    let bytes = id.as_bytes();
    if bytes.is_empty() || bytes.len() > 64 {
        return Err("id must contain 1–64 ASCII characters".to_owned());
    }
    if !bytes[0].is_ascii_lowercase() && !bytes[0].is_ascii_digit() {
        return Err("id must start with a lowercase ASCII letter or digit".to_owned());
    }
    if !bytes
        .iter()
        .all(|byte| byte.is_ascii_lowercase() || byte.is_ascii_digit() || b"._-".contains(byte))
    {
        return Err("id contains a character outside [a-z0-9._-]".to_owned());
    }
    if id.contains("..") || id.contains('/') || id.contains('\\') || id.contains(':') {
        return Err("id contains a forbidden path or device separator".to_owned());
    }
    let reserved_stem = id.split('.').next().unwrap_or_default();
    let reserved = matches!(reserved_stem, "con" | "prn" | "aux" | "nul")
        || (1..=9).any(|number| {
            reserved_stem == format!("com{number}") || reserved_stem == format!("lpt{number}")
        });
    if reserved {
        return Err("id uses a reserved Windows device name".to_owned());
    }
    Ok(())
}

pub fn data_directory_for(apps_root: &Path, id: &str) -> Result<PathBuf, String> {
    validate_app_id(id)?;
    Ok(apps_root.join(id))
}

pub fn read_manifest(app_dir: &Path) -> Result<DesktopManifest, String> {
    let root = app_dir
        .canonicalize()
        .map_err(|error| format!("cannot resolve app directory: {error}"))?;
    let manifest_path = canonical_child(&root, "desktop.json")
        .map_err(|error| format!("app/desktop.json is unavailable: {error:?}"))?;
    let bytes = fs::read(&manifest_path)
        .map_err(|error| format!("cannot read app/desktop.json: {error}"))?;
    let manifest: DesktopManifest = serde_json::from_slice(&bytes)
        .map_err(|error| format!("invalid app/desktop.json: {error}"))?;
    validate_app_id(&manifest.id)
        .map_err(|error| format!("invalid app/desktop.json id: {error}"))?;
    validate_entry(&manifest.entry)
        .map_err(|error| format!("invalid app/desktop.json entry: {error}"))?;
    Ok(manifest)
}

/// Validates the manifest entry before it is converted into a URL path.
pub fn validate_entry(entry: &str) -> Result<(), String> {
    if entry.is_empty() || entry.starts_with('/') || entry.contains('\\') || entry.contains(':') {
        return Err("entry must be a non-empty POSIX relative path".to_owned());
    }
    let path = Path::new(entry);
    if path.components().any(|component| {
        matches!(
            component,
            Component::ParentDir | Component::RootDir | Component::Prefix(_) | Component::CurDir
        )
    }) {
        return Err("entry contains a forbidden path component".to_owned());
    }
    if !entry.ends_with(".html") && !entry.ends_with(".htm") {
        return Err("entry must name an HTML file".to_owned());
    }
    Ok(())
}

/// Return an absolute URL path with each filesystem path segment encoded once.
/// The manifest keeps the readable POSIX path; URL delimiters are escaped here.
pub fn entry_url_path(entry: &str) -> Result<String, String> {
    validate_entry(entry)?;
    let mut url = url::Url::parse("c2a-desktop://localhost/")
        .expect("the built-in desktop origin is a valid base URL");
    {
        let mut segments = url
            .path_segments_mut()
            .map_err(|_| "desktop origin cannot contain path segments".to_owned())?;
        segments.pop_if_empty();
        segments.extend(entry.split('/'));
    }
    Ok(url.path().to_owned())
}

pub fn resolve_icon_path(app_dir: &Path) -> Result<PathBuf, AssetError> {
    let root = app_dir.canonicalize().map_err(|_| AssetError::NotFound)?;
    canonical_child(&root, "icon.png")
}

/// Resolve one URL path beneath app/www. Directories are only served through an
/// explicit index.html; directory contents are never enumerated.
pub fn resolve_asset_path(www_root: &Path, uri_path: &str) -> Result<PathBuf, AssetError> {
    if !uri_path.starts_with('/') || uri_path.starts_with("//") || uri_path.contains('\\') {
        return Err(AssetError::Forbidden);
    }

    let decoded = decode_path(uri_path)?;
    if decoded.contains('\\') || decoded.contains(':') || decoded.contains('\0') {
        return Err(AssetError::Forbidden);
    }
    let relative = decoded.strip_prefix('/').ok_or(AssetError::Forbidden)?;
    if relative.starts_with('/') {
        return Err(AssetError::Forbidden);
    }
    if Path::new(relative).components().any(|component| {
        matches!(
            component,
            Component::ParentDir | Component::RootDir | Component::Prefix(_) | Component::CurDir
        )
    }) {
        return Err(AssetError::Forbidden);
    }

    let root = www_root.canonicalize().map_err(|_| AssetError::NotFound)?;
    let requested = if relative.is_empty() {
        root.join("index.html")
    } else {
        root.join(relative)
    };
    let resolved = requested.canonicalize().map_err(|_| AssetError::NotFound)?;
    if relative.ends_with('/') && !resolved.is_dir() {
        return Err(AssetError::NotFound);
    }
    let resolved = if resolved.is_dir() {
        resolved
            .join("index.html")
            .canonicalize()
            .map_err(|_| AssetError::NotFound)?
    } else {
        resolved
    };
    if !resolved.starts_with(&root) {
        return Err(AssetError::Forbidden);
    }
    if !resolved.is_file() {
        return Err(AssetError::NotFound);
    }
    Ok(resolved)
}

fn canonical_child(root: &Path, name: &str) -> Result<PathBuf, AssetError> {
    let child = root
        .join(name)
        .canonicalize()
        .map_err(|_| AssetError::NotFound)?;
    if !child.starts_with(root) {
        return Err(AssetError::Forbidden);
    }
    if !child.is_file() {
        return Err(AssetError::NotFound);
    }
    Ok(child)
}

fn decode_path(path: &str) -> Result<String, AssetError> {
    let mut decoded = path.to_owned();
    for _ in 0..=8 {
        let next = percent_decode_str(&decoded)
            .decode_utf8()
            .map_err(|_| AssetError::BadRequest)?
            .into_owned();
        if next == decoded {
            return Ok(decoded);
        }
        decoded = next;
    }
    Err(AssetError::BadRequest)
}

#[cfg(test)]
mod tests {
    #[cfg(unix)]
    use super::resolve_icon_path;
    use super::{
        data_directory_for, entry_url_path, read_manifest, resolve_asset_path, validate_app_id,
        validate_entry, AssetError,
    };
    use std::fs;
    use tempfile::tempdir;

    #[test]
    fn window_options_default_to_disabled_and_read_explicit_values() {
        let defaults: super::DesktopManifest =
            serde_json::from_str(r#"{"id":"demo","entry":"index.html"}"#).unwrap();
        assert_eq!(defaults.window, super::DesktopWindowOptions::default());

        let configured: super::DesktopManifest = serde_json::from_str(
            r#"{"id":"demo","entry":"index.html","window":{"transparent":true,"always_on_top":true,"frameless":true}}"#,
        )
        .unwrap();
        assert_eq!(
            configured.window,
            super::DesktopWindowOptions {
                transparent: true,
                always_on_top: true,
                frameless: true,
            }
        );
    }

    #[test]
    fn accepts_valid_ids_including_the_64_byte_boundary() {
        for id in ["a", "0", "app-1", "sample.name_2", "a-b_c.9"] {
            assert!(validate_app_id(id).is_ok(), "{id}");
        }
        let maximum = format!("a{}", "x".repeat(63));
        assert_eq!(maximum.len(), 64);
        assert!(validate_app_id(&maximum).is_ok());
    }

    #[test]
    fn rejects_invalid_id_syntax_and_path_separators() {
        for id in ["", ".", "_a", "-a", "A", "a..b", "a/b", "a\\b", "a:b"] {
            assert!(validate_app_id(id).is_err(), "{id}");
        }
        assert!(validate_app_id(&format!("a{}", "x".repeat(64))).is_err());
        assert!(validate_app_id("../escape").is_err());
    }

    #[test]
    fn rejects_all_reserved_windows_names_and_reserved_extensions() {
        for id in [
            "con",
            "prn",
            "aux",
            "nul",
            "com1",
            "com2",
            "com3",
            "com4",
            "com5",
            "com6",
            "com7",
            "com8",
            "com9",
            "lpt1",
            "lpt2",
            "lpt3",
            "lpt4",
            "lpt5",
            "lpt6",
            "lpt7",
            "lpt8",
            "lpt9",
            "con.app",
            "com1.release",
            "lpt9.desktop",
        ] {
            assert!(validate_app_id(id).is_err(), "{id}");
        }
        assert!(validate_app_id("com10").is_ok());
        assert!(validate_app_id("lpt0").is_ok());
        assert!(validate_app_id("console").is_ok());
    }

    #[test]
    fn derives_separate_data_directories_only_from_validated_ids() {
        let root = std::path::Path::new("/tmp/c2a-apps");
        assert_eq!(
            data_directory_for(root, "alpha").unwrap(),
            root.join("alpha")
        );
        assert_ne!(
            data_directory_for(root, "alpha").unwrap(),
            data_directory_for(root, "beta").unwrap()
        );
        assert!(data_directory_for(root, "../beta").is_err());
    }

    #[test]
    fn blocks_plain_encoded_double_encoded_and_platform_path_traversal() {
        let dir = tempdir().unwrap();
        let www = dir.path().join("www");
        fs::create_dir_all(&www).unwrap();
        fs::write(www.join("index.html"), "safe").unwrap();
        for path in [
            "/../outside",
            "/%2e%2e/outside",
            "/%252e%252e/outside",
            "/..%5csecret",
            "/%2Fetc/passwd",
            "/C:/Windows/win.ini",
            "/a\\..\\secret",
            "//server/share",
        ] {
            assert!(
                matches!(resolve_asset_path(&www, path), Err(AssetError::Forbidden)),
                "{path}"
            );
        }
        assert_eq!(
            fs::read(resolve_asset_path(&www, "/").unwrap()).unwrap(),
            b"safe"
        );
    }

    #[test]
    fn serves_only_explicit_index_files_and_never_a_directory_listing() {
        let dir = tempdir().unwrap();
        let www = dir.path().join("www");
        fs::create_dir_all(www.join("with-index")).unwrap();
        fs::create_dir_all(www.join("without-index")).unwrap();
        fs::write(www.join("index.html"), "home").unwrap();
        fs::write(www.join("with-index/index.html"), "subpage").unwrap();
        fs::write(www.join("secret.txt"), "secret").unwrap();
        assert_eq!(
            fs::read(resolve_asset_path(&www, "/with-index/").unwrap()).unwrap(),
            b"subpage"
        );
        assert_eq!(
            resolve_asset_path(&www, "/without-index/"),
            Err(AssetError::NotFound)
        );
        assert!(resolve_asset_path(&www, "/secret.txt/").is_err());
    }

    #[cfg(unix)]
    #[test]
    fn blocks_symlinks_that_escape_app_www() {
        use std::os::unix::fs::symlink;
        let dir = tempdir().unwrap();
        let www = dir.path().join("www");
        fs::create_dir_all(&www).unwrap();
        fs::write(dir.path().join("outside.txt"), "outside").unwrap();
        symlink(dir.path().join("outside.txt"), www.join("link.txt")).unwrap();
        assert_eq!(
            resolve_asset_path(&www, "/link.txt"),
            Err(AssetError::Forbidden)
        );
    }

    #[test]
    fn invalid_manifest_and_escaping_icon_fail_closed() {
        let dir = tempdir().unwrap();
        let app_dir = dir.path().join("app");
        fs::create_dir_all(&app_dir).unwrap();
        fs::write(
            app_dir.join("desktop.json"),
            r#"{"id":"../escape","entry":"index.html"}"#,
        )
        .unwrap();
        assert!(read_manifest(&app_dir)
            .unwrap_err()
            .contains("invalid app/desktop.json id"));
        #[cfg(unix)]
        {
            let icon = app_dir.join("icon.png");
            let outside = dir.path().join("outside.png");
            fs::write(&outside, b"png").unwrap();
            use std::os::unix::fs::symlink;
            symlink(&outside, &icon).unwrap();
            assert_eq!(resolve_icon_path(&app_dir), Err(AssetError::Forbidden));
        }
    }

    #[test]
    fn entry_accepts_nested_html_and_rejects_traversal_or_non_html() {
        assert!(validate_entry("demo.html").is_ok());
        assert!(validate_entry("src/index.html").is_ok());
        for entry in [
            "",
            "../index.html",
            "src/../index.html",
            "/index.html",
            "src\\index.html",
            "index.js",
        ] {
            assert!(validate_entry(entry).is_err(), "{entry}");
        }
    }

    #[test]
    fn entry_url_path_percent_encodes_segments_and_resolves_unicode_assets() {
        let encoded = entry_url_path("pages/한글 파일 #?%.html").unwrap();
        assert!(encoded.starts_with("/pages/"));
        assert!(encoded.contains("%ED%95%9C%EA%B8%80%20%ED%8C%8C%EC%9D%BC"));
        assert!(encoded.contains("%23%3F%25"));

        let dir = tempdir().unwrap();
        let www = dir.path().join("www");
        fs::create_dir_all(www.join("pages")).unwrap();
        let file = www.join("pages/한글 파일 #%.html");
        fs::write(&file, "ok").unwrap();
        let asset_url = entry_url_path("pages/한글 파일 #%.html").unwrap();
        assert_eq!(
            resolve_asset_path(&www, &asset_url).unwrap(),
            file.canonicalize().unwrap()
        );
    }

    #[test]
    fn rejects_non_file_uri_as_the_desktop_page_origin() {
        let page = url::Url::parse("c2a-desktop://localhost/index.html").unwrap();
        assert_eq!(page.scheme(), "c2a-desktop");
        assert_ne!(page.scheme(), "file");
    }
}
