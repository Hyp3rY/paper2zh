#!/usr/bin/env python3
"""Generate synthetic panels for samples/complex-demo.

No real paper content is used; the images are abstract heatmaps and curves.
"""
from __future__ import annotations

import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent
W, H = 420, 260


def font(size: int, bold: bool = False):
    for name in (("arialbd.ttf" if bold else "arial.ttf"),
                 ("timesbd.ttf" if bold else "times.ttf")):
        try:
            return ImageFont.truetype(str(Path(r"C:\Windows\Fonts") / name), size)
        except OSError:
            continue
    return ImageFont.load_default()


def heatmap(seed: int, label: str) -> None:
    random.seed(seed)
    image = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(image)
    cx, cy = W * 0.52, H * 0.48
    for r in range(110, 0, -5):
        t = r / 110
        color = (
            int(35 + 180 * t),
            int(120 + 90 * (1 - t)),
            int(210 - 150 * t),
        )
        draw.ellipse([cx - r, cy - r * 0.72, cx + r, cy + r * 0.72], fill=color)
    for a in range(0, 360, 15):
        rad = math.radians(a)
        draw.line([cx, cy, cx + 120 * math.cos(rad), cy + 66 * math.sin(rad)],
                  fill=(255, 255, 255), width=1)
    draw.ellipse([cx - 18, cy - 12, cx + 18, cy + 12], fill=(20, 24, 30))
    draw.rectangle([8, 8, W - 8, H - 8], outline=(28, 32, 38), width=2)
    draw.text((14, H - 28), label, fill=(28, 32, 38), font=font(16, True))
    image.save(OUT / f"fig1_{label.lower()}.png")


def curve(seed: int, label: str, color) -> None:
    random.seed(seed)
    image = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(image)
    left, top, right, bottom = 40, 25, W - 20, H - 35
    draw.rectangle([left, top, right, bottom], outline=(70, 76, 84), width=1)
    points = []
    for i in range(70):
        x = left + (right - left) * i / 69
        y = bottom - (bottom - top) * (0.18 + 0.64 * (0.5 + 0.5 * math.sin(i / 9 + seed)))
        points.append((x, y))
    draw.line(points, fill=color, width=3)
    draw.rectangle([8, 8, W - 8, H - 8], outline=(28, 32, 38), width=2)
    draw.text((14, H - 28), label, fill=(28, 32, 38), font=font(16, True))
    image.save(OUT / f"fig2_{label.lower()}.png")


if __name__ == "__main__":
    for i, letter in enumerate("abcdefghi"):
        heatmap(i + 1, letter)
    for i, letter in enumerate("abcdef"):
        curve(i + 20, letter, (220, 60 + i * 12, 50 + i * 8))
    print("generated", len(list(OUT.glob("fig*.png"))), "panels")
