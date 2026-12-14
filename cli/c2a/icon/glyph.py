"""Glyph rendering with bundled Korean and Latin bold fonts."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..errors import C2AError
from ..paths import resource

KOREAN_FONT = "NotoSansKR-Bold.ttf"
LATIN_FONT = "DejaVuSans-Bold.ttf"


def _has_korean(text: str) -> bool:
    return any("\uac00" <= char <= "\ud7a3" or "\u1100" <= char <= "\u11ff" for char in text)


def _font_path(text: str) -> Path:
    name = KOREAN_FONT if _has_korean(text) else LATIN_FONT
    path = resource("icon", "fonts", name)
    if not path.is_file():
        raise C2AError(
            "E0302",
            f"Font file not found: {name}",
            "Restore the bundled fonts or run c2a doctor --fonts.",
        )
    return path


def render_glyph(text: str, size_px: int, foreground: tuple[int, int, int], *, max_fraction: float = 2 / 3) -> Image.Image:
    """Render one or two glyphs centered and fitted within a bounded area."""
    if not text or len(text) > 2:
        raise ValueError("The glyph must be 1–2 characters.")
    if not 0 < max_fraction <= 1:
        raise ValueError("max_fraction must be greater than 0 and at most 1.")
    path = _font_path(text)
    image = Image.new("RGBA", (size_px, size_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    limit = max(1, round(size_px * max_fraction * 0.88))
    font_size = max(8, round(size_px * max_fraction * 0.72))
    while font_size >= 8:
        try:
            font = ImageFont.truetype(str(path), font_size)
            bounds = draw.textbbox((0, 0), text, font=font, anchor="mm", stroke_width=0)
            width = bounds[2] - bounds[0]
            height = bounds[3] - bounds[1]
            if width <= limit and height <= limit:
                draw.text(
                    (size_px / 2, size_px / 2),
                    text,
                    font=font,
                    fill=(*foreground, 255),
                    anchor="mm",
                )
                if image.getbbox() is not None:
                    return image
            font_size -= 1
        except Exception as exc:
            raise C2AError(
                "E0303",
                f"Glyph rendering failed: {text} ({exc})",
                "Use --emoji or another --glyph instead.",
            ) from exc
    raise C2AError(
        "E0303",
        f"Glyph rendering failed: {text}",
        "Use --emoji or another --glyph instead.",
    )
