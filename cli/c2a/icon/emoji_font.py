"""Bundled/system emoji-font discovery and deterministic emoji rasterization."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..errors import C2AError
from ..paths import resource

FONT_CANDIDATES = ("NotoColorEmoji.ttf", "AppleColorEmoji.ttf", "seguiemj.ttf")
STRIKES = (137, 128, 109, 160)


def emoji_font_path() -> Path:
    """Find a usable bundled emoji font, preferring the pinned Noto font."""
    for name in FONT_CANDIDATES:
        candidate = resource("icon", "fonts", name)
        if candidate.is_file():
            return candidate
    raise C2AError(
        "E0302",
        "Emoji font not found (NotoColorEmoji.ttf).",
        "Restore the bundled fonts or run c2a doctor --fonts.",
    )


def render_emoji(text: str, size_px: int) -> Image.Image:
    """Render an emoji grapheme using the first supported bitmap strike."""
    font_path = emoji_font_path()
    errors: list[str] = []
    for strike in STRIKES:
        try:
            font = ImageFont.truetype(str(font_path), strike)
            scratch = Image.new("RGBA", (strike * 2, strike * 2), (0, 0, 0, 0))
            draw = ImageDraw.Draw(scratch)
            draw.text((0, 0), text, font=font, embedded_color=True)
            bounds = scratch.getbbox()
            if bounds is None:
                raise ValueError("The font did not draw the emoji.")
            cropped = scratch.crop(bounds)
            scale = min(size_px / cropped.width, size_px / cropped.height)
            resized = cropped.resize(
                (max(1, round(cropped.width * scale)), max(1, round(cropped.height * scale))),
                Image.Resampling.LANCZOS,
            )
            result = Image.new("RGBA", (size_px, size_px), (0, 0, 0, 0))
            result.alpha_composite(
                resized,
                ((size_px - resized.width) // 2, (size_px - resized.height) // 2),
            )
            if result.getbbox() is None:
                raise ValueError("The rendering result is empty.")
            return result
        except (OSError, TypeError, ValueError) as exc:  # Pillow/font strike support varies by platform.
            errors.append(f"{strike}px: {exc}")
    detail = "; ".join(errors) or "No supported strike is available."
    raise C2AError(
        "E0303",
        f"Emoji rendering failed: {text} ({detail})",
        "Use --glyph instead.",
    )
