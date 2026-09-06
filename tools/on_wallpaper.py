"""Composite the widget onto a real capture of the desktop wallpaper.

This is the honest way to judge the design: same pixels the layered window
produces, over the same wallpaper it will actually sit on.
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image

from widget.countdown import Countdown
from widget.render import Renderer

WALL = sys.argv[1]
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_preview")
DPI = 192
MARGIN_RIGHT, TOP_FRACTION = 72, 0.30
TASKBAR = 102  # work-area bottom inset on this machine


def place(wall, size_name, cd):
    r = Renderer(size_name, DPI)
    img = r.frame(cd)
    s = r.scale
    x = wall.width - int(MARGIN_RIGHT * s) - r.card_w - r.margin
    y = int((wall.height - TASKBAR) * TOP_FRACTION) - r.margin
    out = wall.copy()
    out.paste(img, (x, y), img)
    return out, (x, y, r)


def main():
    wall = Image.open(WALL).convert("RGB")
    cd = Countdown(dt.date.today())
    os.makedirs(OUT, exist_ok=True)

    full, (x, y, r) = place(wall, "standard", cd)
    full.resize((full.width // 2, full.height // 2), Image.LANCZOS).save(
        os.path.join(OUT, "10-on-wallpaper.png"))
    pad = 150
    full.crop((max(0, x - pad), max(0, y - pad),
               min(full.width, x + r.width + pad),
               min(full.height, y + r.height + pad))).save(
        os.path.join(OUT, "11-on-wallpaper-closeup.png"))

    # Also over the busiest part of the wallpaper, where the ribbons are bright.
    r2 = Renderer("standard", DPI)
    img = r2.frame(cd)
    busy = wall.copy()
    busy.paste(img, (900, 500), img)
    busy.crop((900 - 120, 500 - 120, 900 + r2.width + 120,
               500 + r2.height + 120)).save(os.path.join(OUT, "12-over-ribbons.png"))
    print("ok")


main()
