"""Per-package state, atomic writes, backups, and local key protection."""

from __future__ import annotations

import ctypes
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
_DACL_SECURITY_INFORMATION = 0x00000004
_ACL_SIZE_INFORMATION_CLASS = 2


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
    """Use the Windows OEM code page for console tools, with a portable fallback."""
    return "oem" if os.name == "nt" else locale.getpreferredencoding(False)


def home_dir() -> Path:
    """Return C2A_HOME or ~/.c2a, always expanded and resolved."""
    configured = os.environ.get("C2A_HOME")
    candidate = (Path(configured).expanduser() if configured else Path.home() / ".c2a").resolve()
    try:
        candidate.relative_to(repo_root().resolve())
    except ValueError:
        return candidate
    raise C2AError(
        "E0501",
        f"C2A_HOME은 저장소 내부에 둘 수 없습니다: {candidate}",
        "C2A_HOME을 저장소 밖의 디렉터리로 지정하세요",
    )


def state_dir() -> Path:
    return home_dir() / "state"


def keys_dir() -> Path:
    return home_dir() / "keys"


def master_key_path() -> Path:
    return home_dir() / "master.key"


def _safe_pkg(pkg: str) -> str:
    if not isinstance(pkg, str) or not _PACKAGE_FILE_RE.fullmatch(pkg) or pkg in {".", ".."}:
        raise ValueError(f"유효하지 않은 패키지 식별자입니다: {pkg!r}")
    return pkg


def _state_path(pkg: str) -> Path:
    return state_dir() / f"{_safe_pkg(pkg)}.json"


@contextmanager
def package_lock(pkg: str) -> Iterator[None]:
    """Serialize the complete build transaction for one package (B12)."""
    package = _safe_pkg(pkg)
    lock_path = home_dir() / "locks" / f"{package}.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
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
    path.parent.mkdir(parents=True, exist_ok=True)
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
            try:
                dir_fd = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
            except OSError:
                pass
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


def _read_object(path: Path) -> dict[str, Any]:
    parsed = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"JSON 객체가 아닙니다: {path}")  # noqa: TRY004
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
            f"구버전 상태 파일을 패키지별 파일로 옮기지 못했습니다: {exc}",
            "state.json을 보존한 뒤 JSON과 패키지 키를 확인하세요",
        ) from exc


def _ensure_layout(*, migrate: bool = True) -> None:
    root = home_dir()
    root.mkdir(parents=True, exist_ok=True)
    state_path = root / "state"
    state_path.mkdir(parents=True, exist_ok=True)
    (root / "keys").mkdir(parents=True, exist_ok=True)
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


def _verify_windows_file_dacl(path: str | Path, user_sid: str) -> bool:
    """Verify one explicit read/write ACE for the current user, without parsing icacls text."""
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
        print(f"경고: {target.name} Win32 ACL API를 불러오지 못했습니다: {exc}", file=sys.stderr)
        return False

    security_descriptor = ctypes.c_void_p()
    sid_string = ctypes.c_wchar_p()
    try:
        owner = ctypes.c_void_p()
        group = ctypes.c_void_p()
        dacl = ctypes.c_void_p()
        status = get_security(
            str(target),
            _SE_FILE_OBJECT,
            _DACL_SECURITY_INFORMATION,
            ctypes.byref(owner),
            ctypes.byref(group),
            ctypes.byref(dacl),
            ctypes.byref(security_descriptor),
        )
        if status != 0:
            print(
                f"경고: {target.name} GetNamedSecurityInfoW 실패: 반환 코드={status}.",
                file=sys.stderr,
            )
            return False
        if not dacl.value:
            print(f"경고: {target.name} DACL이 없습니다.", file=sys.stderr)
            return False

        acl_info = _ACL_SIZE_INFORMATION()
        if not get_acl_info(
            dacl,
            ctypes.byref(acl_info),
            ctypes.sizeof(acl_info),
            _ACL_SIZE_INFORMATION_CLASS,
        ):
            print(
                f"경고: {target.name} GetAclInformation 실패: GetLastError={_windows_last_error()}",
                file=sys.stderr,
            )
            return False
        if acl_info.AceCount != 1:
            print(
                f"경고: {target.name} DACL AceCount={acl_info.AceCount}; 단일 ACE가 아닙니다.",
                file=sys.stderr,
            )
            return False

        ace_pointer = ctypes.c_void_p()
        if not get_ace(dacl, 0, ctypes.byref(ace_pointer)):
            print(f"경고: {target.name} GetAce 실패: GetLastError={_windows_last_error()}", file=sys.stderr)
            return False
        ace = ctypes.cast(ace_pointer, ctypes.POINTER(_ACCESS_ALLOWED_ACE)).contents
        if ace.AceType != _ACCESS_ALLOWED_ACE_TYPE:
            print(
                f"경고: {target.name} ACE 유형이 ACCESS_ALLOWED_ACE가 아닙니다: AceType={ace.AceType}.",
                file=sys.stderr,
            )
            return False
        if ace.AceFlags & _INHERITED_ACE:
            print(
                f"경고: {target.name} ACE에 상속 플래그가 있습니다: AceFlags=0x{ace.AceFlags:02x}.",
                file=sys.stderr,
            )
            return False

        minimum_ace_size = ctypes.sizeof(_ACCESS_ALLOWED_ACE) + 8
        if ace.AceSize < minimum_ace_size:
            print(
                f"경고: {target.name} ACE 크기가 SID를 담기에 작습니다: AceSize={ace.AceSize}.",
                file=sys.stderr,
            )
            return False

        sid_address = ctypes.cast(ace_pointer, ctypes.c_void_p).value + 8
        sid_pointer = ctypes.c_void_p(sid_address)
        if not convert_sid(sid_pointer, ctypes.byref(sid_string)):
            print(
                f"경고: {target.name} ConvertSidToStringSidW 실패: GetLastError={_windows_last_error()}",
                file=sys.stderr,
            )
            return False
        actual_sid = sid_string.value or ""
        if actual_sid.upper() != user_sid.upper():
            print(
                f"경고: {target.name} ACE SID 불일치: 예상={user_sid}, 실제={actual_sid}.",
                file=sys.stderr,
            )
            return False

        mask = ace.Mask
        required_mask = _FILE_READ_DATA | _FILE_WRITE_DATA
        missing_mask = required_mask & ~mask
        unexpected_mask = mask & ~_WINDOWS_RW_ACL_MASK
        if missing_mask:
            print(
                f"경고: {target.name} ACL Mask=0x{mask:08x}에 필수 읽기/쓰기 권한이 없습니다 "
                f"(누락=0x{missing_mask:08x}).",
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
            print(
                f"경고: {target.name} ACL Mask=0x{mask:08x}에 허용되지 않은 권한이 있습니다 "
                f"(초과=0x{unexpected_mask:08x}{detail}).",
                file=sys.stderr,
            )
            return False
        return True
    except (AttributeError, OSError, TypeError, ValueError) as exc:
        print(f"경고: {target.name} Win32 DACL 재검증 실패: {exc}", file=sys.stderr)
        return False
    finally:
        if sid_string:
            try:
                if local_free(ctypes.cast(sid_string, ctypes.c_void_p)):
                    print(
                        f"경고: {target.name} SID 문자열 메모리 해제 실패: "
                        f"GetLastError={_windows_last_error()}",
                        file=sys.stderr,
                    )
            except (OSError, TypeError, ValueError) as exc:
                print(f"경고: {target.name} SID 문자열 메모리 해제 중 오류: {exc}", file=sys.stderr)
        if security_descriptor.value:
            try:
                if local_free(security_descriptor):
                    print(
                        f"경고: {target.name} 보안 설명자 메모리 해제 실패: "
                        f"GetLastError={_windows_last_error()}",
                        file=sys.stderr,
                    )
            except (OSError, TypeError, ValueError) as exc:
                print(f"경고: {target.name} 보안 설명자 메모리 해제 중 오류: {exc}", file=sys.stderr)


def protect_private_file(path: str | Path) -> bool:
    """Apply owner-only POSIX mode or a single read/write Windows ACL grant."""
    target = Path(path)
    try:
        if os.name == "nt":
            user_sid = _current_windows_sid()
            if user_sid is None:
                print(f"경고: {target.name} 현재 사용자 SID를 확인하지 못했습니다.", file=sys.stderr)
                return False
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
                    f"경고: icacls로 {target.name} 접근 권한을 제한하지 못했습니다: "
                    f"returncode={result.returncode}, stderr={result.stderr.strip()}",
                    file=sys.stderr,
                )
                return False
            return _verify_windows_file_dacl(target, user_sid)
        os.chmod(target, 0o600)
        return True
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"경고: {target.name} 권한을 제한하지 못했습니다: {exc}", file=sys.stderr)
        return False


def master_key() -> bytes:
    """Create or read the stable 32-byte master key outside the repository."""
    _ensure_layout()
    path = master_key_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
        try:
            key = os.urandom(32)
            with os.fdopen(fd, "wb") as stream:
                stream.write(key)
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                path.unlink()
            except OSError:
                pass
            raise
    except FileExistsError:
        pass
    if not created:
        try:
            key = path.read_bytes()
        except OSError as exc:
            raise C2AError("E0501", f"master.key를 읽지 못했습니다: {exc}", str(path.parent)) from exc
    if len(key) != 32:
        raise C2AError("E0501", "master.key 크기가 32바이트가 아닙니다", "키 파일을 안전한 백업에서 복구하세요")
    if not protect_private_file(path):
        if created:
            path.unlink(missing_ok=True)
        raise C2AError("E0501", "master.key 권한을 제한하지 못했습니다", "C2A_HOME의 파일 권한을 확인하세요")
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
            f"패키지 상태와 백업이 모두 손상되었습니다: {pkg}",
            "state 파일을 보존하고 수동으로 복구하세요",
        ) from exc


def save(pkg: str, st: dict[str, Any]) -> None:
    """Atomically replace only this package's state and retain its .bak."""
    _safe_pkg(pkg)
    if not isinstance(st, dict):
        raise TypeError("state 값은 JSON 객체여야 합니다")
    _ensure_layout()
    _atomic_json(_state_path(pkg), st)


def bump(pkg: str, name: str, *, version_code: int | None = None) -> int:
    """Advance one package's versionCode and store its display name."""
    st = load(pkg)
    old = st.get("versionCode", 0)
    if isinstance(old, bool) or not isinstance(old, int) or old < 0:
        raise C2AError("E0505", f"기존 versionCode 값이 올바르지 않습니다: {old!r}", "state 파일을 확인하세요")
    if version_code is None:
        next_code = old + 1
    elif isinstance(version_code, bool) or not isinstance(version_code, int) or version_code <= old:
        raise C2AError(
            "E0505",
            f"versionCode는 이전 값({old})보다 커야 합니다: {version_code!r}",
            "--version-code에 더 큰 정수를 지정하세요",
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
            raise C2AError("E0504", f"state의 keyGeneration 값이 올바르지 않습니다: {pkg}", "상태 파일의 키 세대를 확인하세요")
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
        raise C2AError("E0504", f"state의 keyGeneration 값이 올바르지 않습니다: {pkg}", "상태 파일의 키 세대를 확인하세요")
    st["keyGeneration"] = generation + 1
    st.pop("certSha256", None)
    save(pkg, st)
    key_path.unlink(missing_ok=True)
    return existed
