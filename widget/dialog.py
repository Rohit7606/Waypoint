"""A small native dialog for choosing the countdown date.

Stock Win32 controls, so keyboard navigation, IME and screen readers all work
for free.

It deliberately does *not* use SysDateTimePick32. That control has no dark mode
in comctl32, and a white field in an otherwise black dialog reads as a bug. A
plain edit box does theme, so the field is forgiving free text instead: it
accepts ISO, spelled months and slashed forms, reads the user's locale to
settle day/month order, and echoes back what it understood on every keystroke -
which makes the input self-explanatory without needing a calendar popup.
"""

import ctypes
import datetime as _dt
from ctypes import wintypes

# Share w32's library handles: prototypes are set once, there, and a second
# WinDLL object would silently lose them (handles then overflow c_int).
from .w32 import ARROW_CURSOR, WNDCLASSEX, WNDPROC, gdi32, kernel32, user32

uxtheme = ctypes.WinDLL("uxtheme", use_last_error=True)
try:
    dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
except OSError:
    dwmapi = None

CLASS_NAME = "WaypointDateDialog"

WS_OVERLAPPED = 0x00000000
WS_CAPTION = 0x00C00000
WS_SYSMENU = 0x00080000
WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_TABSTOP = 0x00010000
WS_GROUP = 0x00020000
WS_BORDER = 0x00800000
WS_EX_DLGMODALFRAME = 0x00000001
WS_EX_CONTROLPARENT = 0x00010000

BS_DEFPUSHBUTTON = 0x0001
BS_PUSHBUTTON = 0x0000
SS_LEFT = 0x0000
ES_AUTOHSCROLL = 0x0080

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_SETFONT = 0x0030
WM_CTLCOLOREDIT = 0x0133
WM_CTLCOLORBTN = 0x0135
WM_CTLCOLORDLG = 0x0136
WM_CTLCOLORSTATIC = 0x0138
WM_KEYDOWN = 0x0100
WM_THEMECHANGED = 0x031A

EM_SETSEL = 0x00B1
EN_CHANGE = 0x0300

SPI_GETNONCLIENTMETRICS = 0x0029
SM_CYCAPTION = 4

IDOK, IDCANCEL = 1, 2
ID_FIELD, ID_PREVIEW = 100, 101
VK_ESCAPE, VK_RETURN = 0x1B, 0x0D

LOCALE_USER_DEFAULT = 0x0400
LOCALE_IDATE = 0x0021

# Dark palette, matched to the widget's own material.
BG = (0x1C, 0x1D, 0x21)
FIELD = (0x2A, 0x2C, 0x31)
FG = (0xE8, 0xEA, 0xEE)
DIM = (0x9A, 0xA1, 0xAC)
WARN = (0xE0, 0xA0, 0x86)


def _colorref(rgb):
    return rgb[0] | (rgb[1] << 8) | (rgb[2] << 16)


# --- date parsing -----------------------------------------------------------

def _day_first():
    """Does this user's locale write the day before the month?"""
    buf = ctypes.create_unicode_buffer(8)
    try:
        if kernel32.GetLocaleInfoW(LOCALE_USER_DEFAULT, LOCALE_IDATE, buf, 8):
            return buf.value.strip() == "1"      # 0=MDY, 1=DMY, 2=YMD
    except Exception:
        pass
    return True


_SPELLED = ("%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y", "%d-%b-%Y")


def parse_typed_date(text):
    """Parse a human-typed date, or return None.

    Deliberately generous: people type '2027-06-30', '30 Jun 2027' and
    '30/06/2027' and all three should mean the same thing. Ambiguous slashed
    forms follow the user's own locale order.
    """
    text = (text or "").strip()
    if not text:
        return None
    try:
        return _dt.date.fromisoformat(text)
    except ValueError:
        pass
    cleaned = text.replace("-", "/").replace(".", "/")
    numeric = ("%d/%m/%Y", "%m/%d/%Y") if _day_first() else ("%m/%d/%Y", "%d/%m/%Y")
    for fmt in numeric + ("%Y/%m/%d",):
        try:
            return _dt.datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    tidy = " ".join(text.replace(",", " ").split())
    for fmt in _SPELLED:
        try:
            return _dt.datetime.strptime(tidy, fmt).date()
        except ValueError:
            continue
    return None


# --- structures -------------------------------------------------------------

class LOGFONT(ctypes.Structure):
    _fields_ = [("lfHeight", wintypes.LONG), ("lfWidth", wintypes.LONG),
                ("lfEscapement", wintypes.LONG), ("lfOrientation", wintypes.LONG),
                ("lfWeight", wintypes.LONG), ("lfItalic", wintypes.BYTE),
                ("lfUnderline", wintypes.BYTE), ("lfStrikeOut", wintypes.BYTE),
                ("lfCharSet", wintypes.BYTE), ("lfOutPrecision", wintypes.BYTE),
                ("lfClipPrecision", wintypes.BYTE), ("lfQuality", wintypes.BYTE),
                ("lfPitchAndFamily", wintypes.BYTE),
                ("lfFaceName", wintypes.WCHAR * 32)]


class NONCLIENTMETRICS(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("iBorderWidth", ctypes.c_int),
                ("iScrollWidth", ctypes.c_int), ("iScrollHeight", ctypes.c_int),
                ("iCaptionWidth", ctypes.c_int), ("iCaptionHeight", ctypes.c_int),
                ("lfCaptionFont", LOGFONT), ("iSmCaptionWidth", ctypes.c_int),
                ("iSmCaptionHeight", ctypes.c_int), ("lfSmCaptionFont", LOGFONT),
                ("iMenuWidth", ctypes.c_int), ("iMenuHeight", ctypes.c_int),
                ("lfMenuFont", LOGFONT), ("lfStatusFont", LOGFONT),
                ("lfMessageFont", LOGFONT), ("iPaddedBorderWidth", ctypes.c_int)]


user32.SetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.SetFocus.restype = wintypes.HWND
user32.SetFocus.argtypes = [wintypes.HWND]
user32.EnableWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT,
                                         ctypes.c_void_p, wintypes.UINT]
user32.SendMessageW.restype = ctypes.c_longlong
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                ctypes.c_ulonglong, ctypes.c_longlong]
gdi32.CreateFontIndirectW.restype = wintypes.HFONT
gdi32.CreateFontIndirectW.argtypes = [ctypes.POINTER(LOGFONT)]
gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
gdi32.SetBkColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
gdi32.SetTextColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
uxtheme.SetWindowTheme.argtypes = [wintypes.HWND, wintypes.LPCWSTR,
                                   wintypes.LPCWSTR]
kernel32.GetLocaleInfoW.argtypes = [wintypes.DWORD, wintypes.DWORD,
                                    wintypes.LPWSTR, ctypes.c_int]

_registered = False


def _enable_process_dark_mode():
    """Ask uxtheme for dark common controls. Undocumented, so best-effort."""
    try:
        ux = ctypes.WinDLL("uxtheme")
        set_preferred = ux[135]               # SetPreferredAppMode
        set_preferred.argtypes = [ctypes.c_int]
        set_preferred.restype = ctypes.c_int
        set_preferred(2)                      # ForceDark
        ux[136]()                             # FlushMenuThemes
        return True
    except Exception:
        return False


def _allow_dark_window(hwnd):
    try:
        allow = ctypes.WinDLL("uxtheme")[133]  # AllowDarkModeForWindow
        allow.argtypes = [wintypes.HWND, ctypes.c_bool]
        allow.restype = ctypes.c_bool
        allow(wintypes.HWND(hwnd), True)
        return True
    except Exception:
        return False


def _dark_titlebar(hwnd):
    if dwmapi is None:
        return
    for attr in (20, 19):                     # 20 on current Windows, 19 on old
        try:
            val = ctypes.c_int(1)
            if dwmapi.DwmSetWindowAttribute(
                    wintypes.HWND(hwnd), ctypes.c_uint(attr),
                    ctypes.byref(val), ctypes.sizeof(val)) == 0:
                return
        except Exception:
            pass


class DateDialog:
    """Modeless date chooser. `on_accept(date)` fires when the user hits Set."""

    def __init__(self, owner, initial, dpi, on_accept, on_close=None):
        self.owner = owner
        self.initial = initial
        self.date = initial
        self.valid = True
        self.on_accept = on_accept
        self.on_close = on_close
        self.scale = max(1.0, dpi / 96.0)
        self.hwnd = None
        self.field = None
        self.preview = None
        self.hint = None
        self.ok = None
        self.hfont = None
        self.hfont_small = None
        self.dark = _enable_process_dark_mode()
        self.brush = gdi32.CreateSolidBrush(_colorref(BG))
        self.field_brush = gdi32.CreateSolidBrush(_colorref(FIELD))
        self._proc = WNDPROC(self._wndproc)

    def _s(self, v):
        return int(round(v * self.scale))

    def _fonts(self):
        ncm = NONCLIENTMETRICS()
        ncm.cbSize = ctypes.sizeof(NONCLIENTMETRICS)
        if user32.SystemParametersInfoW(SPI_GETNONCLIENTMETRICS,
                                        ctypes.sizeof(NONCLIENTMETRICS),
                                        ctypes.byref(ncm), 0):
            lf = ncm.lfMessageFont
            lf.lfHeight = -self._s(11)
            self.hfont = gdi32.CreateFontIndirectW(ctypes.byref(lf))
            small = NONCLIENTMETRICS.from_buffer_copy(ncm).lfMessageFont
            small.lfHeight = -self._s(9)
            self.hfont_small = gdi32.CreateFontIndirectW(ctypes.byref(small))

    def _register(self):
        global _registered
        if _registered:
            return
        wc = WNDCLASSEX()
        wc.cbSize = ctypes.sizeof(WNDCLASSEX)
        wc.style = 0
        wc.lpfnWndProc = ctypes.cast(self._proc, ctypes.c_void_p)
        wc.hInstance = kernel32.GetModuleHandleW(None)
        wc.hCursor = user32.LoadCursorW(None, ARROW_CURSOR)
        wc.hbrBackground = self.brush
        wc.lpszClassName = CLASS_NAME
        if not user32.RegisterClassExW(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())
        _registered = True

    def show(self):
        self._fonts()
        self._register()
        w = self._s(340)
        h = self._s(206) + user32.GetSystemMetrics(SM_CYCAPTION)
        ox, oy = self._centre_on_owner(w, h)
        self.hwnd = user32.CreateWindowExW(
            WS_EX_DLGMODALFRAME | WS_EX_CONTROLPARENT, CLASS_NAME,
            "Countdown date", WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU,
            ox, oy, w, h, None, None, kernel32.GetModuleHandleW(None), None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        if self.dark:
            _allow_dark_window(self.hwnd)
        _dark_titlebar(self.hwnd)
        self._build_controls()
        user32.ShowWindow(self.hwnd, 1)
        user32.SetForegroundWindow(self.hwnd)
        user32.SetFocus(self.field)
        return self.hwnd

    def _centre_on_owner(self, w, h):
        r = wintypes.RECT()
        if self.owner and user32.GetWindowRect(self.owner, ctypes.byref(r)):
            return (r.left + (r.right - r.left - w) // 2,
                    r.top + (r.bottom - r.top - h) // 2)
        return ((user32.GetSystemMetrics(0) - w) // 2,
                (user32.GetSystemMetrics(1) - h) // 2)

    def _mk(self, cls, text, style, x, y, w, h, ident, font=None):
        hwnd = user32.CreateWindowExW(
            0, cls, text, WS_CHILD | WS_VISIBLE | style,
            self._s(x), self._s(y), self._s(w), self._s(h),
            self.hwnd, ctypes.c_void_p(ident),
            kernel32.GetModuleHandleW(None), None)
        handle = font if font is not None else self.hfont
        user32.SendMessageW(hwnd, WM_SETFONT, handle or 0, 1)
        if self.dark:
            try:
                _allow_dark_window(hwnd)
                theme = "DarkMode_Explorer" if cls == "Button" else "DarkMode_CFD"
                uxtheme.SetWindowTheme(hwnd, theme, None)
                user32.SendMessageW(hwnd, WM_THEMECHANGED, 0, 0)
            except Exception:
                pass
        return hwnd

    def _build_controls(self):
        self._mk("Static", "Count down to", SS_LEFT, 20, 16, 300, 18, 0)
        self.field = self._mk(
            "Edit", self.initial.isoformat(),
            WS_TABSTOP | WS_GROUP | WS_BORDER | ES_AUTOHSCROLL,
            20, 40, 300, 28, ID_FIELD)
        user32.SendMessageW(self.field, EM_SETSEL, 0, -1)

        slashed = "31/12/2027" if _day_first() else "12/31/2027"
        self.hint = self._mk("Static",
                             f"2027-12-31    ·    31 Dec 2027    ·    {slashed}",
                             SS_LEFT, 20, 76, 300, 16, 0, self.hfont_small)
        self.preview = self._mk("Static", "", SS_LEFT, 20, 100, 300, 30,
                                ID_PREVIEW, self.hfont_small)
        self.ok = self._mk("Button", "Set", WS_TABSTOP | BS_DEFPUSHBUTTON,
                           168, 138, 72, 28, IDOK)
        self._mk("Button", "Cancel", WS_TABSTOP | BS_PUSHBUTTON,
                 248, 138, 72, 28, IDCANCEL)
        self._refresh_preview()

    # ------------------------------------------------------------------ logic
    def _text(self):
        buf = ctypes.create_unicode_buffer(96)
        user32.GetWindowTextW(self.field, buf, 96)
        return buf.value

    def _read_picker(self):
        """The date currently typed, or None if it does not parse."""
        return parse_typed_date(self._text())

    def _refresh_preview(self):
        parsed = self._read_picker()
        self.valid = parsed is not None
        if parsed is None:
            text = "Not a date I recognise"
        else:
            self.date = parsed
            delta = (parsed - _dt.date.today()).days
            pretty = f"{parsed.strftime('%B')} {parsed.day}, {parsed.year}"
            if delta > 0:
                text = f"{pretty} — {delta:,} day{'s' if delta != 1 else ''} away"
            elif delta == 0:
                text = f"{pretty} — that is today"
            else:
                text = f"{pretty} — {-delta:,} day{'s' if delta != -1 else ''} ago"
        user32.SetWindowTextW(self.preview, text)
        user32.EnableWindow(self.ok, self.valid)

    def _accept(self):
        parsed = self._read_picker()
        if parsed is None:
            user32.MessageBeep(0)
            user32.SetFocus(self.field)
            user32.SendMessageW(self.field, EM_SETSEL, 0, -1)
            return False
        self.date = parsed
        self.on_accept(parsed)
        self.close()
        return True

    def close(self):
        if self.hwnd:
            user32.DestroyWindow(self.hwnd)

    def _cleanup(self):
        for f in (self.hfont, self.hfont_small):
            if f:
                try:
                    gdi32.DeleteObject(wintypes.HGDIOBJ(f))
                except Exception:
                    pass
        self.hfont = self.hfont_small = None
        self.hwnd = None
        if self.on_close:
            self.on_close()

    # --------------------------------------------------------------- wndproc
    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_CTLCOLOREDIT and self.dark:
            gdi32.SetBkColor(wintypes.HDC(wparam), _colorref(FIELD))
            gdi32.SetTextColor(wintypes.HDC(wparam), _colorref(FG))
            return self.field_brush

        if msg in (WM_CTLCOLORDLG, WM_CTLCOLORSTATIC, WM_CTLCOLORBTN):
            if self.dark:
                gdi32.SetBkColor(wintypes.HDC(wparam), _colorref(BG))
                if lparam == self.preview:
                    colour = FG if self.valid else WARN
                elif lparam == self.hint:
                    colour = DIM
                else:
                    colour = FG
                gdi32.SetTextColor(wintypes.HDC(wparam), _colorref(colour))
                return self.brush
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        if msg == WM_COMMAND:
            ident = wparam & 0xFFFF
            if ident == ID_FIELD and (wparam >> 16) == EN_CHANGE:
                self._refresh_preview()
                return 0
            if ident == IDOK:
                self._accept()
                return 0
            if ident == IDCANCEL:
                self.close()
                return 0

        if msg == WM_CLOSE:
            self.close()
            return 0

        if msg == WM_DESTROY:
            self._cleanup()
            return 0

        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def handle_key(self, msg):
        """Esc and Enter, since this is a plain window rather than a real dialog."""
        if msg.message == WM_KEYDOWN:
            if msg.wParam == VK_ESCAPE:
                self.close()
                return True
            if msg.wParam == VK_RETURN:
                self._accept()
                return True
        return False
