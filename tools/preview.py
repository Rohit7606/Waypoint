"""Render the widget to PNG contact sheets so the design can be inspected.

Not part of the shipped app - this is the loop used to tune the look.
"""

import datetime as dt
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image  # noqa: E402

from widget.countdown import Countdown  # noqa: E402
from widget.render import Renderer  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_preview")
DPI = 192


def sheet(name, tiles, bg=(0, 0, 0), pad=40, cols=None):
    cols = cols or len(tiles)
    rows = (len(tiles) + cols - 1) // cols
    tw = max(t.width for t in tiles)
    th = max(t.height for t in tiles)
    w = cols * tw + pad * (cols + 1)
    h = rows * th + pad * (rows + 1)
    canvas = Image.new("RGB", (w, h), bg)
    for i, t in enumerate(tiles):
        r, c = divmod(i, cols)
        canvas.paste(t, (pad + c * (tw + pad), pad + r * (th + pad)), t)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    canvas.save(path)
    print("wrote", path, canvas.size)
    return path


def main():
    today = Countdown(dt.date.today())

    t0 = time.perf_counter()
    r = Renderer("standard", DPI)
    first = r.frame(today)
    t1 = time.perf_counter()
    r.frame(today)
    t2 = time.perf_counter()
    r.frame(today, drift=3.0)
    t3 = time.perf_counter()
    print(f"cold render {1000*(t1-t0):.1f} ms | cached {1000*(t2-t1):.2f} ms "
          f"| drift frame {1000*(t3-t2):.2f} ms | window {first.size}")

    # 1. the default state, alone on black
    sheet("01-standard.png", [first])

    # 2. all three size variants
    tiles = [Renderer(s, DPI).frame(today) for s in ("compact", "standard", "large")]
    sheet("02-sizes.png", tiles)

    # 3. the three countdown states
    states = [Countdown(dt.date(2027, 6, 29)),   # 1 DAY
              Countdown(dt.date(2027, 6, 30)),   # TODAY
              Countdown(dt.date(2027, 7, 14))]   # elapsed
    sheet("03-states.png", [Renderer("standard", DPI).frame(c) for c in states])

    # 4. rest vs hover
    rr = Renderer("standard", DPI)
    sheet("04-hover.png", [rr.frame(today, hover=0.0), rr.frame(today, hover=1.0)])

    # 5. mid-transition frames of a day change
    rr2 = Renderer("standard", DPI)
    frames = [rr2.frame(today, hero_alpha=a, hero_scale=s, hero_dy=d)
              for a, s, d in ((0.25, 0.965, 6), (0.6, 0.985, 3), (1.0, 1.0, 0))]
    sheet("05-change.png", frames)

    # 6. ambient drift across its cycle
    rr3 = Renderer("standard", DPI)
    sheet("06-drift.png", [rr3.frame(today, drift=t) for t in (0, 11, 23, 34)],
          cols=2)


if __name__ == "__main__":
    main()
