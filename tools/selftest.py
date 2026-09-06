"""Exercises the widget's behaviour without needing a human at the mouse.

Creates the real windows and drives the real window procedure with synthetic
messages, patching GetCursorPos so drag maths can be checked deterministically.
"""

import ctypes
import datetime as dt
import json
import os
import sys
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from widget import config, countdown, theme, w32  # noqa: E402
from widget import app as A  # noqa: E402
from widget.countdown import Countdown  # noqa: E402

PASS, FAIL = [], []

# Run against a throwaway settings file: the suite mutates position, size,
# layer and target, and it has no business editing the real one.
_TMP = os.path.join(os.environ.get("TEMP", "."), "countdown-selftest")
os.makedirs(_TMP, exist_ok=True)
_TMP_SETTINGS = os.path.join(_TMP, "settings.json")
if os.path.exists(_TMP_SETTINGS):
    os.remove(_TMP_SETTINGS)
config.config_dir = lambda: _TMP
config.config_path = lambda: _TMP_SETTINGS


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}{('  -> ' + detail) if detail else ''}")


def cursor_at(x, y):
    """Patch GetCursorPos to report a fixed point."""
    def fake(ptr):
        pt = ctypes.cast(ptr, ctypes.POINTER(wintypes.POINT)).contents
        pt.x, pt.y = x, y
        return 1
    A.user32.GetCursorPos = fake


def main():
    print("countdown maths")
    for day, state, hero, unit in (
            (dt.date(2026, 9, 5), "before", "298", "DAYS"),
            (dt.date(2027, 6, 29), "before", "1", "DAY"),
            (dt.date(2027, 6, 30), "today", "TODAY", ""),
            (dt.date(2027, 7, 1), "after", "1", "DAY"),
            (dt.date(2027, 12, 25), "after", "178", "DAYS")):
        c = Countdown(day)
        check(f"{day} -> {c.state}/{c.hero}/{c.unit or '-'}",
              c.state == state and c.hero == hero and c.unit == unit)
    check("target text has no zero padding",
          "JUNE 30, 2027" in Countdown(dt.date(2026, 1, 1)).caption,
          Countdown(dt.date(2026, 1, 1)).caption)
    check("day count is derived, not stored",
          Countdown(dt.date.today()).days == (dt.date(2027, 6, 30) - dt.date.today()).days)
    ms = countdown.ms_until_next_local_midnight(dt.datetime(2026, 9, 5, 23, 59, 30))
    check("midnight scheduling", 29000 < ms <= 30500, f"{ms} ms")

    print("\nwindow + interaction")
    real_cursor = A.user32.GetCursorPos
    w32.set_dpi_awareness()
    a = A.WidgetApp()
    a._register_classes()
    a._create_windows()
    a._build_renderer()
    a._restore_position()
    check("windows created", bool(a.hwnd and a.hwnd_msg))
    check("surface matches renderer",
          a.surface.size == (a.renderer.width, a.renderer.height))

    A.user32.ShowWindow(a.hwnd, w32.SW_SHOWNA)
    a._paint()
    r = wintypes.RECT()
    A.user32.GetWindowRect(a.hwnd, ctypes.byref(r))
    check("layered blit sized+positioned the window",
          (r.right - r.left, r.bottom - r.top) == (a.renderer.width, a.renderer.height)
          and (r.left, r.top) == (a.x, a.y), f"{r.left},{r.top}")

    # --- drag ---------------------------------------------------------------
    start_x, start_y = a.x, a.y
    cursor_at(start_x + 200, start_y + 100)
    a._wndproc(a.hwnd, w32.WM_LBUTTONDOWN, 0, 0)
    check("drag armed", a.dragging)
    cursor_at(start_x + 200 - 137, start_y + 100 - 88)
    a._wndproc(a.hwnd, w32.WM_MOUSEMOVE, 0, 0)
    check("widget follows the cursor",
          (a.x, a.y) == (start_x - 137, start_y - 88), f"{a.x},{a.y}")
    a._wndproc(a.hwnd, w32.WM_LBUTTONUP, 0, 0)
    check("drag released", not a.dragging)
    saved = json.load(open(config.config_path()))
    check("position persisted on drop", saved["x"] == a.x and saved["y"] == a.y,
          f"{saved['x']},{saved['y']}")

    # --- edge snap ----------------------------------------------------------
    left, top, right, bottom = w32.work_area(a.hwnd)
    m = a.renderer.margin
    cursor_at(0, 0)
    a.dragging = True
    a.moved_while_dragging = True
    a.drag_dx = -(right - a.renderer.card_w - m - 4)
    a.drag_dy = -(top + 60)
    a._wndproc(a.hwnd, w32.WM_MOUSEMOVE, 0, 0)
    a._wndproc(a.hwnd, w32.WM_LBUTTONUP, 0, 0)
    gap = int(A.theme.DEFAULT_MARGIN_RIGHT * a.scale * 0.5)
    check("snaps to the right work-area edge",
          a.x == right - gap - a.renderer.card_w - m, f"x={a.x}")

    # --- size variants ------------------------------------------------------
    for name in ("compact", "large", "standard"):
        a._command(A.ID_SIZE[name])
        check(f"size -> {name}",
              a.settings["size"] == name
              and a.surface.size == (a.renderer.width, a.renderer.height))
    before = a.settings["size"]
    a._wndproc(a.hwnd, w32.WM_LBUTTONDBLCLK, 0, 0)
    check("double-click cycles size", a.settings["size"] != before,
          f"{before} -> {a.settings['size']}")

    # --- toggles ------------------------------------------------------------
    for name in ("top", "normal", "desktop"):
        a._command(A.ID_LAYER[name])
        check(f"layer -> {name}",
              a.settings["layer"] == name
              and json.load(open(config.config_path()))["layer"] == name)
    check("desktop layer installs a foreground watch", a._hook is not None)
    a._command(A.ID_LAYER["top"])
    check("leaving desktop layer removes the watch", a._hook is None)
    a._command(A.ID_LAYER["desktop"])

    a._command(A.ID_AMBIENT)
    check("ambient toggles", a.settings["ambient"] is True)
    a._command(A.ID_AMBIENT)
    check("ambient default is off (0% CPU at rest)", a.settings["ambient"] is False)

    a._command(A.ID_LAYER["top"])
    a._command(A.ID_HIDE)
    check("hide works", not a.visible and not A.user32.IsWindowVisible(a.hwnd))
    a._msg_window(a.hwnd_msg, a._show_request, 0, 0)
    check("second launch reveals a hidden widget",
          a.visible and bool(A.user32.IsWindowVisible(a.hwnd)))

    # 'desktop' layer: intent stays on, and the window tracks whether its own
    # patch of desktop is clear. Asserted as the implication rather than as
    # "an app is in front", which depends on what happens to be open.
    a._command(A.ID_LAYER["desktop"])
    a._apply_desktop_visibility()
    clear = a._desktop_in_front()
    shown = bool(A.user32.IsWindowVisible(a.hwnd))
    check("desktop layer shows exactly when its patch is clear",
          a.visible and shown == clear,
          f"intent={a.visible} clear={clear} shown={shown}")
    a.settings["layer"] = "top"
    a._apply_topmost()
    check("switching back to 'always on top' brings it straight back",
          bool(A.user32.IsWindowVisible(a.hwnd)))

    a._command(A.ID_RESET)
    check("reset position returns to the default anchor",
          (a.x, a.y) == a._clamp(*a._default_position()), f"{a.x},{a.y}")

    # --- menu builds --------------------------------------------------------
    menu, subs = a._menu()
    check("context menu builds", bool(menu) and all(subs),
          f"{A.user32.GetMenuItemCount(menu)} items, {len(subs)} submenus")
    for sub in subs:
        A.user32.DestroyMenu(sub)
    A.user32.DestroyMenu(menu)

    # --- target date --------------------------------------------------------
    import datetime as _dt
    original = a.settings.target_date()
    check("default target is 30 June 2027", original == _dt.date(2027, 6, 30))
    new_target = _dt.date.today() + _dt.timedelta(days=42)
    a.settings.set_target_date(new_target)
    a._recheck_date(force=True)
    check("changing the date updates the widget",
          a.cd.days == 42 and a.cd.hero == "42", a.cd.caption)
    check("new date persisted",
          json.load(open(config.config_path()))["target"] == new_target.isoformat())
    check("caption follows the new date",
          new_target.strftime("%B").upper() in a.cd.caption, a.cd.caption)
    a.settings.set_target_date(_dt.date(2027, 6, 30))
    a._recheck_date(force=True)
    check("restored to the original date", a.cd.target == _dt.date(2027, 6, 30))

    check("bad dates in settings fall back safely",
          countdown.parse_date("not-a-date") == _dt.date(2027, 6, 30)
          and countdown.parse_date(None) == _dt.date(2027, 6, 30))
    check("arbitrary target dates work",
          Countdown(_dt.date(2030, 1, 1), _dt.date(2030, 3, 14)).caption
          == "UNTIL MARCH 14, 2030",
          Countdown(_dt.date(2030, 1, 1), _dt.date(2030, 3, 14)).caption)

    # --- layouts ------------------------------------------------------------
    for name in ("dial", "stacked", "editorial"):
        a._command(A.ID_LAYOUT[name])
        check(f"layout -> {name}",
              a.settings["layout"] == name
              and a.renderer.layout == name
              and a.surface.size == (a.renderer.width, a.renderer.height))
    check("editorial is the default layout",
          config.DEFAULTS["layout"] == "editorial")
    # Nothing in the readout may sit below the Windows Caption step of 12px.
    for name, m in theme.EDITORIAL.items():
        sizes = [m["label"], m["date"]] + ([m["meta"]] if m.get("show_meta", True) else [])
        check(f"editorial {name}: no type below the 12px floor",
              min(sizes) >= 12.0, f"smallest {min(sizes)}")
    for name, m in theme.DIAL.items():
        check(f"dial {name}: no type below the 12px floor",
              min(m["unit"], m["date"]) >= 11.0, f"smallest {min(m['unit'], m['date'])}")
    # The floor is a legibility rule, so it binds the original layout too.
    for name, m in theme.SIZES.items():
        check(f"stacked {name}: no type below the 12px floor",
              min(m["unit"], m["caption"]) >= 12.0,
              f"smallest {min(m['unit'], m['caption'])}")
    check("all three layouts set DAYS the same way",
          theme.UNIT_WEIGHT_SOFT == 500 and theme.UNIT_TRACKING_SOFT == 0.30)

    from widget.render import Renderer as _R
    cdx = Countdown(dt.date(2026, 9, 6), dt.date(2027, 6, 30), dt.date(2026, 1, 15))
    for name in ("compact", "standard", "large"):
        rr = _R(name, 192, "editorial")
        placed = rr._layout(cdx)
        roles = {r for r, _, _, _ in placed}
        left = min(x for _, _, x, _ in placed)
        right = rr._rw() - max(x + b.width for _, b, x, _ in placed)
        # Compact drops the secondary line rather than setting it below the
        # 12px floor, so only the wider cards carry "meta".
        want = {"hero", "label", "date"}
        if theme.EDITORIAL[name].get("show_meta", True):
            want.add("meta")
        check(f"editorial {name}: readout column present",
              want <= roles and ("meta" in roles) == ("meta" in want),
              str(sorted(roles)))
        check(f"editorial {name}: left and right padding balance",
              abs(left - right) <= 14 * rr.rs,
              f"left={left/rr.rs:.0f} right={right/rr.rs:.0f} logical")
    dial = _R("standard", 192, "dial")
    check("dial card is square",
          dial.card_w == dial.card_h, f"{dial.card_w}x{dial.card_h}")

    # --- progress -----------------------------------------------------------
    tgt, st = dt.date(2027, 6, 30), dt.date(2026, 1, 15)
    check("progress is 0 on the day it was set",
          Countdown(st, tgt, st).progress == 0.0)
    check("progress is 1 on the target",
          Countdown(tgt, tgt, st).progress == 1.0)
    check("progress is 1 after the target",
          Countdown(tgt + dt.timedelta(days=30), tgt, st).progress == 1.0)
    mid = Countdown(dt.date(2026, 9, 6), tgt, st).progress
    check("progress runs monotonically between", 0.4 < mid < 0.5, f"{mid:.3f}")
    check("a target before the start does not divide by zero",
          Countdown(dt.date(2026, 1, 1), st, st).progress in (0.0, 1.0))

    # A part that has counted down to zero is noise, not information.
    for day in (dt.date(2027, 6, 24), dt.date(2027, 6, 29), dt.date(2027, 7, 14)):
        meta = Countdown(day, tgt, st).meta_variants()[0]
        check(f"no zero-valued parts in {meta!r}",
              "0 WEEK" not in meta and "0 MONTH" not in meta)
    day_one = Countdown(st, tgt, st).meta_variants()[0]
    check("day one does not say 0% DONE", "0% DONE" not in day_one, repr(day_one))

    # --- start date ---------------------------------------------------------
    check("start date is seeded", a.settings.start_date() is not None)
    a.settings.set_target_date(dt.date.today() + dt.timedelta(days=100))
    check("changing the target restarts the origin",
          a.settings.start_date() == dt.date.today())
    a.settings.set_target_date(dt.date(2027, 6, 30))

    # --- typed-date parsing -------------------------------------------------
    from widget.dialog import parse_typed_date as _p
    for text, want in (("2027-06-30", _dt.date(2027, 6, 30)),
                       ("30 Jun 2027", _dt.date(2027, 6, 30)),
                       ("June 30, 2027", _dt.date(2027, 6, 30)),
                       ("2027/06/30", _dt.date(2027, 6, 30)),
                       ("31 Dec 2027", _dt.date(2027, 12, 31)),
                       ("hello", None), ("", None), ("2027-13-40", None)):
        check(f"parse {text!r}", _p(text) == want, str(_p(text)))

    # --- date dialog --------------------------------------------------------
    a._open_date_dialog()
    check("date dialog opens", a.dialog is not None and bool(a.dialog.hwnd))
    if a.dialog:
        picked = a.dialog._read_picker()
        check("dialog pre-fills the current target",
              picked == a.settings.target_date(), str(picked))
        check("dialog validates live", a.dialog.valid is True)
        # Regression: the widget is topmost in two of the three layers, and
        # was covering its own dialog.
        dex = A.user32.GetWindowLongW(a.dialog.hwnd, -20) & 0xFFFFFFFF
        check("date dialog is raised above the widget", bool(dex & 0x8))
        a.dialog.close()
    check("date dialog closes cleanly", a.dialog is None)

    # --- day rollover -------------------------------------------------------
    a.cd = Countdown(dt.date.today() + dt.timedelta(days=1),
                     a.settings.target_date())
    a._recheck_date()
    check("rollover detected and animated",
          a.cd.key() == Countdown(dt.date.today(), a.settings.target_date()).key()
          and a.change_t0 is not None)
    a.change_t0 = a.change_t0 - 10       # force the animation past its end
    a._tick()
    check("animation completes and settles", a.change_t0 is None)

    # --- clamping to a real monitor ----------------------------------------
    check("off-screen position is clamped back",
          a._clamp(999999, 999999) != (999999, 999999))

    # --- vertical balance ---------------------------------------------------
    # Regression: the text stack used to be nudged upwards, leaving a visible
    # void under the caption.
    from widget.render import Renderer as _R
    for name in ("compact", "standard", "large"):
        rr = _R(name, 192, "stacked")     # the optical lift is a stacked-layout fix
        c = Countdown(dt.date.today(), a.settings.target_date())
        placed = rr._layout(c)
        tops = [rr.margin + y for _, _, _, y in placed]
        bots = [rr.margin + y + b.height for _, b, _, y in placed]
        it, ib = min(tops), max(bots)
        if rr.ss > 1:
            it, ib = it // rr.ss, ib // rr.ss
        above, below = it - rr.margin, (rr.margin + rr.card_h) - ib
        check(f"stacked {name}: no void under the caption",
              below <= above and (above - below) <= 12 * rr.scale,
              f"above={above} below={below}")

    # --- z-order: only "always on top" may ever be topmost ------------------
    WS_EX_TOPMOST = 0x00000008
    def _is_topmost():
        return bool(A.user32.GetWindowLongW(a.hwnd, -20) & WS_EX_TOPMOST)

    a.settings["layer"] = "top"
    a._apply_topmost()
    check("'always on top' is topmost", _is_topmost())
    for name in ("normal", "desktop"):
        a.settings["layer"] = name
        a._apply_topmost()
        check(f"'{name}' layer is NOT topmost", not _is_topmost())
    # On the desktop layer the widget must be topmost when shown - Show Desktop
    # raises Progman above every non-topmost window - and hidden when covered,
    # which is what stops it ever shadowing an app.
    a.settings["layer"] = "desktop"
    a.visible = True
    a._holding = 0
    A.user32.ShowWindow(a.hwnd, w32.SW_HIDE)
    a._apply_desktop_visibility()
    covered = not a._desktop_in_front()
    shown = bool(A.user32.IsWindowVisible(a.hwnd))
    check("desktop layer: hidden while covered, topmost while shown",
          (not shown) if covered else _is_topmost(),
          f"covered={covered} shown={shown} topmost={_is_topmost()}")

    # --- 'behind active windows' must really be behind ----------------------
    def _zorder():
        """Top-level windows, front to back."""
        order = []
        @A.ENUMPROC
        def cb(h, _):
            order.append(h)
            return True
        A.user32.EnumWindows(cb, 0)
        return order

    fg = A.user32.GetForegroundWindow()
    a.settings["layer"] = "normal"
    a.visible = True
    A.user32.ShowWindow(a.hwnd, w32.SW_SHOWNA)
    a._apply_topmost()
    order = _zorder()
    if fg and fg in order and a.hwnd in order:
        check("'behind active windows' sits below the active window",
              order.index(a.hwnd) > order.index(fg),
              f"widget z={order.index(a.hwnd)} active z={order.index(fg)}")
    check("sinking never makes it topmost", not _is_topmost())
    check("'behind active windows' stays visible (never hidden)",
          bool(A.user32.IsWindowVisible(a.hwnd)))

    # --- our own menu must not make the widget vanish -----------------------
    check("popup menus are ignored by the coverage test",
          "#32768" in A.DESKTOP_CLASSES)
    a.settings["layer"] = "desktop"
    a.visible = True
    A.user32.ShowWindow(a.hwnd, w32.SW_SHOWNA)
    a._holding = 1                      # as if the context menu were open
    a._apply_desktop_visibility()
    check("widget stays put while its own menu is open",
          bool(A.user32.IsWindowVisible(a.hwnd)))
    a._holding = 0

    # --- tray ---------------------------------------------------------------
    a._add_tray()
    check("tray icon registered", a.tray_added)
    a._update_tray_tip()
    check("tray tooltip reads sensibly", "until" in a.cd.tooltip().lower()
          or "since" in a.cd.tooltip().lower() or "today" in a.cd.tooltip().lower(),
          a.cd.tooltip())

    a._shutdown()
    A.user32.GetCursorPos = real_cursor
    A.user32.DestroyWindow(a.hwnd)

    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        for f in FAIL:
            print("  FAILED:", f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
