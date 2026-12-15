from __future__ import annotations

import base64
import io
import json

import pytest
from c2a.metadata import extract_metadata
from PIL import Image


def _png_data_uri(size: int, *, color: str = "red") -> str:
    output = io.BytesIO()
    Image.new("RGBA", (size, size), color).save(output, format="PNG")
    return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def _html_with_favicon(icon_uri: str) -> str:
    return f'<html><head><title>Title Name</title><link rel="icon" href="{icon_uri}"></head></html>'


@pytest.mark.parametrize(
    ("size", "selected", "warning"),
    [(31, False, "METADATA_ICON_REJECTED"), (32, True, "METADATA_ICON_LOW_RES"), (95, True, "METADATA_ICON_LOW_RES"), (96, True, None)],
)
def test_favicon_size_boundaries(size: int, selected: bool, warning: str | None) -> None:
    metadata = extract_metadata(_html_with_favicon(_png_data_uri(size)))

    assert (metadata.icon_bytes is not None) is selected
    assert (metadata.icon_source == "data URI favicon") is selected
    codes = {item["code"] for item in metadata.warnings}
    assert (warning in codes) if warning else not codes


def test_metadata_precedence_and_embedded_manifest_values() -> None:
    icon_uri = _png_data_uri(96, color="blue")
    manifest = {
        "name": "Manifest Name",
        "theme_color": "#112233",
        "orientation": "landscape-primary",
        "icons": [{"src": icon_uri}],
    }
    manifest_uri = "data:application/manifest+json;base64," + base64.b64encode(json.dumps(manifest).encode()).decode()
    html = (
        '<html><head><title>HTML Title</title>'
        f'<link rel="manifest" href="{manifest_uri}">'
        '<meta name="theme-color" content="#445566">'
        '<meta name="c2a-orientation" content="portrait">'
        '</head></html>'
    )

    metadata = extract_metadata(html)

    assert metadata.name_value(explicit="Explicit Name") == ("Explicit Name", "explicit option")
    assert metadata.name_value(profile_name="Locked Name") == ("Locked Name", "selected profile")
    assert metadata.name_value() == ("Manifest Name", "data URI manifest.name")
    assert metadata.name_value() == ("Manifest Name", "data URI manifest.name")
    assert metadata.title == "HTML Title"
    assert metadata.icon_source == "data URI manifest icon"
    assert metadata.icon_dimensions == (96, 96)
    assert metadata.theme_color == "#112233"
    assert metadata.theme_color_source == "data URI manifest.theme_color"
    assert metadata.orientation == "landscape"
    assert metadata.orientation_source == "data URI manifest.orientation"


def test_title_is_fallback_and_external_icon_is_never_fetched() -> None:
    metadata = extract_metadata(
        '<html><head><title>Safe &amp; Local</title><link rel="icon" href="https://example.invalid/icon.png"></head></html>'
    )

    assert metadata.name_value() == ("Safe & Local", "HTML title")
    assert metadata.icon_bytes is None
    assert metadata.icon_source is None
    assert metadata.warnings == ()


def test_broken_data_uri_icon_uses_default_with_warning() -> None:
    metadata = extract_metadata('<link rel="icon" href="data:image/png;base64,not-a-png">')

    assert metadata.icon_bytes is None
    assert metadata.icon_source is None
    assert metadata.warnings[0]["code"] == "METADATA_ICON_REJECTED"
