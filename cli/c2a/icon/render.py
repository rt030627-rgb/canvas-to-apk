"""Deterministic generation of Android adaptive and legacy launcher icons."""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import tempfile
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..errors import C2AError
from ..paths import resource
from .emoji_font import emoji_font_path, render_emoji
from .glyph import _font_path as glyph_font_path
from .glyph import render_glyph

Image.MAX_IMAGE_PIXELS = 25_000_000

ADAPTIVE_SIZES = (108, 162, 216, 324, 432)
LEGACY_SIZES = (48, 72, 96, 144, 192)
DENSITIES = ("mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi")
SAFE_FRACTION = 2 / 3


@dataclass(frozen=True)
class IconWarning:
    code: str
    severity: str
    detail: str


@dataclass(frozen=True)
class IconSet:
    """Rendered icon resources and their stable metadata."""

    files: Mapping[str, bytes]
    source: str
    fit: str
    cache_key: str
    warnings: tuple[IconWarning, ...] = ()


def _parse_color(value: str) -> tuple[int, int, int]:
    if not isinstance(value, str) or len(value) != 7 or value[0] != "#":
        raise ValueError(f"Color must use #RRGGBB format: {value!r}")
    try:
        return tuple(int(value[index : index + 2], 16) for index in (1, 3, 5))  # type: ignore[return-value]
    except ValueError as exc:
        raise ValueError(f"Color must use #RRGGBB format: {value!r}") from exc


def _color_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def _grapheme_count(text: str) -> int:
    """Count common Unicode grapheme clusters, including ZWJ emoji and flags."""
    count = 0
    join_next = False
    regional_run = 0
    for char in text:
        codepoint = ord(char)
        if char == "\u200d":
            join_next = True
            continue
        if unicodedata.category(char).startswith("M") or codepoint in (0xFE0E, 0xFE0F) or 0x1F3FB <= codepoint <= 0x1F3FF:
            continue
        if 0x1F1E6 <= codepoint <= 0x1F1FF:
            if regional_run % 2 == 0:
                count += 1
            regional_run += 1
            join_next = False
            continue
        if join_next:
            join_next = False
        else:
            count += 1
        regional_run = 0
    return count


def _auto_foreground(background: tuple[int, int, int]) -> tuple[int, int, int]:
    brightness = (0.299 * background[0] + 0.587 * background[1] + 0.114 * background[2]) / 255
    return (0, 0, 0) if brightness >= 0.55 else (255, 255, 255)


def _open_icon(source: str | Path | Image.Image) -> tuple[Image.Image, bytes]:
    try:
        if isinstance(source, Image.Image):
            if source.width < 1 or source.height < 1 or source.width * source.height > 25_000_000:
                raise ValueError(f"Image is too large: {source.width}×{source.height}")
            image = source.copy()
            buffer = io.BytesIO()
            image.save(buffer, format="PNG", optimize=False, compress_level=9)
            raw = buffer.getvalue()
        else:
            raw = Path(source).expanduser().read_bytes()
            image = Image.open(io.BytesIO(raw))
            if image.width < 1 or image.height < 1 or image.width * image.height > 25_000_000:
                raise ValueError(f"Image is too large: {image.width}×{image.height}")
            image.load()
        if image.width < 1 or image.height < 1:
            raise ValueError("The image dimensions are empty.")
        if image.width * image.height > 25_000_000:
            raise ValueError(f"Image is too large: {image.width}×{image.height}")
        return image.convert("RGBA"), raw
    except Exception as exc:
        raise C2AError("E0301", f"Could not decode the icon image: {exc}", "Choose another PNG/JPEG file.") from exc


def _cover(source: Image.Image, size: int) -> Image.Image:
    # Crop in source coordinates first; resizing an extreme aspect ratio can
    # otherwise allocate hundreds of millions of intermediate pixels.
    if source.width > source.height:
        crop_width = source.height
        left = (source.width - crop_width) // 2
        cropped = source.crop((left, 0, left + crop_width, source.height))
    else:
        crop_height = source.width
        top = (source.height - crop_height) // 2
        cropped = source.crop((0, top, source.width, top + crop_height))
    return cropped.resize((size, size), Image.Resampling.LANCZOS)


def _contain(source: Image.Image, size: int) -> Image.Image:
    ratio = min(size / source.width, size / source.height)
    width = max(1, min(size, round(source.width * ratio)))
    height = max(1, min(size, round(source.height * ratio)))
    return source.resize((width, height), Image.Resampling.LANCZOS)


def _place_in_square(source: Image.Image, canvas_size: int, mode: str) -> Image.Image:
    if mode == "fullbleed":
        return _cover(source, canvas_size)
    region_size = round(canvas_size * SAFE_FRACTION)
    if mode == "safe":
        placed = _cover(source, region_size)
    else:
        placed = _contain(source, region_size)
    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    canvas.alpha_composite(
        placed,
        ((canvas_size - placed.width) // 2, (canvas_size - placed.height) // 2),
    )
    return canvas


def _png_bytes(image: Image.Image, mode: str) -> bytes:
    buffer = io.BytesIO()
    image.convert(mode).save(buffer, format="PNG", optimize=False, compress_level=9)
    return buffer.getvalue()


def _cache_root() -> Path:
    home = Path(os.environ.get("C2A_HOME", Path.home() / ".c2a")).expanduser()
    return home / "cache" / "icons"


def _cache_read(key: str) -> dict[str, bytes] | None:
    root = _cache_root() / key
    relative_files = [
        f"mipmap-{density}/ic_launcher_foreground.png" for density in DENSITIES
    ] + [f"mipmap-{density}/ic_launcher_background.png" for density in DENSITIES] + [
        f"mipmap-{density}/ic_launcher.png" for density in DENSITIES
    ]
    try:
        values = {name: (root / name).read_bytes() for name in relative_files}
    except OSError:
        return None
    if any(not value.startswith(b"\x89PNG\r\n\x1a\n") for value in values.values()):
        return None
    return values


def _cache_write(key: str, files: Mapping[str, bytes]) -> None:
    root = _cache_root() / key
    try:
        root.mkdir(parents=True, exist_ok=True)
        for relative, data in files.items():
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            handle, temp_name = tempfile.mkstemp(prefix=".icon-", dir=target.parent)
            try:
                with os.fdopen(handle, "wb") as stream:
                    stream.write(data)
                os.replace(temp_name, target)
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
    except OSError:
        # The cache is an optimization; it must never make rendering fail.
        return


def _preview_mask(shape: str, size: int) -> Image.Image:
    scale = 4
    high = size * scale
    mask = Image.new("L", (high, high), 0)
    draw = ImageDraw.Draw(mask)
    if shape == "circle":
        draw.ellipse((0, 0, high - 1, high - 1), fill=255)
    elif shape == "square-cl":
        draw.rounded_rectangle((0, 0, high - 1, high - 1), radius=round(high * 0.14), fill=255)
    else:
        exponent = 4
        points = []
        for index in range(720):
            angle = 2 * math.pi * index / 720
            cosine, sine = math.cos(angle), math.sin(angle)
            x = math.copysign(abs(cosine) ** (2 / exponent), cosine)
            y = math.copysign(abs(sine) ** (2 / exponent), sine)
            points.append(((x + 1) * (high - 1) / 2, (y + 1) * (high - 1) / 2))
        draw.polygon(points, fill=255)
    return mask.resize((size, size), Image.Resampling.LANCZOS)


def _write_preview(files: Mapping[str, bytes], background: tuple[int, int, int], path: str | Path) -> None:
    size = ADAPTIVE_SIZES[-1]
    fg_name = f"mipmap-{DENSITIES[-1]}/ic_launcher_foreground.png"
    foreground = Image.open(io.BytesIO(files[fg_name])).convert("RGBA")
    composed = Image.new("RGBA", (size, size), (*background, 255))
    composed.alpha_composite(foreground)

    gap, label_height = 24, 56
    panel_width = size
    preview = Image.new("RGB", (panel_width * 3 + gap * 4, size + label_height), "#E5E7EB")
    draw = ImageDraw.Draw(preview)
    font_path = resource("icon", "fonts", "DejaVuSans-Bold.ttf")
    if not font_path.is_file():
        raise C2AError("E0302", "Font not found: DejaVuSans-Bold.ttf.", "Run c2a doctor --fonts.")
    try:
        label_font = ImageFont.truetype(str(font_path), 20)
    except Exception as exc:
        raise C2AError("E0302", f"Could not read DejaVuSans-Bold.ttf: {exc}", "Restore the bundled fonts.") from exc

    for index, (shape, label) in enumerate((("circle", "Circle"), ("square-cl", "Square-cl"), ("squircle", "Squircle"))):
        x = gap + index * (panel_width + gap)
        masked = composed.copy()
        masked.putalpha(_preview_mask(shape, size))
        preview.paste(masked.convert("RGB"), (x, 0), masked.getchannel("A"))
        label_bounds = draw.textbbox((0, 0), label, font=label_font)
        label_x = x + (panel_width - (label_bounds[2] - label_bounds[0])) // 2
        draw.text((label_x, size + 14), label, font=label_font, fill="#111827")
    output = Path(path).expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)
    preview.save(output, format="PNG", optimize=False, compress_level=9)


def render_icon_set(
    icon: str | Path | Image.Image | None = None,
    *,
    emoji: str | None = None,
    glyph: str | None = None,
    bg: str = "#1F2937",
    fg: str | None = None,
    fit: str | None = None,
    preview_path: str | Path | None = None,
) -> IconSet:
    """Render all 15 Android launcher PNGs from exactly one source."""
    supplied = sum(value is not None for value in (icon, emoji, glyph))
    if supplied > 1:
        raise ValueError("Specify only one of icon, emoji, or glyph.")
    if supplied == 0:
        emoji = "🧪"

    if icon is not None:
        source_kind = "png"
        source_image, source_bytes = _open_icon(icon)
        source_dimensions = source_image.size
    elif glyph is not None:
        if len(glyph) not in (1, 2):
            raise ValueError("The glyph must be 1–2 characters.")
        source_kind = "glyph"
        source_bytes = glyph.encode("utf-8")
        source_image = None
        source_dimensions = None
    else:
        assert emoji is not None
        if not 1 <= _grapheme_count(emoji) <= 2:
            raise ValueError("The emoji must be 1–2 grapheme clusters.")
        source_kind = "emoji"
        source_bytes = emoji.encode("utf-8")
        source_image = None
        source_dimensions = None

    background = _parse_color(bg)
    foreground = _parse_color(fg) if fg is not None else _auto_foreground(background)
    effective_fit = fit or ("fullbleed" if source_kind == "png" else "safe")
    if effective_fit not in {"fullbleed", "safe", "contain"}:
        raise ValueError("fit must be one of fullbleed, safe, or contain.")

    font_fingerprints: list[tuple[str, str]] = []
    if source_kind == "emoji":
        font_path = emoji_font_path()
        font_fingerprints.append((font_path.name, hashlib.sha256(font_path.read_bytes()).hexdigest()))
    elif source_kind == "glyph":
        font_path = glyph_font_path(glyph or "")
        font_fingerprints.append((font_path.name, hashlib.sha256(font_path.read_bytes()).hexdigest()))
    key_payload = {
        "schema": 1,
        "source": source_kind,
        "sourceSha256": hashlib.sha256(source_bytes).hexdigest(),
        "bg": _color_hex(background),
        "fg": _color_hex(foreground) if source_kind == "glyph" else (fg.upper() if fg else None),
        "fit": effective_fit,
        "adaptiveSizes": ADAPTIVE_SIZES,
        "legacySizes": LEGACY_SIZES,
        "fontSha256": font_fingerprints,
    }
    cache_key = hashlib.sha256(json.dumps(key_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    warnings: list[IconWarning] = []
    if source_kind == "png" and source_dimensions and min(source_dimensions) < 1024:
        warnings.append(IconWarning("ICON_UPSCALED", "info", f"Upscaled the original image ({source_dimensions[0]}×{source_dimensions[1]}px) to icon size"))
    if source_kind == "png" and effective_fit == "fullbleed":
        warnings.append(IconWarning("ICON_FULLBLEED_CROP_RISK", "info", "A fullbleed icon may be clipped at the edges by the circular launcher mask."))

    files = _cache_read(cache_key)
    if files is None:
        base_size = ADAPTIVE_SIZES[-1]
        if source_kind == "png":
            assert source_image is not None
            base_foreground = _place_in_square(source_image, base_size, effective_fit)
        elif source_kind == "emoji":
            draw_size = base_size if effective_fit == "fullbleed" else round(base_size * SAFE_FRACTION)
            emoji_image = render_emoji(emoji or "", draw_size)
            base_foreground = Image.new("RGBA", (base_size, base_size), (0, 0, 0, 0))
            base_foreground.alpha_composite(emoji_image, ((base_size - draw_size) // 2, (base_size - draw_size) // 2))
        else:
            max_fraction = 1.0 if effective_fit == "fullbleed" else SAFE_FRACTION
            base_foreground = render_glyph(glyph or "", base_size, foreground, max_fraction=max_fraction)

        generated: dict[str, bytes] = {}
        for density, adaptive_size, legacy_size in zip(DENSITIES, ADAPTIVE_SIZES, LEGACY_SIZES, strict=True):
            relative_dir = f"mipmap-{density}"
            foreground_image = base_foreground.resize((adaptive_size, adaptive_size), Image.Resampling.LANCZOS)
            background_image = Image.new("RGB", (adaptive_size, adaptive_size), background)
            generated[f"{relative_dir}/ic_launcher_foreground.png"] = _png_bytes(foreground_image, "RGBA")
            generated[f"{relative_dir}/ic_launcher_background.png"] = _png_bytes(background_image, "RGB")

            legacy_composite = Image.new("RGBA", (base_size, base_size), (*background, 255))
            legacy_composite.alpha_composite(base_foreground)
            legacy_composite = legacy_composite.resize((legacy_size, legacy_size), Image.Resampling.LANCZOS)
            corner_mask = Image.new("L", (legacy_size, legacy_size), 0)
            ImageDraw.Draw(corner_mask).rounded_rectangle(
                (0, 0, legacy_size - 1, legacy_size - 1),
                radius=round(legacy_size * 0.2),
                fill=255,
            )
            legacy_composite.putalpha(corner_mask)
            generated[f"{relative_dir}/ic_launcher.png"] = _png_bytes(legacy_composite, "RGBA")
        files = generated
        _cache_write(cache_key, files)

    if len(files) != 15:
        raise RuntimeError(f"Expected 15 icon files, found {len(files)}")
    if preview_path is not None:
        _write_preview(files, background, preview_path)
    return IconSet(
        files=files,
        source=source_kind,
        fit=effective_fit,
        cache_key=cache_key,
        warnings=tuple(warnings),
    )


def write_icon_set(icon_set: IconSet, output_dir: str | Path) -> tuple[Path, ...]:
    """Write an IconSet into density-qualified Android resource folders."""
    root = Path(output_dir).expanduser()
    written: list[Path] = []
    for relative, content in sorted(icon_set.files.items()):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        written.append(target)
    return tuple(written)
