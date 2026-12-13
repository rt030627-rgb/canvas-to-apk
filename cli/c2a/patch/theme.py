"""Theme color extraction and normalization for shell configuration."""

from __future__ import annotations

import colorsys
import math
import re
from typing import Any

from PIL import ImageColor

from .html import scan_html

_COLOR_RE = re.compile(r"#[0-9a-f]{3,8}\b|rgba?\([^)]*\)|hsla?\([^)]*\)|oklch\([^)]*\)|[a-z]+", re.IGNORECASE)
_DECL_RE = re.compile(r"(?:^|;)\s*(?:background|background-color)\s*:\s*([^;]+)", re.IGNORECASE)


def _clip(value: float) -> float:
    return min(1.0, max(0.0, value))


def _linear_to_srgb(value: float) -> float:
    value = _clip(value)
    return 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055


def _oklch_to_rgb(value: str) -> tuple[int, int, int] | None:
    match = re.fullmatch(
        r"oklch\(\s*(?P<l>[\d.]+)(?P<lpct>%)?\s+(?P<c>[\d.]+)\s+(?P<h>[\d.]+)(?:deg)?(?:\s*/\s*[\d.]+%?)?\s*\)",
        value,
        re.IGNORECASE,
    )
    if not match:
        return None
    lightness = float(match.group("l"))
    if match.group("lpct") or lightness > 1:
        lightness /= 100
    chroma = float(match.group("c"))
    hue = math.radians(float(match.group("h")))
    a = chroma * math.cos(hue)
    b = chroma * math.sin(hue)
    l_ = lightness + 0.3963377774 * a + 0.2158037573 * b
    m_ = lightness - 0.1055613458 * a - 0.0638541728 * b
    s_ = lightness - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    linear = (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )
    return tuple(round(_linear_to_srgb(channel) * 255) for channel in linear)


def _numeric_channel(value: str) -> float:
    value = value.strip()
    if value.endswith("%"):
        return _clip(float(value[:-1]) / 100) * 255
    return _clip(float(value) / 255) * 255


def _function_parts(value: str) -> tuple[str, list[str]] | None:
    match = re.fullmatch(r"\s*(rgba?|hsla?)\((.*)\)\s*", value, re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    content = match.group(2).strip()
    if "," in content:
        parts = [part.strip() for part in content.split(",")]
    else:
        content = content.replace("/", " ")
        parts = content.split()
    return match.group(1).lower(), parts


def _functional_color(value: str) -> tuple[int, int, int] | None:
    parsed = _function_parts(value)
    if parsed is None:
        return None
    kind, parts = parsed
    if kind.startswith("rgb") and len(parts) in {3, 4}:
        channels = [_numeric_channel(part) for part in parts[:3]]
        return tuple(round(channel) for channel in channels)
    if kind.startswith("hsl") and len(parts) in {3, 4}:
        hue = parts[0].lower().removesuffix("deg")
        hue_value = float(hue)
        hue_fraction = (hue_value % 360) / 360
        saturation = float(parts[1].removesuffix("%")) / 100
        lightness = float(parts[2].removesuffix("%")) / 100
        red, green, blue = colorsys.hls_to_rgb(hue_fraction, _clip(lightness), _clip(saturation))
        return tuple(round(channel * 255) for channel in (red, green, blue))
    return None


def normalize_color(value: str) -> str | None:
    """Normalize common CSS color syntaxes to #RRGGBB."""
    value = value.strip()
    if not value:
        return None
    if value.lower().startswith("oklch("):
        rgb = _oklch_to_rgb(value)
        return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}" if rgb is not None else None
    if value.lower().startswith(("rgb(", "rgba(", "hsl(", "hsla(")):
        rgb = _functional_color(value)
        if rgb is not None:
            return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
    try:
        red, green, blue, _alpha = ImageColor.getcolor(value, "RGBA")
    except (ValueError, TypeError):
        return None
    return f"#{red:02X}{green:02X}{blue:02X}"


def _find_background(style: str) -> str | None:
    match = _DECL_RE.search(style)
    if not match:
        return None
    candidates = _COLOR_RE.findall(match.group(1).strip())
    for candidate in candidates:
        if candidate.lower() in {"transparent", "none", "inherit", "initial", "unset", "currentcolor"}:
            continue
        color = normalize_color(candidate)
        if color:
            return color
    return None


def _luminance(color: str) -> float:
    rgb = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4 for channel in rgb]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def extract_theme(source: str, *, override: str | None = None) -> dict[str, Any]:
    """Extract the first declared theme color, then body background, then default."""
    if override:
        color = normalize_color(override)
        if color is not None:
            return {"color": color, "scheme": "dark" if _luminance(color) < 0.5 else "light", "source": "cli"}
    document = scan_html(source)
    for node in document.by_tag("meta"):
        if (node.attrs.get("name") or "").strip().lower() == "theme-color":
            color = normalize_color(node.attrs.get("content") or "")
            if color:
                return {"color": color, "scheme": "dark" if _luminance(color) < 0.5 else "light", "source": "meta[name=theme-color]"}
    for node in document.by_tag("body"):
        color = _find_background(node.attrs.get("style") or "")
        if color:
            return {"color": color, "scheme": "dark" if _luminance(color) < 0.5 else "light", "source": "body background"}
    for node in document.by_tag("style"):
        text = source[node.content_start:node.content_end(len(source))]
        for match in re.finditer(r"(?:^|})\s*body\s*\{([^}]*)\}", text, re.IGNORECASE | re.DOTALL):
            color = _find_background(match.group(1))
            if color:
                return {"color": color, "scheme": "dark" if _luminance(color) < 0.5 else "light", "source": "body background"}
    return {"color": "#FFFFFF", "scheme": "light", "source": "default"}
