"""Profile registry and secret-free HTML sidecars for P2 identity locking."""

from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any

from . import state
from .errors import C2AError
from .keys.hkdf import validate_package

SCHEMA_VERSION = 2
_PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_ALLOWED_OPTIONS = frozenset(
    {
        "orientation", "safe", "zoom", "dark", "selectable", "select_scope",
        "jsx", "transpiler", "react", "react_version", "icon_fit", "bg", "fg",
        "emoji", "glyph", "no_backup", "strict_runtime", "strict_imports",
        "allow_multifile", "keep_screen_on", "media_autoplay",
    }
)
_SIDECAR_KEYS = frozenset({"schemaVersion", "profile_id", "package_id", "display_name", "options"})
_PROFILE_KEYS = frozenset({"profile_id", "package_id", "display_name", "options"})
_OPTION_CHOICES = {
    "orientation": {"portrait", "auto", "landscape"},
    "safe": {"pad", "immersive"},
    "zoom": {"lock", "free"},
    "dark": {"auto", "off"},
    "selectable": {"auto", "all", "none"},
    "jsx": {"auto", "off", "runtime"},
    "transpiler": {"esbuild", "none"},
    "react": {"auto", "inject", "off", "esm"},
    "icon_fit": {"fullbleed", "safe", "contain"},
}
_BOOLEAN_OPTIONS = frozenset({
    "no_backup", "strict_runtime", "strict_imports", "allow_multifile",
    "keep_screen_on", "media_autoplay",
})
_COLOR_OPTIONS = frozenset({"bg", "fg"})


def profiles_dir() -> Path:
    return state.home_dir() / "profiles"


def registry_path() -> Path:
    return profiles_dir() / "registry.json"


def sidecar_path(html_path: str | Path) -> Path:
    return Path(f"{Path(html_path)}.c2a.json")


def _error(detail: str) -> C2AError:
    return C2AError("E0504", detail, "Preserve the profile file and resolve it explicitly; c2a will not reset it.")


def _raise_if_future_schema(kind: str, value: Any) -> None:
    version = value.get("schemaVersion") if isinstance(value, dict) else None
    if type(version) is int and version > SCHEMA_VERSION:
        raise _error(
            f"The profile {kind} uses unsupported future schema version {version}; "
            f"supported version is {SCHEMA_VERSION}."
        )


def _profile_id(value: Any) -> str:
    if not isinstance(value, str) or not _PROFILE_ID_RE.fullmatch(value):
        raise ValueError("profile_id must be a non-empty safe identifier")
    return value


def _options(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TypeError("options must be a JSON object")
    unknown = set(value) - _ALLOWED_OPTIONS
    if unknown:
        raise ValueError(f"unsupported or sensitive build option: {', '.join(sorted(unknown))}")
    clean: dict[str, Any] = {}
    for key, item in value.items():
        if key in _OPTION_CHOICES:
            if not isinstance(item, str) or item not in _OPTION_CHOICES[key]:
                raise ValueError(f"invalid value for build option {key}")
        elif key in _BOOLEAN_OPTIONS:
            if not isinstance(item, bool):
                raise ValueError(f"invalid value for build option {key}")
        elif key == "select_scope":
            if not isinstance(item, list) or len(item) > 64 or not all(isinstance(part, str) and len(part) <= 512 for part in item):
                raise ValueError("invalid value for build option select_scope")
            item = list(item)
        elif key in _COLOR_OPTIONS:
            if item is not None and (not isinstance(item, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", item)):
                raise ValueError(f"invalid value for build option {key}")
        elif key in {"react_version", "emoji", "glyph"}:
            if item is not None and (not isinstance(item, str) or len(item) > 64):
                raise ValueError(f"invalid value for build option {key}")
        else:
            raise ValueError(f"invalid value for build option {key}")
        if item is not None:
            clean[key] = item
    return clean


def _validate_profile(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TypeError("profile must be a JSON object")
    if set(value) != _PROFILE_KEYS:
        raise ValueError("profile fields do not match schemaVersion 1 or 2")
    profile_id = _profile_id(value.get("profile_id"))
    package_id = validate_package(value.get("package_id"))
    display_name = value.get("display_name")
    if not isinstance(display_name, str) or not display_name.strip() or len(display_name) > 40:
        raise ValueError("display_name must contain 1 to 40 characters")
    options = _options(value.get("options", {}))
    return {
        "profile_id": profile_id,
        "package_id": package_id,
        "display_name": display_name.strip(),
        "options": options,
    }


def _read_registry(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        _raise_if_future_schema("registry", value)
        if not isinstance(value, dict) or set(value) != {"schemaVersion", "profiles"} or type(value.get("schemaVersion")) is not int or value.get("schemaVersion") not in {1, SCHEMA_VERSION}:
            raise ValueError("schemaVersion must equal 1 or 2")
        rows = value.get("profiles")
        if not isinstance(rows, list):
            raise TypeError("profiles must be an array")
        profiles = [_validate_profile(row) for row in rows]
        ids = [row["profile_id"] for row in profiles]
        packages = [row["package_id"] for row in profiles]
        if len(ids) != len(set(ids)) or len(packages) != len(set(packages)):
            raise ValueError("duplicate profile_id or package_id")
        return profiles
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise _error(f"The profile registry is damaged or unsupported: {path}: {exc}") from exc


def list_profiles() -> list[dict[str, Any]]:
    return _read_registry(registry_path())


def recovery_candidates() -> list[dict[str, str]]:
    """Return packages whose state fingerprint exactly matches their local certificate."""
    from cryptography.hazmat.primitives import hashes

    from .keys.hkdf import _read_keystore

    candidates: list[dict[str, str]] = []
    state_dir = state.state_dir()
    keys_dir = state.keys_dir()
    if not state_dir.is_dir() or not keys_dir.is_dir():
        return candidates
    for state_path in sorted(state_dir.glob("*.json")):
        package = state_path.stem
        try:
            validate_package(package)
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            expected = saved.get("certSha256") if isinstance(saved, dict) else None
            if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
                continue
            certificate = _read_keystore(keys_dir / f"{package}.p12", f"c2a-{package}", package)
            actual = certificate.fingerprint(hashes.SHA256()).hex()
            if actual.lower() != expected.lower():
                continue
            name = saved.get("name") if isinstance(saved.get("name"), str) else package
            candidates.append({"package_id": package, "display_name": name, "cert_sha256": actual})
        except (C2AError, OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
            continue
    return candidates


def get_profile(profile_id: str) -> dict[str, Any] | None:
    wanted = _profile_id(profile_id)
    return next((row for row in list_profiles() if row["profile_id"] == wanted), None)


def find_by_package(package_id: str) -> dict[str, Any] | None:
    package = validate_package(package_id)
    return next((row for row in list_profiles() if row["package_id"] == package), None)


def _write_registry(profiles: list[dict[str, Any]]) -> None:
    directory = profiles_dir()
    directory.mkdir(parents=True, exist_ok=True)
    payload = {"schemaVersion": SCHEMA_VERSION, "profiles": profiles}
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, temp_name = tempfile.mkstemp(prefix=".registry.", suffix=".tmp", dir=directory)
    temp = Path(temp_name)
    try:
        if os.name != "nt":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, registry_path())
        if os.name != "nt":
            try:
                directory_fd = os.open(directory, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except OSError:
                pass
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        temp.unlink(missing_ok=True)
        raise


def save_profile(profile: dict[str, Any]) -> dict[str, Any]:
    try:
        clean = _validate_profile(profile)
    except (TypeError, ValueError) as exc:
        raise _error(f"The profile record is invalid: {exc}") from exc
    with state.package_lock("profile-registry"):
        rows = _read_registry(registry_path())
        by_id = {row["profile_id"]: row for row in rows}
        for row in rows:
            if row["package_id"] == clean["package_id"] and row["profile_id"] != clean["profile_id"]:
                raise _error(f"Package ID {clean['package_id']} is already locked to another profile.")
        by_id[clean["profile_id"]] = clean
        _write_registry(list(by_id.values()))
    return clean


def create_profile(package_id: str, display_name: str, options: dict[str, Any] | None = None, *, profile_id: str | None = None) -> dict[str, Any]:
    return save_profile(
        {
            "profile_id": profile_id or uuid.uuid4().hex,
            "package_id": package_id,
            "display_name": display_name,
            "options": options or {},
        }
    )


def read_sidecar(path: str | Path) -> dict[str, Any] | None:
    target = Path(path)
    if not target.exists():
        return None
    try:
        value = json.loads(target.read_text(encoding="utf-8"))
        _raise_if_future_schema("sidecar", value)
        if not isinstance(value, dict) or set(value) != _SIDECAR_KEYS:
            raise ValueError("sidecar fields do not match schemaVersion 1 or 2")
        if type(value.get("schemaVersion")) is not int or value.get("schemaVersion") not in {1, SCHEMA_VERSION}:
            raise ValueError("schemaVersion must equal 1 or 2")
        profile = _validate_profile(
            {
                "profile_id": value.get("profile_id"),
                "package_id": value.get("package_id"),
                "display_name": value.get("display_name"),
                "options": value.get("options"),
            }
        )
        return {"schemaVersion": SCHEMA_VERSION, **profile}
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise _error(f"The profile sidecar is invalid: {target}: {exc}") from exc


def sidecar_for(profile: dict[str, Any]) -> dict[str, Any]:
    try:
        clean = _validate_profile(profile)
    except (TypeError, ValueError) as exc:
        raise _error(f"The profile record is invalid: {exc}") from exc
    return {"schemaVersion": SCHEMA_VERSION, **clean}


def write_sidecar(html_path: str | Path, profile: dict[str, Any]) -> Path:
    target = sidecar_path(html_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(sidecar_for(profile), ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    temp = Path(temp_name)
    try:
        if os.name != "nt":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        if target.exists():
            existing = read_sidecar(target)
            updated = sidecar_for(profile)
            if existing is None or any(existing[key] != updated[key] for key in ("profile_id", "package_id", "display_name", "options")):
                raise _error(f"The existing profile sidecar conflicts and was not overwritten: {target}")
        os.replace(temp, target)
        return target
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        temp.unlink(missing_ok=True)
        raise


def import_sidecar(value: dict[str, Any], *, replace_existing: bool = False) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _error("The profile sidecar must be a JSON object.")
    clean = read_sidecar_from_value(value)
    existing = get_profile(clean["profile_id"])
    package_owner = find_by_package(clean["package_id"])
    if ((existing and existing != {key: clean[key] for key in ("profile_id", "package_id", "display_name", "options")}) or (package_owner and package_owner["profile_id"] != clean["profile_id"])) and not replace_existing:
        raise _error("The sidecar conflicts with the local registry; explicit profile selection is required.")
    return save_profile({key: clean[key] for key in ("profile_id", "package_id", "display_name", "options")})


def read_sidecar_from_value(value: dict[str, Any]) -> dict[str, Any]:
    _raise_if_future_schema("sidecar", value)
    if set(value) != _SIDECAR_KEYS or type(value.get("schemaVersion")) is not int or value.get("schemaVersion") not in {1, SCHEMA_VERSION}:
        raise _error("The profile sidecar fields or schemaVersion are invalid.")
    try:
        return {"schemaVersion": SCHEMA_VERSION, **_validate_profile({key: value.get(key) for key in ("profile_id", "package_id", "display_name", "options")})}
    except (TypeError, ValueError) as exc:
        raise _error(f"The profile sidecar is invalid: {exc}") from exc
