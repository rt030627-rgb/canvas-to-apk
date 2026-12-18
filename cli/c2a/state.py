"""Per-package state, atomic writes, backups, and local key protection."""

from __future__ import annotations

import codecs
import ctypes
import errno
import json
import locale
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .errors import C2AError
from .paths import repo_root

_PACKAGE_FILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_WINDOWS_SID_RE = re.compile(r"\bS-\d-\d+(?:-\d+)+\b", re.IGNORECASE)
_BUILTIN_ADMINISTRATORS_SID = "S-1-5-32-544"

_FILE_READ_DATA = 0x0001
_FILE_WRITE_DATA = 0x0002
_FILE_APPEND_DATA = 0x0004
_FILE_READ_EA = 0x0008
_FILE_WRITE_EA = 0x0010
_FILE_READ_ATTRIBUTES = 0x0080
_FILE_WRITE_ATTRIBUTES = 0x0100
_READ_CONTROL = 0x00020000
_WRITE_DAC = 0x00040000
_WRITE_OWNER = 0x00080000
_SYNCHRONIZE = 0x00100000
_WINDOWS_RW_ACL_MASK = (
    _FILE_READ_DATA
    | _FILE_WRITE_DATA
    | _FILE_APPEND_DATA
    | _FILE_READ_EA
    | _FILE_WRITE_EA
    | _FILE_READ_ATTRIBUTES
    | _FILE_WRITE_ATTRIBUTES
    | _READ_CONTROL
    | _SYNCHRONIZE
)
_ACCESS_ALLOWED_ACE_TYPE = 0
_INHERITED_ACE = 0x10
_SE_FILE_OBJECT = 1
_OWNER_SECURITY_INFORMATION = 0x00000001
_DACL_SECURITY_INFORMATION = 0x00000004
_ACL_SIZE_INFORMATION_CLASS = 2
_UNSUPPORTED_DIRECTORY_FSYNC_ERRNOS = frozenset(
    error for error in (errno.EINVAL, errno.ENOTSUP, getattr(errno, "EOPNOTSUPP", errno.ENOTSUP))
)


class _ACL_SIZE_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("AceCount", ctypes.c_uint32),
        ("AclBytesInUse", ctypes.c_uint32),
        ("AclBytesFree", ctypes.c_uint32),
    ]


class _ACCESS_ALLOWED_ACE(ctypes.Structure):
    _fields_ = [
        ("AceType", ctypes.c_ubyte),
        ("AceFlags", ctypes.c_ubyte),
        ("AceSize", ctypes.c_uint16),
        ("Mask", ctypes.c_uint32),
        ("SidStart", ctypes.c_uint32),
    ]


def _command_encoding() -> str:
    """Use Windows OEM decoding for console tools even when PYTHONUTF8 is enabled."""
    if os.name == "nt":
        try:
            codecs.lookup("oem")
        except LookupError:
            return locale.getpreferredencoding(False) or "utf-8"
        return "oem"
    return locale.getpreferredencoding(False) or "utf-8"


def _home_candidate() -> Path:
    configured = os.environ.get("C2A_HOME")
    return (Path(configured).expanduser() if configured else Path.home() / ".c2a").resolve()


def home_dir() -> Path:
    """Return C2A_HOME or ~/.c2a, always expanded and resolved."""
    candidate = _home_candidate()
    try:
        candidate.relative_to(repo_root().resolve())
    except ValueError:
        return candidate
    raise C2AError(
        "E0501",
        f"C2A_HOME cannot be placed inside the repository: {candidate}",
        "Set C2A_HOME to a directory outside the repository.",
    )


def state_dir() -> Path:
    return home_dir() / "state"


def keys_dir() -> Path:
    return home_dir() / "keys"


def master_key_path() -> Path:
    return home_dir() / "master.key"


def _safe_pkg(pkg: str) -> str:
    if not isinstance(pkg, str) or not _PACKAGE_FILE_RE.fullmatch(pkg) or pkg in {".", ".."}:
        raise ValueError(f"Invalid package identifier: {pkg!r}")
    return pkg


def _state_path(pkg: str) -> Path:
    return state_dir() / f"{_safe_pkg(pkg)}.json"


def _ensure_private_dir(path: Path) -> None:
    """Create a C2A directory and enforce owner-only POSIX access."""
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(path, 0o700)


def _fsync_directory(path: Path) -> bool:
    """Fsync a directory; return False only where the platform explicitly lacks support."""
    if os.name == "nt":
        return False
    try:
        directory_fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError as exc:
        if exc.errno in _UNSUPPORTED_DIRECTORY_FSYNC_ERRNOS:
            return False
        raise
    return True


@contextmanager
def package_lock(pkg: str) -> Iterator[None]:
    """Serialize the complete build transaction for one package (B12)."""
    package = _safe_pkg(pkg)
    lock_path = home_dir() / "locks" / f"{package}.lock"
    _ensure_private_dir(lock_path.parent)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        with os.fdopen(fd, "r+b", buffering=0) as stream:
            if os.name == "nt":
                import msvcrt

                if os.fstat(stream.fileno()).st_size == 0:
                    stream.write(b"\0")
                while True:
                    stream.seek(0)
                    try:
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        time.sleep(0.05)
                try:
                    yield
                finally:
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    except BaseException:
        # fdopen owns the descriptor after it succeeds; close it if opening failed.
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def _atomic_bytes(path: Path, contents: bytes, *, mode: int = 0o600) -> None:
    _ensure_private_dir(path.parent)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        if os.name != "nt":
            os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as stream:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        if os.name != "nt":
            _fsync_directory(path.parent)
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
        raise


def read_language_setting() -> str:
    """Read the persisted UI language, defaulting safely to English."""
    candidate = _home_candidate()
    try:
        candidate.relative_to(repo_root().resolve())
    except ValueError:
        pass
    else:
        return "en"
    try:
        value = (candidate / "language").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return "en"
    return value if value in {"en", "ko"} else "en"


def write_language_setting(language: str) -> None:
    """Atomically persist one supported UI language under C2A_HOME."""
    if language not in {"en", "ko"}:
        raise ValueError("language must be 'en' or 'ko'")
    _atomic_bytes(home_dir() / "language", f"{language}\n".encode())


def read_ui_scale_setting() -> int:
    """Read the persisted desktop UI scale, defaulting to 100 percent."""
    try:
        value = (home_dir() / "ui-scale").read_text(encoding="ascii").strip()
        scale = int(value)
    except (C2AError, OSError, UnicodeError, ValueError):
        return 100
    return scale if scale in {50, 75, 100} else 100


def write_ui_scale_setting(scale: int) -> None:
    """Atomically persist one supported UI scale under C2A_HOME."""
    if type(scale) is not int or scale not in {50, 75, 100}:
        raise ValueError("scale must be 50, 75, or 100")
    _atomic_bytes(home_dir() / "ui-scale", f"{scale}\n".encode("ascii"))


def _read_object(path: Path) -> dict[str, Any]:
    parsed = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"Not a JSON object: {path}")  # noqa: TRY004
    return parsed


def _atomic_json(path: Path, value: dict[str, Any], *, backup: bool = True) -> None:
    encoded = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if backup and path.is_file():
        try:
            _read_object(path)
            _atomic_bytes(path.with_name(path.name + ".bak"), path.read_bytes())
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
            # Keep the last known-good .bak if the current file has already been damaged.
            pass
    _atomic_bytes(path, encoded)


def _legacy_states(legacy: dict[str, Any]) -> dict[str, dict[str, Any]]:
    for key in ("packages", "apps", "states"):
        nested = legacy.get(key)
        if isinstance(nested, dict):
            return {str(pkg): value for pkg, value in nested.items() if isinstance(value, dict)}
    reserved = {"schemaVersion", "createdAt", "updatedAt", "version", "packages", "apps", "states"}
    return {
        str(pkg): value
        for pkg, value in legacy.items()
        if pkg not in reserved and isinstance(value, dict)
    }


def _migrate_legacy() -> None:
    legacy_path = home_dir() / "state.json"
    migrated_path = home_dir() / "state.json.migrated"
    if not legacy_path.is_file() or migrated_path.exists():
        return
    try:
        old = _read_object(legacy_path)
        entries = _legacy_states(old)
        for pkg, state in entries.items():
            path = _state_path(pkg)
            if not path.exists():
                _atomic_json(path, state, backup=False)
        os.replace(legacy_path, migrated_path)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise C2AError(
            "E0504",
            f"Failed to move the old version status file to the package-specific file: {exc}",
            "After saving state.json, check the JSON and package key.",
        ) from exc


def _ensure_layout(*, migrate: bool = True) -> None:
    root = home_dir()
    _ensure_private_dir(root)
    state_path = root / "state"
    _ensure_private_dir(state_path)
    _ensure_private_dir(root / "keys")
    meta = state_path / "_meta.json"
    if not meta.exists():
        _atomic_json(
            meta,
            {
                "schemaVersion": 1,
                "createdAt": datetime.now(UTC).astimezone().isoformat(timespec="seconds"),
            },
            backup=False,
        )
    if migrate:
        _migrate_legacy()


def _current_windows_sid() -> str | None:
    """Read the current Windows account SID without depending on its display name."""
    try:
        result = subprocess.run(
            ["whoami", "/user", "/fo", "csv", "/nh"],
            check=False,
            capture_output=True,
            text=True,
            encoding=_command_encoding(),
            errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    matches = _WINDOWS_SID_RE.findall((result.stdout or "") + "\n" + (result.stderr or ""))
    return matches[0].upper() if len(matches) == 1 else None


def _windows_last_error() -> int:
    """Return ctypes' captured Win32 last-error value when available."""
    get_last_error = getattr(ctypes, "get_last_error", None)
    return int(get_last_error()) if get_last_error is not None else 0


def _try_repair_windows_file_owner(path: Path, user_sid: str) -> tuple[bool, str]:
    """Try once to assign an Administrators-owned file to the current user."""
    try:
        result = subprocess.run(
            ["icacls", str(path), "/setowner", f"*{user_sid}"],
            check=False,
            capture_output=True,
            text=True,
            encoding=_command_encoding(),
            errors="replace",
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if result.returncode == 0:
        return True, ""
    return False, f"returncode={result.returncode}, stderr={result.stderr.strip()}"


def _verify_windows_file_dacl(
    path: str | Path,
    user_sid: str,
    *,
    quiet: bool = False,
    _owner_repair_attempted: bool = False,
) -> bool:
    """Verify one explicit read/write ACE for the current user, without parsing icacls text."""
    def _warn(*args: Any, **kwargs: Any) -> None:
        if not quiet:
            print(*args, **kwargs)

    target = Path(path)
    try:
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get_security = advapi32.GetNamedSecurityInfoW
        get_security.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_int,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        get_security.restype = ctypes.c_uint32
        get_acl_info = advapi32.GetAclInformation
        get_acl_info.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int]
        get_acl_info.restype = ctypes.c_int
        get_ace = advapi32.GetAce
        get_ace.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
        get_ace.restype = ctypes.c_int
        convert_sid = advapi32.ConvertSidToStringSidW
        convert_sid.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)]
        convert_sid.restype = ctypes.c_int
        local_free = kernel32.LocalFree
        local_free.argtypes = [ctypes.c_void_p]
        local_free.restype = ctypes.c_void_p
    except (AttributeError, OSError) as exc:
        _warn(f"Warning: {target.name} Failed to load the Win32 ACL API: {exc}", file=sys.stderr)
        return False

    security_descriptor = ctypes.c_void_p()
    sid_string = ctypes.c_wchar_p()
    owner_sid_string = ctypes.c_wchar_p()
    try:
        owner = ctypes.c_void_p()
        group = ctypes.c_void_p()
        dacl = ctypes.c_void_p()
        status = get_security(
            str(target),
            _SE_FILE_OBJECT,
            _DACL_SECURITY_INFORMATION | _OWNER_SECURITY_INFORMATION,
            ctypes.byref(owner),
            ctypes.byref(group),
            ctypes.byref(dacl),
            ctypes.byref(security_descriptor),
        )
        if status != 0:
            _warn(
                f"Warning: {target.name} GetNamedSecurityInfoW failed: Return code={status}.",
                file=sys.stderr,
            )
            return False
        if not owner.value:
            _warn(f"Warning: {target.name} File owner SID is missing.", file=sys.stderr)
            return False
        if not convert_sid(owner, ctypes.byref(owner_sid_string)):
            _warn(
                f"Warning: {target.name} ConvertSidToStringSidW failed for the file owner: "
                f"GetLastError={_windows_last_error()}.",
                file=sys.stderr,
            )
            return False
        actual_owner_sid = owner_sid_string.value or ""
        owner_is_user = actual_owner_sid.upper() == user_sid.upper()
        owner_is_administrators = actual_owner_sid.upper() == _BUILTIN_ADMINISTRATORS_SID
        if not owner_is_user and not owner_is_administrators:
            _warn(
                f"Warning: {target.name} file owner SID mismatch: "
                f"expected={user_sid}, actual={actual_owner_sid}.",
                file=sys.stderr,
            )
            return False
        if owner_is_administrators and not _owner_repair_attempted:
            repaired, detail = _try_repair_windows_file_owner(target, user_sid)
            if not repaired:
                _warn(
                    f"Warning: {target.name} owner repair from BUILTIN\\Administrators failed: {detail}.",
                    file=sys.stderr,
                )
            return _verify_windows_file_dacl(
                target,
                user_sid,
                quiet=quiet,
                _owner_repair_attempted=True,
            )
        if not dacl.value:
            _warn(f"Warning: {target.name} No DACL.", file=sys.stderr)
            return False

        acl_info = _ACL_SIZE_INFORMATION()
        if not get_acl_info(
            dacl,
            ctypes.byref(acl_info),
            ctypes.sizeof(acl_info),
            _ACL_SIZE_INFORMATION_CLASS,
        ):
            _warn(
                f"Warning: {target.name} GetAclInformation failed: GetLastError={_windows_last_error()}",
                file=sys.stderr,
            )
            return False
        if acl_info.AceCount != 1:
            _warn(
                f"Warning: {target.name} DACL AceCount={acl_info.AceCount}; Not a single ACE.",
                file=sys.stderr,
            )
            return False

        ace_pointer = ctypes.c_void_p()
        if not get_ace(dacl, 0, ctypes.byref(ace_pointer)):
            _warn(f"Warning: {target.name} GetAce failed: GetLastError={_windows_last_error()}", file=sys.stderr)
            return False
        ace = ctypes.cast(ace_pointer, ctypes.POINTER(_ACCESS_ALLOWED_ACE)).contents
        if ace.AceType != _ACCESS_ALLOWED_ACE_TYPE:
            _warn(
                f"Warning: {target.name} ACE type is not ACCESS_ALLOWED_ACE: AceType={ace.AceType}.",
                file=sys.stderr,
            )
            return False
        if ace.AceFlags & _INHERITED_ACE:
            _warn(
                f"Warning: {target.name} ACE has an inheritance flag: AceFlags=0x{ace.AceFlags:02x}.",
                file=sys.stderr,
            )
            return False

        minimum_ace_size = ctypes.sizeof(_ACCESS_ALLOWED_ACE) + 8
        if ace.AceSize < minimum_ace_size:
            _warn(
                f"Warning: {target.name} ACE is too small to contain the SID: AceSize={ace.AceSize}.",
                file=sys.stderr,
            )
            return False

        sid_address = ctypes.cast(ace_pointer, ctypes.c_void_p).value + 8
        sid_pointer = ctypes.c_void_p(sid_address)
        if not convert_sid(sid_pointer, ctypes.byref(sid_string)):
            _warn(
                f"Warning: {target.name} ConvertSidToStringSidW failed: GetLastError={_windows_last_error()}.",
                file=sys.stderr,
            )
            return False
        actual_sid = sid_string.value or ""
        if actual_sid.upper() != user_sid.upper():
            _warn(
                f"Warning: {target.name} ACE SID mismatch: expected={user_sid}, actual={actual_sid}.",
                file=sys.stderr,
            )
            return False

        mask = ace.Mask
        required_mask = _FILE_READ_DATA | _FILE_WRITE_DATA
        missing_mask = required_mask & ~mask
        unexpected_mask = mask & ~_WINDOWS_RW_ACL_MASK
        if missing_mask:
            _warn(
                f"Warning: {target.name} ACL mask 0x{mask:08x} is missing required read/write permissions "
                f"(missing=0x{missing_mask:08x}).",
                file=sys.stderr,
            )
            return False
        if unexpected_mask:
            extra_rights = []
            if unexpected_mask & _WRITE_DAC:
                extra_rights.append("WRITE_DAC")
            if unexpected_mask & _WRITE_OWNER:
                extra_rights.append("WRITE_OWNER")
            detail = f" ({', '.join(extra_rights)})" if extra_rights else ""
            _warn(
                f"Warning: {target.name} ACL mask 0x{mask:08x} contains permissions that are not allowed "
                f"(extra=0x{unexpected_mask:08x}{detail}).",
                file=sys.stderr,
            )
            return False
        return True
    except (AttributeError, OSError, TypeError, ValueError) as exc:
        _warn(f"Warning: {target.name} Win32 DACL revalidation failed: {exc}", file=sys.stderr)
        return False
    finally:
        for allocated_sid in (sid_string, owner_sid_string):
            if not allocated_sid:
                continue
            try:
                if local_free(ctypes.cast(allocated_sid, ctypes.c_void_p)):
                    _warn(
                        f"Warning: failed to free a SID string for {target.name}: "
                        f"GetLastError={_windows_last_error()}",
                        file=sys.stderr,
                    )
            except (OSError, TypeError, ValueError) as exc:
                _warn(f"Warning: {target.name} Error releasing SID string memory: {exc}", file=sys.stderr)
        if security_descriptor.value:
            try:
                if local_free(security_descriptor):
                    _warn(
                        f"Warning: failed to free the security descriptor for {target.name}: "
                        f"GetLastError={_windows_last_error()}",
                        file=sys.stderr,
                    )
            except (OSError, TypeError, ValueError) as exc:
                _warn(f"Warning: {target.name} Error uninitializing security descriptor memory: {exc}", file=sys.stderr)


def protect_private_file(path: str | Path) -> bool:
    """Apply owner-only POSIX mode or a single read/write Windows ACL grant."""
    target = Path(path)
    try:
        if os.name == "nt":
            user_sid = _current_windows_sid()
            if user_sid is None:
                print(f"Warning: {target.name} The current user's SID could not be verified.", file=sys.stderr)
                return False
            if _verify_windows_file_dacl(target, user_sid, quiet=True):
                return True
            result = subprocess.run(
                ["icacls", str(target), "/inheritance:r", "/grant:r", f"*{user_sid}:(R,W)"],
                check=False,
                capture_output=True,
                text=True,
                encoding=_command_encoding(),
                errors="replace",
            )
            if result.returncode != 0:
                print(
                    f"Warning: icacls could not restrict access to {target.name}: "
                    f"returncode={result.returncode}, stderr={result.stderr.strip()}",
                    file=sys.stderr,
                )
                return False
            return _verify_windows_file_dacl(target, user_sid)
        os.chmod(target, 0o600)
        return True
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"Warning: failed to restrict permissions for {target.name}: {exc}", file=sys.stderr)
        return False


def master_key() -> bytes:
    """Create or read the stable 32-byte master key outside the repository."""
    _ensure_layout()
    path = master_key_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    created = False
    with package_lock("master-key"):
        try:
            key = path.read_bytes()
        except FileNotFoundError:
            key = os.urandom(32)
            _atomic_bytes(path, key)
            created = True
        except OSError as exc:
            raise C2AError("E0501", f"Failed to read master.key: {exc}", str(path.parent)) from exc
        if len(key) != 32:
            raise C2AError("E0501", "The master.key size is not 32 bytes.", "Restore the key file from a secure backup")
        if not protect_private_file(path):
            if created:
                path.unlink(missing_ok=True)
            raise C2AError("E0501", "Failed to restrict master.key permissions", "Check the file permissions of C2A_HOME.")
        return key


def _recover_from_backup(path: Path) -> dict[str, Any] | None:
    backup_path = path.with_name(path.name + ".bak")
    if not backup_path.is_file():
        return None
    try:
        recovered = _read_object(backup_path)
        _atomic_json(path, recovered, backup=False)
        return recovered
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        return None


def load(pkg: str) -> dict[str, Any]:
    """Load package state, restoring the last valid .bak after corruption."""
    _safe_pkg(pkg)
    _ensure_layout()
    path = _state_path(pkg)
    if not path.exists():
        return {}
    try:
        return _read_object(path)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        recovered = _recover_from_backup(path)
        if recovered is not None:
            return recovered
        raise C2AError(
            "E0504",
            f"Both the package status and the backup are corrupted: {pkg}",
            "Preserve the state file and restore it manually.",
        ) from exc


def save(pkg: str, st: dict[str, Any]) -> None:
    """Atomically replace only this package's state and retain its .bak."""
    _safe_pkg(pkg)
    if not isinstance(st, dict):
        raise TypeError("The state value must be a JSON object.")
    _ensure_layout()
    _atomic_json(_state_path(pkg), st)


def bump(pkg: str, name: str, *, version_code: int | None = None) -> int:
    """Advance one package's versionCode and store its display name."""
    st = load(pkg)
    old = st.get("versionCode", 0)
    if isinstance(old, bool) or not isinstance(old, int) or old < 0:
        raise C2AError("E0505", f"The existing versionCode is invalid: {old!r}", "Check the state file")
    if version_code is None:
        next_code = old + 1
    elif isinstance(version_code, bool) or not isinstance(version_code, int) or version_code <= old:
        raise C2AError(
            "E0505",
            f"versionCode must be greater than the previous value ({old}): {version_code!r}",
            "Specify a larger integer for --version-code.",
        )
    else:
        next_code = version_code
    st["versionCode"] = next_code
    st["name"] = name
    save(pkg, st)
    return next_code


def cert_sha(pkg: str) -> str | None:
    value = load(pkg).get("certSha256")
    return value if isinstance(value, str) and value else None


def list_pkgs() -> list[str]:
    """Scan package state files without a shared index or global lock."""
    _ensure_layout()
    packages: list[str] = []
    for path in state_dir().glob("*.json"):
        if path.name == "_meta.json":
            continue
        pkg = path.stem
        try:
            _safe_pkg(pkg)
            _read_object(path)
        except (ValueError, OSError, UnicodeError, json.JSONDecodeError):
            continue
        packages.append(pkg)
    return sorted(packages)


def forget(pkg: str) -> bool:
    """Forget package metadata while retaining its monotonic signing-key generation."""
    _safe_pkg(pkg)
    with package_lock(pkg):
        _ensure_layout()
        path = _state_path(pkg)
        backup = path.with_name(path.name + ".bak")
        existed = path.exists() or backup.exists()
        current = load(pkg) if path.exists() else {}
        generation = current.get("keyGeneration", 0)
        if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
            raise C2AError("E0504", f"The keyGeneration value of the state is incorrect: {pkg}", "Check the key generation in the status file.")
        if generation:
            _atomic_json(path, {"keyGeneration": generation}, backup=False)
        else:
            path.unlink(missing_ok=True)
        backup.unlink(missing_ok=True)
        return existed


def rotate_key(pkg: str) -> bool:
    """Remove this package's persistent PKCS#12 and clear its recorded cert hash."""
    _safe_pkg(pkg)
    with package_lock(pkg):
        return _rotate_key_locked(pkg)


def _rotate_key_locked(pkg: str) -> bool:
    """Rotate a package key while the caller already owns its package lock."""
    _safe_pkg(pkg)
    _ensure_layout()
    key_path = keys_dir() / f"{pkg}.p12"
    existed = key_path.exists()
    st = load(pkg)
    generation = st.get("keyGeneration", 0)
    if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
        raise C2AError("E0504", f"The keyGeneration value of the state is incorrect: {pkg}", "Check the key generation in the status file.")
    st["keyGeneration"] = generation + 1
    st.pop("certSha256", None)
    save(pkg, st)
    key_path.unlink(missing_ok=True)
    return existed
