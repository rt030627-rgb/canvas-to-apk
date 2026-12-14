from __future__ import annotations

import io

import pytest
from c2a.errors import C2AError
from c2a.icon import emoji_font
from c2a.icon.render import (
    ADAPTIVE_SIZES,
    DENSITIES,
    LEGACY_SIZES,
    _preview_mask,
    render_icon_set,
    write_icon_set,
)
from PIL import Image, ImageChops


def _open_icon(icon_set, density: str, filename: str) -> Image.Image:
    return Image.open(io.BytesIO(icon_set.files[f"mipmap-{density}/{filename}"])).copy()


def _assert_15_exact_sizes(icon_set) -> None:
    assert len(icon_set.files) == 15
    for density, adaptive, legacy in zip(DENSITIES, ADAPTIVE_SIZES, LEGACY_SIZES, strict=True):
        foreground = _open_icon(icon_set, density, "ic_launcher_foreground.png")
        background = _open_icon(icon_set, density, "ic_launcher_background.png")
        old_icon = _open_icon(icon_set, density, "ic_launcher.png")
        assert foreground.size == (adaptive, adaptive)
        assert foreground.mode == "RGBA"
        assert background.size == (adaptive, adaptive)
        assert background.mode == "RGB"
        assert old_icon.size == (legacy, legacy)
        assert old_icon.mode == "RGBA"


def test_png_emoji_and_glyph_each_generate_all_fifteen_resources(tmp_path, monkeypatch):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "home"))
    photo = Image.new("RGBA", (1024, 1024), (230, 30, 40, 255))

    sources = (
        render_icon_set(icon=photo),
        render_icon_set(emoji="🧪"),
        render_icon_set(glyph="한"),
    )
    for icon_set in sources:
        _assert_15_exact_sizes(icon_set)
    assert sources[0].source == "png"
    assert sources[0].fit == "fullbleed"
    assert sources[1].source == "emoji"
    assert sources[1].fit == "safe"
    assert sources[2].source == "glyph"
    assert sources[2].fit == "safe"


def test_glyph_pixels_stay_within_the_central_66_7_percent(tmp_path, monkeypatch):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "home"))
    icon_set = render_icon_set(glyph="한")
    foreground = _open_icon(icon_set, "xxxhdpi", "ic_launcher_foreground.png")
    bounds = foreground.getchannel("A").getbbox()
    assert bounds is not None
    safe_min = round(432 * 1 / 6) - 1
    safe_max = round(432 * 5 / 6) + 1
    assert safe_min <= bounds[0] <= bounds[2] <= safe_max
    assert safe_min <= bounds[1] <= bounds[3] <= safe_max


def test_photo_defaults_fullbleed_and_safe_fit_uses_center_66_7_percent(tmp_path, monkeypatch):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "home"))
    photo = Image.new("RGBA", (1024, 512), (10, 180, 230, 255))
    fullbleed = render_icon_set(icon=photo)
    safe = render_icon_set(icon=photo, fit="safe")
    full_bounds = _open_icon(fullbleed, "xxxhdpi", "ic_launcher_foreground.png").getchannel("A").getbbox()
    safe_bounds = _open_icon(safe, "xxxhdpi", "ic_launcher_foreground.png").getchannel("A").getbbox()
    assert full_bounds == (0, 0, 432, 432)
    assert safe_bounds is not None
    assert safe_bounds[0] >= 71 and safe_bounds[1] >= 71
    assert safe_bounds[2] <= 361 and safe_bounds[3] <= 361
    assert any(item.code == "ICON_FULLBLEED_CROP_RISK" for item in fullbleed.warnings)


def test_contain_preserves_source_aspect_with_transparent_padding(tmp_path, monkeypatch):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "home"))
    photo = Image.new("RGBA", (1024, 512), (10, 180, 230, 255))
    contained = render_icon_set(icon=photo, fit="contain")
    bounds = _open_icon(contained, "xxxhdpi", "ic_launcher_foreground.png").getchannel("A").getbbox()
    assert bounds is not None
    assert bounds[2] - bounds[0] > bounds[3] - bounds[1]
    assert bounds[0] >= 71 and bounds[1] >= 71
    assert bounds[2] <= 361 and bounds[3] <= 361


def test_very_tall_png_is_bounded_for_all_fits(tmp_path, monkeypatch):
    """A 1x3000 upload must downsample without an extreme intermediate allocation."""
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "home"))
    source = tmp_path / "one-by-three-thousand.png"
    Image.new("RGBA", (1, 3000), (10, 180, 230, 255)).save(source)

    for fit in ("safe", "fullbleed", "contain"):
        result = render_icon_set(icon=source, fit=fit)
        _assert_15_exact_sizes(result)


def test_png_over_25_megapixels_fails_as_e0301_without_rendering(tmp_path):
    source = tmp_path / "over-limit.png"
    # A highly compressible valid PNG keeps the fixture small while exercising
    # Pillow's dimension guard after decode and the public E0301 boundary.
    Image.new("RGBA", (1, 25_000_001), (0, 0, 0, 0)).save(source, optimize=True)
    with pytest.raises(C2AError) as raised:
        render_icon_set(icon=source, fit="contain")
    assert raised.value.code == "E0301"


def test_legacy_icons_have_transparent_rounded_corners_and_opaque_backgrounds(tmp_path, monkeypatch):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "home"))
    icon_set = render_icon_set(glyph="A", bg="#123456")
    for density in DENSITIES:
        legacy = _open_icon(icon_set, density, "ic_launcher.png")
        adaptive_background = _open_icon(icon_set, density, "ic_launcher_background.png")
        assert legacy.getpixel((0, 0))[3] == 0
        assert legacy.getpixel((legacy.width // 2, legacy.height // 2))[3] == 255
        assert adaptive_background.mode == "RGB"
        assert adaptive_background.getpixel((0, 0)) == (0x12, 0x34, 0x56)
        assert len(adaptive_background.getcolors(maxcolors=2) or []) == 1


def test_preview_is_a_three_mask_triptych_and_resource_writer_uses_density_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "home"))
    preview_path = tmp_path / "preview" / "icon.png"
    icon_set = render_icon_set(glyph="한", preview_path=preview_path)
    preview = Image.open(preview_path)
    assert preview.size == (3 * 432 + 4 * 24, 432 + 56)
    assert preview.mode == "RGB"
    foreground = _open_icon(icon_set, "xxxhdpi", "ic_launcher_foreground.png")
    circle = _preview_mask("circle", 432)
    assert ImageChops.multiply(foreground.getchannel("A"), ImageChops.invert(circle)).getbbox() is None

    output = tmp_path / "res"
    written = write_icon_set(icon_set, output)
    assert len(written) == 15
    assert all(path.is_file() for path in written)
    assert {path.parent.name for path in written} == {f"mipmap-{density}" for density in DENSITIES}


def test_same_source_and_options_produce_identical_png_bytes(tmp_path, monkeypatch):
    photo = Image.new("RGBA", (1024, 1024), (1, 2, 3, 255))
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "cache-a"))
    first = render_icon_set(icon=photo, bg="#ABCDEF")
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "cache-b"))
    second = render_icon_set(icon=photo, bg="#ABCDEF")
    assert first.cache_key == second.cache_key
    assert first.files == second.files


def test_missing_emoji_font_raises_e0302(monkeypatch, tmp_path):
    monkeypatch.setattr(emoji_font, "resource", lambda *parts: tmp_path / "absent.ttf")
    with pytest.raises(C2AError) as raised:
        emoji_font.render_emoji("🧪", 128)
    assert raised.value.code == "E0302"
    assert "NotoColorEmoji.ttf" in raised.value.msg


def test_unrenderable_emoji_raises_e0303(monkeypatch):
    monkeypatch.setattr(emoji_font.ImageFont, "truetype", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("fake strike error")))
    with pytest.raises(C2AError) as raised:
        emoji_font.render_emoji("🧪", 128)
    assert raised.value.code == "E0303"
    assert "--glyph" in raised.value.hint


def test_unreadable_uploaded_image_raises_e0301(tmp_path):
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"not a png")
    with pytest.raises(C2AError) as raised:
        render_icon_set(icon=broken)
    assert raised.value.code == "E0301"


def test_emoji_grapheme_clusters_accept_zwj_and_flags_reject_more_than_two(tmp_path, monkeypatch):
    from c2a.icon.render import _grapheme_count

    monkeypatch.setenv("C2A_HOME", str(tmp_path / "home"))
    assert _grapheme_count("👨\u200d👩\u200d👧\u200d👦") == 1
    assert _grapheme_count("🇰🇷") == 1
    assert _grapheme_count("🧪📱") == 2
    with pytest.raises(ValueError, match="1–2 grapheme"):
        render_icon_set(emoji="😀😀😀")


def test_low_resolution_photo_reports_icon_upscaled_info(tmp_path, monkeypatch):
    monkeypatch.setenv("C2A_HOME", str(tmp_path / "home"))
    result = render_icon_set(icon=Image.new("RGB", (256, 512), "#abcdef"))
    assert any(item.code == "ICON_UPSCALED" and item.severity == "info" for item in result.warnings)
