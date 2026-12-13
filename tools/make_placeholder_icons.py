#!/usr/bin/env python3
"""Generate the fixed adaptive and legacy launcher-icon resource set for P0-1."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "shell" / "app" / "src" / "main" / "res"
BACKGROUND = "#1F2937"
FOREGROUND = "#9CA3AF"
DENSITIES = (
    ("mdpi", 108, 48),
    ("hdpi", 162, 72),
    ("xhdpi", 216, 96),
    ("xxhdpi", 324, 144),
    ("xxxhdpi", 432, 192),
)


def draw_mark(image: Image.Image, scale: float) -> None:
    draw = ImageDraw.Draw(image)
    cx = cy = image.width / 2
    radius = image.width * scale
    box = (round(cx - radius), round(cy - radius), round(cx + radius), round(cy + radius))
    draw.ellipse(box, fill=FOREGROUND)


def main() -> int:
    outputs: list[tuple[Path, tuple[int, int]]] = []
    for density, adaptive_size, legacy_size in DENSITIES:
        folder = RES / f"mipmap-{density}"
        folder.mkdir(parents=True, exist_ok=True)

        background = Image.new("RGBA", (adaptive_size, adaptive_size), BACKGROUND)
        foreground = Image.new("RGBA", (adaptive_size, adaptive_size), (0, 0, 0, 0))
        draw_mark(foreground, 1 / 3)

        adaptive_paths = (
            (folder / "ic_launcher_background.png", background),
            (folder / "ic_launcher_foreground.png", foreground),
        )
        for path, image in adaptive_paths:
            image.save(path, format="PNG", optimize=True)
            outputs.append((path, image.size))

        legacy = Image.new("RGBA", (legacy_size, legacy_size), BACKGROUND)
        draw_mark(legacy, 0.32)
        path = folder / "ic_launcher.png"
        legacy.save(path, format="PNG", optimize=True)
        outputs.append((path, legacy.size))

    print(f"generated {len(outputs)} PNG resources")
    for path, size in outputs:
        print(f"{path.relative_to(ROOT)} {size[0]}x{size[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
