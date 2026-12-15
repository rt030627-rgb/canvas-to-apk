"""Local-only extraction of supported HTML data-URI metadata for P2."""

from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote_to_bytes

from PIL import Image, UnidentifiedImageError

_MAX_DATA_BYTES = 8 * 1024 * 1024
MAX_DISPLAY_NAME_LENGTH = 40
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_SUPPORTED_ICON_MIME = {"image/png", "image/x-icon", "image/vnd.microsoft.icon", "image/ico"}


@dataclass(frozen=True)
class AutoMetadata:
    title: str | None = None
    manifest_name: str | None = None
    icon_bytes: bytes | None = None
    icon_mime: str | None = None
    icon_dimensions: tuple[int, int] | None = None
    icon_source: str | None = None
    theme_color: str | None = None
    theme_color_source: str | None = None
    orientation: str | None = None
    orientation_source: str | None = None
    warnings: tuple[dict[str, str], ...] = ()

    def name_details(
        self,
        *,
        explicit: str | None = None,
        profile_name: str | None = None,
    ) -> tuple[str, str, bool, int]:
        if explicit and explicit.strip():
            value, source = explicit.strip(), "explicit option"
        elif profile_name and profile_name.strip():
            value, source = profile_name.strip(), "selected profile"
        elif self.manifest_name:
            value, source = self.manifest_name.strip(), "data URI manifest.name"
        elif self.title:
            value, source = self.title.strip(), "HTML title"
        else:
            value, source = "Canvas App", "c2a default"
        original_length = len(value)
        truncated = source in {"data URI manifest.name", "HTML title"} and original_length > MAX_DISPLAY_NAME_LENGTH
        if truncated:
            value = value[:MAX_DISPLAY_NAME_LENGTH]
        return value, source, truncated, original_length

    def name_value(self, *, explicit: str | None = None, profile_name: str | None = None) -> tuple[str, str]:
        value, source, _truncated, _original_length = self.name_details(
            explicit=explicit,
            profile_name=profile_name,
        )
        return value, source


class _MetadataParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: list[str] = []
        self.in_title = False
        self.manifests: list[str] = []
        self.icons: list[str] = []
        self.theme_colors: list[str] = []
        self.orientations: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.casefold(): value or "" for key, value in attrs}
        if tag.casefold() == "title":
            self.in_title = True
        elif tag.casefold() == "link":
            rels = set(values.get("rel", "").casefold().split())
            href = values.get("href", "").strip()
            if href.startswith("data:"):
                if "manifest" in rels:
                    self.manifests.append(href)
                elif "icon" in rels or "shortcut" in rels:
                    self.icons.append(href)
        elif tag.casefold() == "meta":
            name = values.get("name", "").casefold()
            if name == "theme-color":
                self.theme_colors.append(values.get("content", "").strip())
        if "data-orientation" in values:
            self.orientations.append(values["data-orientation"].strip())

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title.append(data)


def decode_data_uri(uri: str, *, max_bytes: int = _MAX_DATA_BYTES) -> tuple[str, bytes]:
    if not isinstance(uri, str) or not uri[:5].casefold() == "data:":
        raise ValueError("Only embedded data: URIs are supported")
    header, separator, payload = uri[5:].partition(",")
    if not separator:
        raise ValueError("Malformed data URI")
    parts = header.split(";")
    mime = (parts[0] or "text/plain").casefold()
    try:
        if any(part.casefold() == "base64" for part in parts[1:]):
            decoded = base64.b64decode(payload, validate=True)
        else:
            decoded = unquote_to_bytes(payload)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Data URI decoding failed") from exc
    if len(decoded) > max_bytes:
        raise ValueError("Data URI exceeds the metadata size limit")
    return mime, decoded


def _manifest_payload(uri: str) -> dict[str, Any] | None:
    try:
        mime, raw = decode_data_uri(uri, max_bytes=2 * 1024 * 1024)
        if mime not in {"application/manifest+json", "application/json", "text/json", "text/plain"}:
            return None
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _icon_data(uri: str, source: str) -> tuple[bytes, str, tuple[int, int]]:
    mime, raw = decode_data_uri(uri)
    if mime not in _SUPPORTED_ICON_MIME:
        raise ValueError("Unsupported favicon format")
    try:
        with Image.open(__import__("io").BytesIO(raw)) as image:
            if image.format not in {"PNG", "ICO"}:
                raise ValueError("Favicon is not PNG or ICO")
            if image.format == "ICO" and getattr(image, "ico", None) is not None:
                sizes = image.ico.sizes()
                if sizes:
                    selected = max(sizes, key=lambda size: size[0] * size[1])
                    image = image.ico.getimage(selected)
            image.load()
            dimensions = (int(image.width), int(image.height))
    except (OSError, ValueError, UnidentifiedImageError) as exc:
        raise ValueError("Favicon image cannot be decoded") from exc
    if min(dimensions) < 32:
        raise ValueError(f"Favicon is too small for automatic selection: {dimensions[0]}x{dimensions[1]}")
    return raw, mime, dimensions


def extract_metadata(raw: bytes | str) -> AutoMetadata:
    """Inspect only supplied HTML bytes. No URL resolution or network access occurs."""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    parser = _MetadataParser()
    try:
        parser.feed(text)
        parser.close()
    except (ValueError, AssertionError):
        pass
    title = "".join(parser.title).strip() or None
    manifest = next((item for item in (_manifest_payload(uri) for uri in parser.manifests) if item), None)
    manifest_name = manifest.get("name") if manifest and isinstance(manifest.get("name"), str) and manifest["name"].strip() else None
    manifest_icon_uri: str | None = None
    if manifest:
        icons = manifest.get("icons")
        if isinstance(icons, list):
            for icon in icons:
                if isinstance(icon, dict) and isinstance(icon.get("src"), str) and icon["src"].startswith("data:"):
                    manifest_icon_uri = icon["src"]
                    break
    warnings: list[dict[str, str]] = []
    icon_uri = manifest_icon_uri or next((uri for uri in parser.icons if uri.startswith("data:")), None)
    icon_source = "data URI manifest icon" if manifest_icon_uri else ("data URI favicon" if icon_uri else None)
    icon_bytes: bytes | None = None
    icon_mime: str | None = None
    icon_dimensions: tuple[int, int] | None = None
    if icon_uri:
        try:
            icon_bytes, icon_mime, icon_dimensions = _icon_data(icon_uri, icon_source or "")
            if min(icon_dimensions) < 96:
                warnings.append({
                    "code": "METADATA_ICON_LOW_RES",
                    "severity": "warn",
                    "detail": f"The embedded icon is {icon_dimensions[0]}x{icon_dimensions[1]}px; icons from 32px to 95px are used with a quality warning.",
                })
        except ValueError as exc:
            warnings.append({"code": "METADATA_ICON_REJECTED", "severity": "warn", "detail": f"Embedded icon was not selected: {exc}. The c2a default icon will be used."})
            icon_source = None
    theme_value = None
    theme_source = None
    if manifest and isinstance(manifest.get("theme_color"), str) and _COLOR_RE.fullmatch(manifest["theme_color"].strip()):
        theme_value = manifest["theme_color"].strip().upper()
        theme_source = "data URI manifest.theme_color"
    if theme_value is None:
        theme_value = next((value.upper() for value in parser.theme_colors if _COLOR_RE.fullmatch(value)), None)
        if theme_value is not None:
            theme_source = "HTML meta theme-color"
    orientation_value = manifest.get("orientation") if manifest else None
    orientation_source = "data URI manifest.orientation" if isinstance(orientation_value, str) else None
    if not isinstance(orientation_value, str):
        orientation_value = next(iter(parser.orientations), None)
        orientation_source = "HTML data-orientation" if orientation_value else None
    orientation = None
    if isinstance(orientation_value, str):
        lowered = orientation_value.casefold()
        if lowered.startswith("portrait"):
            orientation = "portrait"
        elif lowered.startswith("landscape"):
            orientation = "landscape"
    return AutoMetadata(
        title=title,
        manifest_name=manifest_name,
        icon_bytes=icon_bytes,
        icon_mime=icon_mime,
        icon_dimensions=icon_dimensions,
        icon_source=icon_source,
        theme_color=theme_value,
        theme_color_source=theme_source,
        orientation=orientation,
        orientation_source=orientation_source,
        warnings=tuple(warnings),
    )
