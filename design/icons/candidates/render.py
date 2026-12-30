#!/usr/bin/env python3
"""Render the icon candidates in this folder: PNGs at 1024, 256 and 48 px, and a contact sheet.

    uv run --with resvg-py --with pillow python design/icons/candidates/render.py

The SVGs are hand-written (shapes and gradients only). This script is the only code here: it checks each SVG against the directory's SVG rule
(no script, style element, animation, link, embedded image, doctype or editor metadata), renders it with resvg, and lays out
contact-sheet.png with every candidate at large and small size on a light and a dark background.
"""

from __future__ import annotations

import io
import re
import sys
from pathlib import Path

import resvg_py
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent.parent / "scripts"))
from check_directory_bundle import _svg_problems  # noqa: E402

SIZES = (1024, 256, 48)
NAMES = {"1-tape": "1  Tape", "2-cells": "2  Cells as reels", "3-strand": "3  Reel and strand", "4-monogram": "4  C monogram"}


def render(svg: str, size: int) -> Image.Image:
    data = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=size, height=size))
    return Image.open(io.BytesIO(data)).convert("RGBA")


def main() -> None:
    sheet_cells: dict[str, dict[int, Image.Image]] = {}
    for name in NAMES:
        svg_path = HERE / f"{name}.svg"
        svg = svg_path.read_text()
        problems = _svg_problems(svg) + (["not well formed or has a doctype"] if "<!DOCTYPE" in svg else [])
        assert not problems, (svg_path, problems)
        assert len(svg.encode()) <= 256 * 1024 and not re.search(r"<(text|image|script|style)\b", svg)
        out = HERE / "png"
        out.mkdir(exist_ok=True)
        sheet_cells[name] = {}
        for size in SIZES:
            img = render(svg, size)
            # no metadata chunks: save through Pillow without an info dict
            img.save(out / f"{name}-{size}.png", optimize=True)
            sheet_cells[name][size] = img
        print(name, "ok", len(svg), "bytes")

    pad, label_h = 36, 54
    col_w = 256 + 2 * pad
    row_h = 256 + 48 + 3 * pad  # large + small + gaps
    width = col_w * len(NAMES) + 2 * pad
    height = 2 * row_h + label_h + pad
    sheet = Image.new("RGBA", (width, height), (255, 255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 26)
        small = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 20)
    except OSError:
        font = small = ImageFont.load_default()
    for r, (bg, fg) in enumerate([((250, 250, 248, 255), (30, 30, 30, 255)), ((24, 24, 28, 255), (235, 235, 235, 255))]):
        top = label_h + r * row_h
        draw.rectangle([0, top, width, top + row_h], fill=bg)
        draw.text((pad, top + 6), "light background" if r == 0 else "dark background", fill=fg, font=small)
        for c, (name, label) in enumerate(NAMES.items()):
            x = pad + c * col_w + pad // 2
            sheet.alpha_composite(sheet_cells[name][256], (x, top + pad + 8))
            sheet.alpha_composite(sheet_cells[name][48], (x, top + pad + 8 + 256 + pad // 2 + 8))
            draw.text((x + 64, top + pad + 8 + 256 + pad // 2 + 20), "48 px", fill=fg, font=small)
    for c, label in enumerate(NAMES.values()):
        draw.text((pad + c * col_w + pad // 2, 14), label, fill=(30, 30, 30, 255), font=font)
    sheet.convert("RGB").save(HERE / "contact-sheet.png", optimize=True)
    print("contact-sheet.png", sheet.size)


if __name__ == "__main__":
    main()
