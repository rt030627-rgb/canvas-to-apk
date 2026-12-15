"""Installation-guide metadata and original illustration assets."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..apk.metadata import read_apk_metadata
from ..paths import template_apk

STATIC_DIR = Path(__file__).resolve().parent / "static"
GUIDE_IMAGE_DIR = STATIC_DIR / "guide"
GUIDE_IMAGES = {
    "install-source-setting.svg": GUIDE_IMAGE_DIR / "install-source-setting.svg",
    "install-source-setting-ko.svg": GUIDE_IMAGE_DIR / "install-source-setting-ko.svg",
    "install-confirmation-play-protect.svg": GUIDE_IMAGE_DIR / "install-confirmation-play-protect.svg",
    "install-confirmation-play-protect-ko.svg": GUIDE_IMAGE_DIR / "install-confirmation-play-protect-ko.svg",
}


def template_apk_metadata() -> dict[str, Any]:
    """Read the actual template APK metadata used as the initial guide baseline."""
    return read_apk_metadata(template_apk())


def image_path(filename: str) -> Path | None:
    """Return an allow-listed guide illustration path; never resolve arbitrary paths."""
    path = GUIDE_IMAGES.get(filename)
    return path if path is not None and path.is_file() else None


def guide_payload(
    *,
    bind_host: str,
    port: int,
    preview_port: int = 8788,
    apk_metadata: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build safe guide data without exposing a LAN UI URL or its session token."""
    return {
        "apk": apk_metadata,
        "permissionsSource": "aapt2 dump badging",
        "connection": {
            "bindHost": bind_host.strip().lower(),
            "port": port,
            "previewPort": preview_port,
            "lanEnabled": False,
            "addresses": [],
            "urls": [],
        },
    }
