"""Runtime asset generation for the c2a Android shell."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

DEFAULT_PACKAGE = "app.c2a.k3f9x2m8q1"


def build_config(
    *,
    name: str = "",
    package: str = DEFAULT_PACKAGE,
    version_code: int = 1,
    orientation: str = "portrait",
    safe: str = "pad",
    zoom: str = "free",
    dark: str = "auto",
    selectable: str = "auto",
    keep_screen_on: bool = False,
    media_autoplay: bool = False,
    virtual_dpad: bool = False,
    theme: dict[str, Any] | None = None,
    build_id: str = "b_preview",
    built_at: str | None = None,
    channel: str = "local",
) -> dict[str, Any]:
    config: dict[str, Any] = {
        "schema": 2,
        "buildId": build_id,
        "name": name,
        "package": package,
        "versionCode": int(version_code),
        "theme": theme or {"color": "#FFFFFF", "scheme": "light", "source": "default"},
        "safe": safe,
        "orientation": orientation,
        "zoom": zoom,
        "dark": dark,
        "selectable": selectable,
        "keepScreenOn": keep_screen_on,
        "mediaAutoplay": media_autoplay,
        "virtualDpad": virtual_dpad,
        "channel": channel,
        "builtAt": built_at or datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    encoded = config_bytes(config)
    if len(encoded) > 4096:
        raise ValueError("c2a_config.json exceeds 4KB.")
    return config


def config_bytes(config: dict[str, Any]) -> bytes:
    return json.dumps(config, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
