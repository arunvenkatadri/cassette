#!/usr/bin/env python3
"""Draw plugins/cassette/assets/icon.png (original artwork: a flat cassette tape). Needs matplotlib (the dev environment has it)."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "plugins" / "cassette" / "assets" / "icon.png"
BG, BODY, EDGE, LABEL, INK, WINDOW, REEL = "#1f3a5f", "#f4efe6", "#0f1f33", "#ffffff", "#1f3a5f", "#2c2c34", "#e9a23b"


def main() -> None:
    fig = plt.figure(figsize=(5.12, 5.12), dpi=200)  # 1024 x 1024 px
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.add_patch(FancyBboxPatch((0, 0), 100, 100, boxstyle="round,pad=0,rounding_size=18", fc=BG, ec="none"))
    ax.add_patch(FancyBboxPatch((10, 26), 80, 50, boxstyle="round,pad=0,rounding_size=4", fc=BODY, ec=EDGE, lw=3))
    ax.add_patch(Rectangle((16, 48), 68, 22, fc=LABEL, ec=EDGE, lw=1.5))
    for y in (57, 63):
        ax.plot([20, 80], [y, y], color=INK, lw=2.2, solid_capstyle="round")
    ax.add_patch(FancyBboxPatch((28, 31), 44, 13, boxstyle="round,pad=0,rounding_size=6", fc=WINDOW, ec=EDGE, lw=1.5))
    for cx in (39, 61):
        ax.add_patch(Circle((cx, 37.5), 5.2, fc=REEL, ec=EDGE, lw=1.2))
        ax.add_patch(Circle((cx, 37.5), 1.7, fc=WINDOW, ec="none"))
        for dx, dy in ((0, 3.4), (2.95, -1.7), (-2.95, -1.7)):
            ax.plot([cx, cx + dx], [37.5, 37.5 + dy], color=WINDOW, lw=1.6)
    for x in (16, 84):
        ax.add_patch(Circle((x, 31), 1.4, fc=EDGE, ec="none"))
    ax.plot([34, 66], [26.8, 26.8], color=EDGE, lw=2.5, solid_capstyle="round")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=200, facecolor="none")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
