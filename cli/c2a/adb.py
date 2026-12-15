"""Minimal, USB-only Android Debug Bridge discovery and installation flow."""
from __future__ import annotations

import os
import platform
import re
import subprocess
import urllib.parse
from dataclasses import replace
from pathlib import Path
from typing import Any

from .errors import C2AError
from .keys.hkdf import validate_package
from .paths import managed_tools_root
from .state import load as load_state

PLATFORM_TOOLS_VERSION = "37.0.3"
PLATFORM_TOOLS_RELEASES_URL = "https://developer.android.com/tools/releases/platform-tools"
PLATFORM_TOOLS_REPOSITORY_URL = "https://dl.google.com/android/repository/repository2-2.xml"
ANDROID_SDK_TERMS_URL = "https://developer.android.com/studio/terms"
ADOPTIUM_FAQ_URL = "https://adoptium.net/docs/faq"
TEMURIN_LICENSE = "GNU General Public License, version 2 with the Classpath Exception"
MAX_ANDROID_VERSION_CODE = 2_100_000_000
ADB_TIMEOUT_SECONDS = 30
MAX_ADB_OUTPUT_CHARS = 4096

_PLATFORM_TOOLS_ARCHIVES = {
    "linux": (
        "https://dl.google.com/android/repository/platform-tools_r37.0.3-linux.zip",
        9_571_024,
        "e1579b288a7ae4e9bc28dedec6a154d78b3c04ed",
    ),
    "darwin": (
        "https://dl.google.com/android/repository/platform-tools_r37.0.3-darwin.zip",
        16_597_626,
        "d48920e2650321710b4d15d3acd9e277d59cd55b",
    ),
    "win32": (
        "https://dl.google.com/android/repository/platform-tools_r37.0.3-win.zip",
        8_188_601,
        "7fea85bc18d0480bc81d3603952d666f49496e5a",
    ),
}
_SERIAL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_WIRELESS_SERIAL_RE = re.compile(
    r"^(?:adb-.+_adb-tls-(?:connect|pairing)\._tcp|"
    r"(?:\d{1,3}\.){3}\d{1,3}:\d{1,5}|"
    r"\[[0-9A-Fa-f:.]+\]:\d{1,5}|emulator-\d+)$",
    re.IGNORECASE,
)
_VERSION_RE = re.compile(r"\bversionCode=(\d+)\b")


def platform_tools_asset(system: str | None = None) -> dict[str, Any]:
    selected = (system or sys_platform()).lower()
    if selected not in _PLATFORM_TOOLS_ARCHIVES:
        raise C2AError("E0601", f"Managed Platform-Tools are unavailable for {selected}.", "Use a system-installed Android SDK Platform-Tools on this operating system.")
    url, size, sha1 = _PLATFORM_TOOLS_ARCHIVES[selected]
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "dl.google.com":
        raise C2AError("E0601", "The Platform-Tools URL is not on the official host.", PLATFORM_TOOLS_REPOSITORY_URL)
    return {
        "version": PLATFORM_TOOLS_VERSION,
        "url": url,
        "host": parsed.hostname,
        "bytes": size,
        "checksumAlgorithm": "SHA-1",
        "checksum": sha1,
        "releaseNotes": PLATFORM_TOOLS_RELEASES_URL,
        "repositoryMetadata": PLATFORM_TOOLS_REPOSITORY_URL,
        "license": "Android SDK Platform-Tools terms",
        "licenseUrl": ANDROID_SDK_TERMS_URL,
    }


def sys_platform() -> str:
    value = platform.system().lower()
    return {"windows": "win32", "darwin": "darwin", "linux": "linux"}.get(value, value)


def _native_name(system: str | None = None) -> str:
    selected = (system or sys_platform()).lower()
    return "adb.exe" if selected == "win32" else "adb"


def _sdk_roots() -> list[Path]:
    roots: list[Path] = []
    for variable in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = os.environ.get(variable)
        if value:
            root = Path(value).expanduser()
            if root not in roots:
                roots.append(root)
    return roots


def system_adb_candidates(*, system: str | None = None, path_value: str | None = None, cwd: Path | None = None) -> list[Path]:
    selected = (system or sys_platform()).lower()
    native = _native_name(selected)
    current = (cwd or Path.cwd()).resolve()
    candidates: list[Path] = []
    for root in _sdk_roots():
        candidates.append(root / "platform-tools" / native)
    for entry in (os.environ.get("PATH", "") if path_value is None else path_value).split(os.pathsep):
        if not entry:
            continue
        directory = Path(entry).expanduser()
        if not directory.is_absolute():
            continue
        try:
            resolved_directory = directory.resolve(strict=True)
        except OSError:
            continue
        if resolved_directory == current:
            continue
        candidates.append(resolved_directory / native)
    result: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved in seen or not resolved.is_file():
            continue
        if selected != "win32" and not os.access(resolved, os.X_OK):
            continue
        seen.add(resolved)
        result.append(resolved)
    return result


def managed_adb_path(*, system: str | None = None) -> Path:
    return managed_tools_root() / "platform-tools" / PLATFORM_TOOLS_VERSION / _native_name(system)


def find_adb(*, include_managed: bool = True) -> Path:
    system = system_adb_candidates()
    if system:
        return system[0]
    if include_managed:
        candidate = managed_adb_path()
        if candidate.is_file():
            resolved = candidate.resolve(strict=True)
            if os.name == "nt" or os.access(resolved, os.X_OK):
                return resolved
    raise C2AError("E0602", "Android Debug Bridge (ADB) is not available.", "Use the system ADB or explicitly install the official managed Platform-Tools 37.0.3.")


def _run(
    argv: list[str], *, timeout: int = ADB_TIMEOUT_SECONDS,
    max_output_chars: int | None = MAX_ADB_OUTPUT_CHARS,
) -> tuple[int, str, str]:
    try:
        result = subprocess.run(
            argv,
            check=False,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise C2AError("E0603", f"ADB command could not be completed: {type(exc).__name__}.", "Check ADB installation and USB debugging, then run `adb devices -l` manually.") from exc
    if max_output_chars is None:
        return result.returncode, result.stdout, result.stderr
    return result.returncode, result.stdout[-max_output_chars:], result.stderr[-max_output_chars:]


def _server_error(text: str) -> bool:
    folded = text.casefold()
    return any(token in folded for token in (
        "no permissions", "permission denied", "cannot connect to daemon", "failed to start daemon",
        "cannot bind", "adb server is out of date", "failed to get feature set", "protocol fault",
    ))


def parse_devices(output: str) -> list[dict[str, str]]:
    devices: list[dict[str, str]] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("List of devices", "* daemon")):
            continue
        fields = line.split()
        if len(fields) < 2:
            continue
        serial, status = fields[0], fields[1]
        if _WIRELESS_SERIAL_RE.fullmatch(serial) or not _SERIAL_RE.fullmatch(serial):
            continue
        attributes: dict[str, str] = {}
        for field in fields[2:]:
            key, sep, value = field.partition(":")
            if sep:
                attributes[key] = value
        devices.append({
            "serial": serial,
            "status": status,
            "model": attributes.get("model", ""),
            "product": attributes.get("product", ""),
            "usb": attributes.get("usb", ""),
            "transport": attributes.get("transport_id", ""),
        })
    return devices


def list_devices() -> dict[str, Any]:
    adb = find_adb()
    code, stdout, stderr = _run([str(adb), "devices", "-l"])
    combined = f"{stdout}\n{stderr}".strip()
    if _server_error(combined) or (code != 0 and not parse_devices(stdout)):
        raise C2AError("E0604", "ADB device discovery failed due to a permission or server error.", "Check USB debugging and run `adb devices -l` manually; no device logs were collected.")
    devices = parse_devices(stdout)
    return {"adbPath": str(adb.resolve()), "devices": devices}


def validate_serial(serial: str) -> str:
    if (
        not isinstance(serial, str)
        or _WIRELESS_SERIAL_RE.fullmatch(serial)
        or not _SERIAL_RE.fullmatch(serial)
    ):
        raise C2AError("E0605", "The ADB serial is invalid or wireless ADB is not supported.", "Select one USB device serial shown by `adb devices -l`.")
    return serial


def select_device(serial: str) -> dict[str, str]:
    safe_serial = validate_serial(serial)
    devices = list_devices()["devices"]
    matching = next((item for item in devices if item["serial"] == safe_serial), None)
    if matching is None:
        raise C2AError("E0605", "The selected ADB serial is not attached as a USB device.", "Refresh the device list and select a connected USB device.")
    if matching["status"] == "unauthorized":
        raise C2AError("E0606", "The Android device is unauthorized.", "Unlock the phone and approve the USB debugging RSA prompt, then refresh devices.")
    if matching["status"] == "offline":
        raise C2AError("E0607", "The Android device is offline.", "Reconnect USB, then run `adb devices -l` manually.")
    if matching["status"] != "device":
        raise C2AError("E0604", f"The Android device is not ready: {matching['status']}.", "Check USB debugging and run `adb devices -l` manually.")
    return matching


def installed_version_code(serial: str, package: str) -> int | None:
    safe_serial = validate_serial(serial)
    safe_package = validate_package(package)
    adb = find_adb()
    code, stdout, stderr = _run(
        [str(adb), "-s", safe_serial, "shell", "dumpsys", "package", safe_package],
        max_output_chars=None,
    )
    text = f"{stdout}\n{stderr}".strip()
    folded = text.casefold()
    if any(token in folded for token in ("unable to find package", "package was not found", "can't find package", "unknown package")):
        return None
    match = _VERSION_RE.search(text)
    if code != 0 or match is None:
        raise C2AError("E0608", "The installed package versionCode could not be read with confidence.", "Check the package on the selected device and run `adb -s SERIAL shell dumpsys package PACKAGE` manually.")
    value = int(match.group(1))
    if value < 0 or value > MAX_ANDROID_VERSION_CODE:
        raise C2AError("E0608", f"The installed package versionCode is outside the supported range: {value}.", "Verify the package with `adb shell dumpsys package PACKAGE` before building or installing.")
    return value


def plan_build(options: Any, serial: str, *, allow_downgrade: bool = False) -> dict[str, Any]:
    """Read-only preflight; build options must already identify the selected app input."""
    if options.dry_run:
        raise C2AError("E0609", "Device installation cannot be combined with --dry-run.", "Use a normal build command to install on a device.")
    if allow_downgrade and options.version_code is None:
        raise C2AError("E0609", "ADB downgrade mode requires an explicit versionCode.", "Specify --version-code and confirm the downgrade interactively.")
    from . import build as build_module

    preview_options = replace(options, dry_run=True, write_sidecar=False)
    prepared, _metadata, _notices, _sidecar = build_module._prepare_build_options(preview_options)
    package = validate_package(prepared.package or "")
    device = select_device(serial)
    device_code = installed_version_code(serial, package)
    previous = load_state(package)
    local_next = build_module._version_code(previous, None)
    requested = options.version_code
    if requested is None:
        chosen = max(local_next, (device_code + 1) if device_code is not None else local_next)
        if chosen > MAX_ANDROID_VERSION_CODE:
            raise C2AError("E0609", f"The next versionCode would exceed Android's limit: {chosen}.", "Choose a new package or review the local and installed versionCode values.")
        source = "max(local next versionCode, device versionCode + 1)" if device_code is not None and chosen != local_next else "local next versionCode"
        downgrade = False
    else:
        if isinstance(requested, bool) or not isinstance(requested, int):
            raise C2AError("E0609", "The requested versionCode is invalid.", "Specify a positive integer for --version-code.")
        downgrade = device_code is not None and requested <= device_code
        chosen = build_module._version_code(previous, requested, allow_downgrade=downgrade)
        if chosen > MAX_ANDROID_VERSION_CODE:
            raise C2AError("E0609", f"The requested versionCode exceeds Android's limit: {chosen}.", "Choose a value from 1 to 2100000000.")
        source = "explicit versionCode"
    return {
        "serial": serial,
        "model": device.get("model", ""),
        "package": package,
        "deviceVersionCode": device_code,
        "localNextVersionCode": local_next,
        "versionCode": chosen,
        "versionCodeSource": source,
        "requiresDowngrade": downgrade,
        "allowDowngrade": bool(allow_downgrade and downgrade),
        "packageSalt": (
            (prepared.resolved_metadata or {}).get("packageSalt")
            if options.fresh_package
            else options.package_salt
        ),
        "createdAt": __import__("time").time(),
    }


def _install_error(text: str) -> C2AError:
    folded = text.upper()
    if "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in folded or "UPDATE_INCOMPATIBLE" in folded:
        return C2AError(
            "E0610",
            "The same package is already installed with a different signing key; it cannot be updated.",
            "Keep existing data by building with the original signing key. Removing the existing app may delete its data.",
        )
    if "VERSION_DOWNGRADE" in folded:
        return C2AError("E0611", "The APK versionCode is not newer than the installed version.", "Use a higher versionCode, or explicitly confirm --allow-downgrade for this install.")
    if "INSTALL_FAILED_INSUFFICIENT_STORAGE" in folded:
        return C2AError("E0612", "The device does not have enough storage to install the APK.", "Free device storage and retry the install.")
    if "INSTALL_FAILED_USER_RESTRICTED" in folded:
        return C2AError("E0613", "The device blocked installation by user or policy settings.", "Unlock the phone and review its installation/security prompts.")
    if "INSTALL_FAILED_INVALID_APK" in folded or "PARSE_FAILED" in folded:
        return C2AError("E0614", "Android rejected the APK as invalid.", "Verify the APK file and its package metadata.")
    return C2AError("E0615", "ADB could not install the APK.", "Check USB debugging and run `adb -s SERIAL install -r APK` manually; no app data was removed.")


def install_apk(serial: str, package: str, apk_path: str | Path, *, allow_downgrade: bool = False) -> dict[str, Any]:
    safe_serial = validate_serial(serial)
    safe_package = validate_package(package)
    device = select_device(safe_serial)
    path = Path(apk_path).expanduser().resolve(strict=True)
    if not path.is_file():
        raise C2AError("E0616", "The APK path does not identify a file.", "Select the absolute path of a verified APK.")
    adb = find_adb().resolve(strict=True)
    args = [str(adb), "-s", safe_serial, "install", "-r"]
    if allow_downgrade:
        args.append("-d")
    args.append(str(path))
    code, stdout, stderr = _run(args, timeout=180)
    output = f"{stdout}\n{stderr}".strip()
    if code != 0 or "success" not in output.casefold():
        raise _install_error(output)
    return {"status": "installed", "serial": safe_serial, "model": device.get("model", ""), "package": safe_package}


def launch_app(serial: str, package: str) -> dict[str, Any]:
    safe_serial = validate_serial(serial)
    safe_package = validate_package(package)
    device = select_device(safe_serial)
    adb = find_adb().resolve(strict=True)
    code, stdout, stderr = _run([
        str(adb), "-s", safe_serial, "shell", "monkey", "-p", safe_package,
        "-c", "android.intent.category.LAUNCHER", "1",
    ])
    output = f"{stdout}\n{stderr}".strip()
    if code != 0 or "no activities found" in output.casefold() or "error" in output.casefold():
        raise C2AError("E0617", "ADB could not launch the app.", "Confirm that the APK installed successfully and that the package has a launcher activity.")
    return {"status": "launched", "serial": safe_serial, "model": device.get("model", ""), "package": safe_package}


def build_and_install(options: Any, plan: dict[str, Any], *, run_after_install: bool = False, on_step=None):
    """Revalidate a confirmed device plan, build at its chosen version, then install/run."""
    from . import build as build_module

    age = __import__("time").time() - float(plan.get("createdAt", 0))
    if age < 0 or age > 300:
        raise C2AError("E0618", "The device build plan has expired.", "Refresh the device and confirm the build/install plan again.")
    device = select_device(str(plan.get("serial", "")))
    if device.get("model", "") != plan.get("model", ""):
        raise C2AError("E0618", "The selected device changed after confirmation.", "Refresh the device list and confirm the plan again.")
    current_code = installed_version_code(str(plan["serial"]), str(plan["package"]))
    if current_code != plan.get("deviceVersionCode"):
        raise C2AError("E0618", "The installed version changed after confirmation.", "Refresh the device and confirm the updated versionCode plan.")
    selected_code = int(plan["versionCode"])
    if plan.get("requiresDowngrade") and not plan.get("allowDowngrade"):
        raise C2AError("E0619", "VERSION_DOWNGRADE", "Confirm the explicit downgrade option before starting this build/install.")
    if plan.get("requiresDowngrade") and plan.get("allowDowngrade") and plan.get("confirmed") is not True:
        raise C2AError("E0619", "The version downgrade was not explicitly confirmed.", "Confirm the exact device, package, and versionCode before starting the install.")
    if bool(plan.get("allowDowngrade")) and (options.version_code is None or not plan.get("requiresDowngrade")):
        raise C2AError("E0619", "ADB downgrade mode is not valid for this build plan.", "Use downgrade mode only with an explicitly entered lower or equal versionCode.")
    build_options = replace(
        options,
        version_code=selected_code,
        package_salt=plan.get("packageSalt") or options.package_salt,
        allow_version_downgrade=bool(
            plan.get("requiresDowngrade")
            and plan.get("allowDowngrade")
            and plan.get("confirmed") is True
        ),
    )
    result = build_module.build_apk(build_options, on_step=on_step)
    if result.package != plan.get("package") or result.version_code != selected_code or result.apk_path is None:
        raise C2AError("E0618", "The built APK does not match the confirmed device plan.", "Review the report and create a fresh plan before installing.")
    install_device_code = installed_version_code(str(plan["serial"]), str(plan["package"]))
    if install_device_code != plan.get("deviceVersionCode"):
        raise C2AError("E0618", "The installed version changed during the build.", "Refresh the device and confirm the updated versionCode plan before installing.")
    install = install_apk(
        str(plan["serial"]), result.package, result.apk_path,
        allow_downgrade=bool(plan.get("allowDowngrade")),
    )
    device_report: dict[str, Any] = {
        "adbPath": str(find_adb().resolve()),
        "serial": plan["serial"],
        "model": plan.get("model", ""),
        "installedVersionCodeBeforeBuild": plan.get("deviceVersionCode"),
        "versionCodeCalculation": {
            "localNext": plan.get("localNextVersionCode"),
            "deviceNext": (plan["deviceVersionCode"] + 1) if plan.get("deviceVersionCode") is not None else None,
            "chosen": selected_code,
            "source": plan.get("versionCodeSource"),
        },
        "install": install,
    }
    if run_after_install:
        device_report["launch"] = launch_app(str(plan["serial"]), result.package)
    result.report["device"] = device_report
    build_module._write_report(result.report_path, result.report)
    return result


def status() -> dict[str, Any]:
    try:
        adb = find_adb()
    except C2AError as exc:
        return {"available": False, "error": exc.code, "managedAvailable": managed_adb_path().is_file(), "devices": []}
    root = managed_tools_root().resolve()
    source = "managed" if adb.resolve().is_relative_to(root) else "system"
    result: dict[str, Any] = {"available": True, "path": str(adb.resolve()), "source": source, "devices": []}
    try:
        result["devices"] = list_devices()["devices"]
    except C2AError as exc:
        result["discoveryError"] = exc.code
    return result
