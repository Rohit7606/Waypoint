"""Generate assets/countdown.ico from the widget's own tray artwork."""

import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from widget.countdown import Countdown  # noqa: E402
from widget.render import Renderer  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "countdown.ico")
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    r = Renderer("standard", 96)
    cd = Countdown(dt.date.today())
    base = r.tray_icon(cd, 256)
    base.save(OUT, sizes=[(s, s) for s in SIZES])
    print("wrote", OUT)


if __name__ == "__main__":
    main()
