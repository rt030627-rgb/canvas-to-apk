from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from c2a.apk.arsc import patch_splash_color
from c2a.errors import C2AError

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "template" / "template.apk"


def test_splash_color_patch_changes_only_one_four_byte_value() -> None:
    with zipfile.ZipFile(TEMPLATE) as archive:
        original = archive.read("resources.arsc")

    result = patch_splash_color(original, "#123456")

    assert result.changed == 1
    assert result.warnings == ()
    assert len(result.data) == len(original)
    differing = [index for index, (old, new) in enumerate(zip(original, result.data)) if old != new]
    assert len(differing) == 3  # The alpha byte remains 0xff.
    value_offset = differing[0]
    assert differing == list(range(value_offset, value_offset + 3))
    assert int.from_bytes(original[value_offset : value_offset + 4], "little") == 0xFF1F2937
    assert int.from_bytes(result.data[value_offset : value_offset + 4], "little") == 0xFF123456
    assert all(value_offset <= index < value_offset + 4 for index in differing)


def test_absent_color_is_not_silently_ignored() -> None:
    with zipfile.ZipFile(TEMPLATE) as archive:
        original = archive.read("resources.arsc")

    result = patch_splash_color(original, "#123456", key_name="not_a_real_color")

    assert result.data == original
    assert result.changed == 0
    assert result.warnings == (
        {
            "code": "SPLASH_COLOR_STATIC",
            "severity": "warn",
            "detail": "Could not find color value for not_a_real_color in resources.arsc.",
        },
    )


def test_invalid_color_and_truncated_table_fail() -> None:
    with zipfile.ZipFile(TEMPLATE) as archive:
        original = archive.read("resources.arsc")
    with pytest.raises(ValueError):
        patch_splash_color(original, "red")
    with pytest.raises(C2AError) as error:
        patch_splash_color(original[:40], "#123456")
    assert error.value.code == "E0406"
