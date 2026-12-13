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
    theme: dict[str, Any] | None = None,
    build_id: str = "b_preview",
    built_at: str | None = None,
    channel: str = "local",
) -> dict[str, Any]:
    config: dict[str, Any] = {
        "schema": 1,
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
        "channel": channel,
        "builtAt": built_at or datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    encoded = config_bytes(config)
    if len(encoded) > 4096:
        raise ValueError("c2a_config.json이 4KB를 초과했습니다")
    return config


def config_bytes(config: dict[str, Any]) -> bytes:
    return json.dumps(config, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
