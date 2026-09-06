"""The desktop widget itself: window, input, tray, timers.

Two windows are created. The visible one is a layered, non-activating tool
window - it never takes focus, never appears in the taskbar or Alt-Tab, and its
transparent margin lets clicks fall through to the desktop. The second is a
hidden message-only window that owns the tray icon and hosts the popup menus,
because a non-activating window cannot host a menu correctly on its own.
"""

import ctypes
import time
from ctypes import wintypes

from PIL import Image

from . import config, countdown, theme
from .dialog import DateDialog
from .render import Renderer
from .w32 import (
    HWND_NOTOPMOST, HWND_TOPMOST, LayeredSurface, MF_CHECKED, MF_POPUP,
    MF_SEPARATOR, MF_STRING, NIF_ICON, NIF_MESSAGE, NIF_TIP, NIM_ADD,
    NIM_DELETE, NIM_MODIFY, NOTIFYICONDATA, SW_HIDE, SW_SHOWNA, SWP_NOACTIVATE,
    SWP_NOSIZE, SWP_NOMOVE, TPM_RETURNCMD, TPM_RIGHTBUTTON, TRACKMOUSEEVENT,
    TME_LEAVE, WM_APP, WM_COMMAND, WM_DESTROY, WM_DISPLAYCHANGE, WM_DPICHANGED,
    WM_LBUTTONDBLCLK, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSELEAVE,
    WM_MOUSEMOVE, WM_POWERBROADCAST, WM_RBUTTONUP, WM_SETCURSOR, WM_TIMECHANGE,
    WM_TIMER, WM_TRAY, WNDCLASSEX, WNDPROC, WS_EX_LAYERED, WS_EX_NOACTIVATE,
    WS_EX_TOOLWINDOW, WS_POPUP, ARROW_CURSOR, dpi_for, hwnd as HWND,
    kernel32, pil_to_hicon, shell32, user32, virtual_screen, work_area,
)

CLASS_WIDGET = "WaypointSurface"
CLASS_MSG = "WaypointMessages"
MUTEX = "Global\\Waypoint.SingleInstance"

TIMER_DAY = 1
TIMER_ANIM = 2

# menu command ids
ID_TOPMOST = 101
ID_STARTUP = 102
ID_AMBIENT = 103
ID_RESET = 104
ID_HIDE = 105
ID_EXIT = 106
ID_DATE = 107
ID_SIZE = {"compact": 111, "standard": 112, "large": 113}
ID_LAYER = {"top": 121, "normal": 122, "desktop": 123}
ID_LAYOUT = {"editorial": 131, "dial": 132, "stacked": 133}
LAYOUT_LABELS = (("editorial", "Editorial"),
                 ("dial", "Dial"),
                 ("stacked", "Stacked"))
LAYER_LABELS = (("top", "Always on top"),
                ("normal", "Behind active windows"),
                ("desktop", "Only when the desktop is in front"))

# WinEvent plumbing for the "desktop" layer
EVENT_SYSTEM_FOREGROUND = 0x0003
EVENT_SYSTEM_MINIMIZEEND = 0x0017
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENTPROC = ctypes.WINFUNCTYPE(
    None, ctypes.c_void_p, wintypes.DWORD, wintypes.HWND,
    ctypes.c_long, ctypes.c_long, wintypes.DWORD, wintypes.DWORD)
DESKTOP_CLASSES = {
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
    "SHELLDLL_DefView", "SysListView32", "NotifyIconOverflowWindow",
    "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow",
    "ForegroundStaging", "TaskListThumbnailWnd", "tooltips_class32",
    "#32768",            # the popup menu itself - it lands right on the widget
}
ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
DWMWA_CLOAKED = 14

try:
    _dwm = ctypes.WinDLL("dwmapi", use_last_error=True)
except OSError:                                  # pragma: no cover
    _dwm = None


def _is_cloaked(hwnd):
    """DWM-cloaked windows are present but not on screen (UWP does this a lot)."""
    if _dwm is None:
        return False
    val = ctypes.c_int(0)
    try:
        if _dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_CLOAKED,
                                      ctypes.byref(val), ctypes.sizeof(val)) == 0:
            return bool(val.value)
    except Exception:
        pass
    return False

CS_DBLCLKS = 0x0008
SNAP = 18            # logical px within which the widget snaps to a screen edge


def _ease_out(t):
    return 1 - (1 - t) ** 3


def _ease_in_out(t):
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


class WidgetApp:
    def __init__(self):
        self.settings = config.Settings()
        self.cd = countdown.current(self.settings.target_date(),
                                    self.settings.start_date())
        self.prev_cd = None
        self.dialog = None
        self._hook = None
        self._hook_proc = None
        self._holding = 0        # >0 => our own menu/dialog is up, do not hide

        self.hwnd = None
        self.hwnd_msg = None
        self.surface = None
        self.renderer = None
        self.tray_added = False
        self.hicon = None
        self.visible = not self.settings["hidden"]

        self.x = 0
        self.y = 0
        self.dragging = False
        self.drag_dx = 0
        self.drag_dy = 0
        self.moved_while_dragging = False
        self.tracking_leave = False

        # animation state
        self.hover = 0.0
        self.hover_from = 0.0
        self.hover_target = 0.0
        self.hover_t0 = 0.0
        self.change_t0 = None
        self.intro_t0 = None
        self.anim_running = False
        self.t_origin = time.perf_counter()

        self._proc = WNDPROC(self._wndproc)   # keep alive: Windows holds a raw ptr
        self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        self._show_request = user32.RegisterWindowMessageW("Waypoint.Show")

    # ------------------------------------------------------------------ setup
    def run(self):
        if self._already_running():
            return 0
        self._register_classes()
        self._create_windows()
        self._build_renderer()
        self._restore_position()
        self.settings.save()          # make sure the file exists from run one
        self._add_tray()
        if self.visible:
            self.intro_t0 = time.perf_counter()
            user32.ShowWindow(self.hwnd, SW_SHOWNA)
            self._start_anim()
        self._paint()
        self._apply_topmost()
        self._schedule_day_timer()
        return self._message_loop()

    def _already_running(self):
        """True if another instance owns the widget.

        Rather than exiting silently, ask that instance to show itself - so
        double-clicking the launcher again always brings the widget back.
        """
        self._mutex = kernel32.CreateMutexW(None, False, MUTEX)
        if ctypes.get_last_error() != 183:             # ERROR_ALREADY_EXISTS
            return False
        user32.PostMessageW(HWND(0xFFFF), self._show_request, 0, 0)
        return True

    def _register_classes(self):
        hinst = kernel32.GetModuleHandleW(None)
        for name, style in ((CLASS_WIDGET, CS_DBLCLKS), (CLASS_MSG, 0)):
            wc = WNDCLASSEX()
            wc.cbSize = ctypes.sizeof(WNDCLASSEX)
            wc.style = style
            wc.lpfnWndProc = ctypes.cast(self._proc, ctypes.c_void_p)
            wc.hInstance = hinst
            wc.hCursor = user32.LoadCursorW(None, ARROW_CURSOR)
            wc.lpszClassName = name
            if not user32.RegisterClassExW(ctypes.byref(wc)):
                raise ctypes.WinError(ctypes.get_last_error())

    def _create_windows(self):
        hinst = kernel32.GetModuleHandleW(None)
        self.hwnd = user32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            CLASS_WIDGET, "Countdown", WS_POPUP,
            0, 0, 10, 10, None, None, hinst, None)
        # Parked far offscreen rather than hidden: TrackPopupMenu needs an
        # owner that can actually take the foreground, or the menu will not
        # dismiss when you click away from it.
        self.hwnd_msg = user32.CreateWindowExW(
            WS_EX_TOOLWINDOW, CLASS_MSG, "Countdown", WS_POPUP,
            -32000, -32000, 1, 1, None, None, hinst, None)
        if not self.hwnd or not self.hwnd_msg:
            raise ctypes.WinError(ctypes.get_last_error())
        user32.ShowWindow(self.hwnd_msg, SW_SHOWNA)

    def _build_renderer(self):
        dpi = dpi_for(self.hwnd)
        self.renderer = Renderer(self.settings["size"], dpi,
                                 self.settings["layout"])
        if self.surface is not None:
            self.surface.close()
        self.surface = LayeredSurface((self.renderer.width, self.renderer.height))

    @property
    def scale(self):
        return self.renderer.scale

    # -------------------------------------------------------------- placement
    def _default_position(self):
        left, top, right, bottom = work_area(self.hwnd)
        s = self.scale
        x = right - int(theme.DEFAULT_MARGIN_RIGHT * s) \
            - self.renderer.card_w - self.renderer.margin
        y = top + int((bottom - top) * theme.DEFAULT_TOP_FRACTION) \
            - self.renderer.margin
        return x, y

    def _restore_position(self):
        x, y = self.settings.get("x"), self.settings.get("y")
        if x is None or y is None:
            x, y = self._default_position()
        self.x, self.y = self._clamp(int(x), int(y))

    def _clamp(self, x, y):
        """Keep the card on a real monitor even if the display setup changed."""
        vl, vt, vr, vb = virtual_screen()
        m = self.renderer.margin
        cw, ch = self.renderer.card_w, self.renderer.card_h
        x = max(vl - m, min(x, vr - cw - m))
        y = max(vt - m, min(y, vb - ch - m))
        return x, y

    def _snap(self, x, y):
        left, top, right, bottom = work_area(self.hwnd)
        m = self.renderer.margin
        s = int(SNAP * self.scale)
        cl, ct = x + m, y + m
        cr, cb = cl + self.renderer.card_w, ct + self.renderer.card_h
        gap = int(theme.DEFAULT_MARGIN_RIGHT * self.scale * 0.5)
        if abs(cl - left) < s:
            x = left + gap - m
        elif abs(cr - right) < s:
            x = right - gap - self.renderer.card_w - m
        if abs(ct - top) < s:
            y = top + gap - m
        elif abs(cb - bottom) < s:
            y = bottom - gap - self.renderer.card_h - m
        return x, y

    def _move(self, x, y, save=False):
        self.x, self.y = x, y
        user32.SetWindowPos(self.hwnd, None, x, y, 0, 0,
                            SWP_NOSIZE | SWP_NOACTIVATE)
        if save:
            self.settings["x"], self.settings["y"] = x, y
            self.settings.save()

    def _apply_topmost(self):
        """Put the widget where the chosen layer says it belongs.

        'desktop' is the interesting one: the widget floats above everything
        while you are looking at the desktop, and gets out of the way the
        instant you switch to an app - so it is neither in front of your work
        nor buried behind it.
        """
        layer = self.settings["layer"]
        # Only the explicit "always on top" choice is ever topmost. The desktop
        # layer used to raise itself too, which is what made the widget appear
        # over apps unpredictably - it does not need to, because it is only
        # ever shown when nothing is covering it anyway.
        user32.SetWindowPos(self.hwnd,
                            HWND(HWND_TOPMOST if layer == "top" else HWND_NOTOPMOST),
                            0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        if layer == "top":
            self._stop_desktop_watch()
        else:
            # Both of the other layers have to react to what you switch to.
            self._start_desktop_watch()
        if layer == "normal":
            self._sink_below_foreground()
        self._apply_desktop_visibility()

    def _sink_below_foreground(self):
        """Drop the widget just under the window you are actually using.

        Clearing WS_EX_TOPMOST is not enough on its own: HWND_NOTOPMOST parks a
        window at the *top* of the non-topmost band, so it still floats over
        every app that was already open. This puts it behind the active one.
        """
        fg = user32.GetForegroundWindow()
        if not fg or fg in (self.hwnd, self.hwnd_msg):
            return
        if self.dialog is not None and fg == self.dialog.hwnd:
            return
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(fg, buf, 64)
        if buf.value in DESKTOP_CLASSES:
            return                      # on the desktop: nothing to hide behind
        if user32.GetWindowLongW(fg, -20) & 0x00000008:
            return                      # inserting after a topmost window would
                                        # make us topmost too
        user32.SetWindowPos(self.hwnd, HWND(fg), 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

    # ------------------------------------------------------- 'desktop' layer
    def _desktop_in_front(self):
        """True when the widget's own patch of desktop is not covered.

        Asking "what has the foreground?" is the obvious test and the wrong
        one - Show Desktop leaves the foreground window unchanged, so the
        widget would never come back. What actually matters is whether
        anything is sitting on the rectangle the widget wants to occupy, so
        that is what gets measured.
        """
        m = self.renderer.margin
        left, top = self.x + m, self.y + m
        right = left + self.renderer.card_w
        bottom = top + self.renderer.card_h
        mine = {self.hwnd, self.hwnd_msg}
        if self.dialog is not None and self.dialog.hwnd:
            mine.add(self.dialog.hwnd)
        clear = [True]

        @ENUMPROC
        def visit(h, _):
            if h in mine or not user32.IsWindowVisible(h) or user32.IsIconic(h):
                return True
            buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(h, buf, 64)
            if buf.value in DESKTOP_CLASSES:
                return True
            if _is_cloaked(h):          # UWP keeps invisible ghost windows around
                return True
            r = wintypes.RECT()
            if not user32.GetWindowRect(h, ctypes.byref(r)):
                return True
            if r.right <= r.left or r.bottom <= r.top:
                return True
            if r.left < right and r.right > left and r.top < bottom and r.bottom > top:
                clear[0] = False
                return False            # something covers us; stop looking
            return True

        user32.EnumWindows(visit, 0)
        return clear[0]

    def _apply_desktop_visibility(self):
        """Show/hide for the 'desktop' layer without touching the user's own
        Hide widget choice."""
        if not self.visible or self._holding:
            return
        want = True
        if self.settings["layer"] == "desktop":
            want = self._desktop_in_front()
        showing = bool(user32.IsWindowVisible(self.hwnd))
        if want and not showing:
            user32.ShowWindow(self.hwnd, SW_SHOWNA)
            if self.settings["layer"] == "desktop":
                # Show Desktop raises Progman above every non-topmost window,
                # so a non-topmost widget ends up behind the wallpaper and is
                # never seen. Topmost is the only way to sit ON the desktop.
                # Safe here precisely because this layer hides itself the
                # moment anything covers it, so it can never shadow an app.
                user32.SetWindowPos(self.hwnd, HWND(HWND_TOPMOST), 0, 0, 0, 0,
                                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            self._paint()
        elif not want and showing:
            user32.ShowWindow(self.hwnd, SW_HIDE)

    def _on_foreground_change(self, *_):
        layer = self.settings["layer"]
        if layer == "normal":
            self._sink_below_foreground()
        elif layer == "desktop":
            self._apply_desktop_visibility()

    def _start_desktop_watch(self):
        """Foreground watch, used by both the 'normal' and 'desktop' layers."""
        if self._hook:
            return
        self._hook_proc = WINEVENTPROC(
            lambda *a: self._on_foreground_change())
        user32.SetWinEventHook.restype = ctypes.c_void_p
        self._hook = user32.SetWinEventHook(
            EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_MINIMIZEEND, None,
            self._hook_proc, 0, 0, WINEVENT_OUTOFCONTEXT)

    def _stop_desktop_watch(self):
        if self._hook:
            user32.UnhookWinEvent(ctypes.c_void_p(self._hook))
            self._hook = None
            self._hook_proc = None

    # ------------------------------------------------------------------ paint
    def _compose(self):
        now = time.perf_counter()
        drift = (now - self.t_origin) if self.settings["ambient"] else None
        r = self.renderer

        opacity = 1.0
        if self.intro_t0 is not None:
            t = (now - self.intro_t0) * 1000.0 / theme.INTRO_MS
            if t >= 1.0:
                self.intro_t0 = None
            else:
                opacity = _ease_out(max(0.0, t))

        if self.change_t0 is not None and self.prev_cd is not None:
            t = (now - self.change_t0) * 1000.0 / theme.CHANGE_MS
            if t >= 1.0:
                self.change_t0 = None
                self.prev_cd = None
            else:
                e = _ease_in_out(max(0.0, t))
                rise = theme.CHANGE_RISE
                outgoing = r.frame(self.prev_cd, hover=self.hover,
                                   hero_alpha=max(0.0, 1.0 - e * 1.6),
                                   hero_scale=1.0 + 0.02 * e,
                                   hero_dy=-rise * e, drift=drift)
                incoming = r.frame(self.cd, hover=self.hover,
                                   hero_alpha=min(1.0, max(0.0, e * 1.5 - 0.25)),
                                   hero_scale=theme.CHANGE_SCALE
                                   + (1 - theme.CHANGE_SCALE) * e,
                                   hero_dy=rise * (1 - e), drift=drift)
                out = Image.blend(outgoing, incoming, e)
                if opacity < 0.996:
                    out.putalpha(out.getchannel("A").point(
                        lambda v: int(v * opacity)))
                return out

        return r.frame(self.cd, hover=self.hover, drift=drift, opacity=opacity)

    def _paint(self):
        if not self.visible:
            return
        self.surface.update(self.hwnd, self._compose(), self.x, self.y)

    # ------------------------------------------------------------- animation
    def _start_anim(self):
        if not self.anim_running:
            self.anim_running = True
            user32.SetTimer(self.hwnd, ctypes.c_void_p(TIMER_ANIM), 16, None)

    def _anim_active(self):
        return (self.intro_t0 is not None or self.change_t0 is not None
                or abs(self.hover - self.hover_target) > 0.004)

    def _set_timer_rate(self):
        """60 fps while something is transitioning, else the slow ambient rate."""
        if self._anim_active():
            interval = 16
        elif self.settings["ambient"] and self.visible:
            interval = max(1, int(1000 / theme.DRIFT_FPS))
        else:
            if self.anim_running:
                user32.KillTimer(self.hwnd, ctypes.c_void_p(TIMER_ANIM))
                self.anim_running = False
            return
        user32.SetTimer(self.hwnd, ctypes.c_void_p(TIMER_ANIM), interval, None)
        self.anim_running = True

    def _tick(self):
        now = time.perf_counter()
        if abs(self.hover - self.hover_target) > 0.004:
            t = min(1.0, (now - self.hover_t0) * 1000.0 / theme.HOVER_MS)
            span = self.hover_target - self.hover_from
            self.hover = self.hover_from + span * _ease_out(t)
            if t >= 1.0:
                self.hover = self.hover_target
        self._paint()
        self._set_timer_rate()

    def _set_hover(self, on):
        target = 1.0 if on else 0.0
        if target == self.hover_target:
            return
        self.hover_from = self.hover
        self.hover_target = target
        self.hover_t0 = time.perf_counter()
        self._start_anim()

    # ------------------------------------------------------------ day change
    def _schedule_day_timer(self):
        """Wake at the next local midnight, and no more than every 5 minutes.

        The ceiling is what makes the widget correct after sleep, hibernation or
        a manual clock change without polling every second.
        """
        ms = countdown.ms_until_next_local_midnight() + 750
        ms = max(1000, min(ms, 300000))
        user32.SetTimer(self.hwnd, ctypes.c_void_p(TIMER_DAY), ms, None)

    def _recheck_date(self, animate=True, force=False):
        fresh = countdown.current(self.settings.target_date(),
                                  self.settings.start_date())
        if force or fresh.key() != self.cd.key():
            self.prev_cd = self.cd
            self.cd = fresh
            if animate and self.visible:
                self.change_t0 = time.perf_counter()
                self._start_anim()
            else:
                self.prev_cd = None
            self._update_tray_tip()
            self._paint()
        self._schedule_day_timer()

    # ------------------------------------------------------------------ tray
    def _nid(self, flags=0):
        nid = NOTIFYICONDATA()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATA)
        nid.hWnd = self.hwnd_msg
        nid.uID = 1
        nid.uFlags = flags
        return nid

    def _add_tray(self):
        icon = self.renderer.tray_icon(self.cd, 32)
        if self.hicon:
            user32.DestroyIcon(self.hicon)
        self.hicon = pil_to_hicon(icon)
        nid = self._nid(NIF_MESSAGE | NIF_ICON | NIF_TIP)
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = self.hicon
        nid.szTip = self.cd.tooltip()
        self.tray_added = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))

    def _update_tray_tip(self):
        if not self.tray_added:
            return
        icon = self.renderer.tray_icon(self.cd, 32)
        old = self.hicon
        self.hicon = pil_to_hicon(icon)
        nid = self._nid(NIF_ICON | NIF_TIP)
        nid.hIcon = self.hicon
        nid.szTip = self.cd.tooltip()
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
        if old:
            user32.DestroyIcon(old)

    def _remove_tray(self):
        if self.tray_added:
            nid = self._nid()
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            self.tray_added = False

    # ------------------------------------------------------------------ menu
    def _menu(self):
        menu = user32.CreatePopupMenu()
        chk = lambda on: MF_STRING | (MF_CHECKED if on else 0)  # noqa: E731

        # The thing people actually come to this menu for goes first, and says
        # what it currently is so the menu doubles as a readout.
        target = self.settings.target_date()
        user32.AppendMenuW(menu, MF_STRING, ctypes.c_void_p(ID_DATE),
                           f"Change date…\t{target.strftime('%d %b %Y')}")
        user32.AppendMenuW(menu, MF_SEPARATOR, None, None)

        layouts = user32.CreatePopupMenu()
        for name, label in LAYOUT_LABELS:
            user32.AppendMenuW(layouts, chk(self.settings["layout"] == name),
                               ctypes.c_void_p(ID_LAYOUT[name]), label)
        user32.AppendMenuW(menu, MF_STRING | MF_POPUP, ctypes.c_void_p(layouts),
                           "Layout")

        show = user32.CreatePopupMenu()
        for name, label in LAYER_LABELS:
            user32.AppendMenuW(show, chk(self.settings["layer"] == name),
                               ctypes.c_void_p(ID_LAYER[name]), label)
        user32.AppendMenuW(menu, MF_STRING | MF_POPUP, ctypes.c_void_p(show),
                           "Show")

        sizes = user32.CreatePopupMenu()
        for name, label in (("compact", "Compact"), ("standard", "Standard"),
                            ("large", "Large")):
            user32.AppendMenuW(sizes, chk(self.settings["size"] == name),
                               ctypes.c_void_p(ID_SIZE[name]), label)
        user32.AppendMenuW(menu, MF_STRING | MF_POPUP,
                           ctypes.c_void_p(sizes), "Size")

        user32.AppendMenuW(menu, chk(self.settings["ambient"]),
                           ctypes.c_void_p(ID_AMBIENT), "Ambient glow")
        user32.AppendMenuW(menu, MF_STRING, ctypes.c_void_p(ID_RESET),
                           "Reset position")
        user32.AppendMenuW(menu, MF_SEPARATOR, None, None)
        user32.AppendMenuW(menu, chk(config.run_at_login_enabled()),
                           ctypes.c_void_p(ID_STARTUP), "Start with Windows")
        user32.AppendMenuW(menu, MF_STRING, ctypes.c_void_p(ID_HIDE),
                           "Hide widget" if self.visible else "Show widget")
        user32.AppendMenuW(menu, MF_STRING, ctypes.c_void_p(ID_EXIT), "Exit")
        return menu, (layouts, show, sizes)

    def _show_menu(self):
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        self._holding += 1        # the menu covers the widget; do not vanish
        menu, submenus = self._menu()
        # The menu must belong to a foreground, activatable window or it will
        # not dismiss when you click elsewhere.
        user32.SetForegroundWindow(self.hwnd_msg)
        cmd = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD,
                                    pt.x, pt.y, 0, self.hwnd_msg, None)
        user32.PostMessageW(self.hwnd_msg, 0, 0, 0)
        for sub in submenus:
            user32.DestroyMenu(sub)
        user32.DestroyMenu(menu)
        self._holding -= 1
        if cmd:
            self._command(cmd)
        self._apply_desktop_visibility()

    def _command(self, cmd):
        s = self.settings
        if cmd == ID_DATE:
            self._open_date_dialog()
        elif cmd in ID_LAYOUT.values():
            for name, ident in ID_LAYOUT.items():
                if cmd == ident:
                    self._set_layout(name)
                    break
        elif cmd in ID_LAYER.values():
            for name, ident in ID_LAYER.items():
                if cmd == ident:
                    s["layer"] = name
                    s.save()
                    self._apply_topmost()
                    break
        elif cmd == ID_TOPMOST:
            s["layer"] = "normal" if s["layer"] == "top" else "top"
            s.save()
            self._apply_topmost()
        elif cmd == ID_STARTUP:
            config.set_run_at_login(not config.run_at_login_enabled())
        elif cmd == ID_AMBIENT:
            s["ambient"] = not s["ambient"]
            s.save()
            self.t_origin = time.perf_counter()
            self._paint()
            self._set_timer_rate()
        elif cmd == ID_RESET:
            s.reset_position()
            self._move(*self._clamp(*self._default_position()), save=True)
            self._paint()
        elif cmd == ID_HIDE:
            self._set_visible(not self.visible)
        elif cmd == ID_EXIT:
            user32.DestroyWindow(self.hwnd)
        else:
            for name, ident in ID_SIZE.items():
                if cmd == ident:
                    self._set_size(name)
                    break

    def _open_date_dialog(self):
        """Native calendar picker for the target date. One at a time."""
        if self.dialog is not None:
            user32.SetForegroundWindow(self.dialog.hwnd)
            return

        def accepted(date):
            if date != self.settings.target_date():
                self.settings.set_target_date(date)
                self._recheck_date(force=True)

        def closed():
            self.dialog = None
            self._holding = max(0, self._holding - 1)
            self._apply_desktop_visibility()

        self._holding += 1
        self.dialog = DateDialog(self.hwnd, self.settings.target_date(),
                                 self.renderer.dpi, accepted, closed)
        dlg = self.dialog.show()
        # Always topmost, not just in the "top" layer: the desktop layer also
        # goes topmost while it is showing, and a widget covering its own
        # settings dialog is useless in either case.
        user32.SetWindowPos(dlg, HWND(HWND_TOPMOST), 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        user32.SetForegroundWindow(dlg)

    def _set_visible(self, visible):
        self.visible = visible
        self.settings["hidden"] = not visible
        self.settings.save()
        if visible:
            self.intro_t0 = time.perf_counter()
            user32.ShowWindow(self.hwnd, SW_SHOWNA)
            self._paint()
            self._apply_topmost()
            self._start_anim()
        else:
            self._stop_desktop_watch()
            user32.ShowWindow(self.hwnd, SW_HIDE)
        self._set_timer_rate()

    def _set_size(self, name):
        if name == self.settings["size"]:
            return
        self._reshape("size", name)

    def _set_layout(self, name):
        if name == self.settings["layout"]:
            return
        self._reshape("layout", name)

    def _reshape(self, key, name):
        """Change size or layout, keeping the card's centre where it was."""
        # Keep the card's centre put so the widget does not appear to jump.
        old_cx = self.x + self.renderer.margin + self.renderer.card_w / 2
        old_cy = self.y + self.renderer.margin + self.renderer.card_h / 2
        self.settings[key] = name
        self._build_renderer()
        x = int(old_cx - self.renderer.card_w / 2 - self.renderer.margin)
        y = int(old_cy - self.renderer.card_h / 2 - self.renderer.margin)
        x, y = self._clamp(x, y)
        user32.SetWindowPos(self.hwnd, None, x, y,
                            self.renderer.width, self.renderer.height,
                            SWP_NOACTIVATE)
        self.x, self.y = x, y
        self.settings["x"], self.settings["y"] = x, y
        self.settings.save()
        self.intro_t0 = time.perf_counter()
        self._paint()
        self._start_anim()

    # -------------------------------------------------------------- wndproc
    def _wndproc(self, hwnd, msg, wparam, lparam):
        if hwnd == self.hwnd_msg:
            return self._msg_window(hwnd, msg, wparam, lparam)

        if msg == WM_LBUTTONDOWN:
            pt = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            self.dragging = True
            self.moved_while_dragging = False
            self.drag_dx = pt.x - self.x
            self.drag_dy = pt.y - self.y
            user32.SetCapture(hwnd)
            return 0

        if msg == WM_MOUSEMOVE:
            if not self.tracking_leave:
                tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE,
                                      hwnd, 0)
                user32.TrackMouseEvent(ctypes.byref(tme))
                self.tracking_leave = True
                self._set_hover(True)
            if self.dragging:
                pt = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                nx, ny = pt.x - self.drag_dx, pt.y - self.drag_dy
                if abs(nx - self.x) > 2 or abs(ny - self.y) > 2:
                    self.moved_while_dragging = True
                self._move(nx, ny)
            return 0

        if msg == WM_MOUSELEAVE:
            self.tracking_leave = False
            self._set_hover(False)
            return 0

        if msg == WM_LBUTTONUP:
            if self.dragging:
                self.dragging = False
                user32.ReleaseCapture()
                if self.moved_while_dragging:
                    x, y = self._clamp(*self._snap(self.x, self.y))
                    self._move(x, y, save=True)
            return 0

        if msg == WM_LBUTTONDBLCLK:
            order = ("compact", "standard", "large")
            nxt = order[(order.index(self.settings["size"]) + 1) % len(order)]
            self._set_size(nxt)
            return 0

        if msg == WM_RBUTTONUP:
            self._show_menu()
            return 0

        if msg == WM_SETCURSOR:
            user32.SetCursor(user32.LoadCursorW(None, ARROW_CURSOR))
            return 1

        if msg == WM_TIMER:
            if wparam == TIMER_DAY:
                self._recheck_date()
            elif wparam == TIMER_ANIM:
                self._tick()
            return 0

        if msg in (WM_TIMECHANGE, WM_DISPLAYCHANGE):
            self._move(*self._clamp(self.x, self.y))
            self._recheck_date(animate=False)
            return 0

        if msg == WM_POWERBROADCAST:
            self._recheck_date(animate=False)
            return 1

        if msg == WM_DPICHANGED:
            self._on_dpi_changed(lparam)
            return 0

        if msg == WM_DESTROY:
            self._shutdown()
            user32.PostQuitMessage(0)
            return 0

        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _msg_window(self, hwnd, msg, wparam, lparam):
        if msg == WM_TRAY:
            low = lparam & 0xFFFF
            if low == WM_RBUTTONUP:
                self._show_menu()
            elif low == WM_LBUTTONDBLCLK:
                self._set_visible(not self.visible)
            elif low == WM_LBUTTONUP:
                # Only ever reveals - hiding stays an explicit menu choice, so a
                # stray click cannot make the widget vanish.
                if not self.visible:
                    self._set_visible(True)
            return 0
        if msg == self._show_request:
            self._set_visible(True)
            self._apply_topmost()
            return 0
        if msg == self._taskbar_created:
            # Explorer restarted; our icon went with it.
            self.tray_added = False
            self._add_tray()
            return 0
        if msg == WM_COMMAND:
            self._command(wparam & 0xFFFF)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _on_dpi_changed(self, lparam):
        rect = ctypes.cast(lparam, ctypes.POINTER(wintypes.RECT)).contents
        self._build_renderer()
        x, y = self._clamp(rect.left, rect.top)
        user32.SetWindowPos(self.hwnd, None, x, y,
                            self.renderer.width, self.renderer.height,
                            SWP_NOACTIVATE)
        self.x, self.y = x, y
        self._paint()

    # -------------------------------------------------------------- lifecycle
    def _shutdown(self):
        self._stop_desktop_watch()
        if self.dialog is not None:
            self.dialog.close()
            self.dialog = None
        self._remove_tray()
        if self.hicon:
            user32.DestroyIcon(self.hicon)
            self.hicon = None
        if self.surface:
            self.surface.close()
            self.surface = None
        if self.hwnd_msg:
            user32.DestroyWindow(self.hwnd_msg)
            self.hwnd_msg = None

    def _message_loop(self):
        msg = wintypes.MSG()
        while True:
            got = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if got == 0:
                return int(msg.wParam)
            if got == -1:
                return 1
            dlg = self.dialog
            if dlg is not None and dlg.hwnd:
                # Tab/arrow navigation for the picker, plus Esc and Enter.
                if dlg.handle_key(msg):
                    continue
                if user32.IsDialogMessageW(dlg.hwnd, ctypes.byref(msg)):
                    continue
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


def main():
    from .w32 import set_dpi_awareness
    set_dpi_awareness()
    return WidgetApp().run()
