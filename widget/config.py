"""Settings persistence + the 'start with Windows' registry entry.

Settings live in %APPDATA%\\Waypoint\\settings.json so the widget comes
back where you left it after a restart.
"""

import json
import os
import sys
import winreg

APP_NAME = "Waypoint"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "Waypoint"

DEFAULTS = {
    "x": None,              # None => place at the default anchor on first run
    "y": None,
    "size": "standard",     # compact | standard | large
    "layout": "editorial",  # editorial | dial | stacked  (see LAYOUTS)
    "target": "2027-06-30",  # ISO date the widget counts to
    "start": None,          # ISO date the countdown was set; drives progress
    "layer": "top",         # top | normal | desktop  (see LAYERS)
    "ambient": False,       # slow drifting highlight; off by default
    "hidden": False,        # widget hidden to tray
}

SIZES = ("compact", "standard", "large")

# How the card is composed:
#   editorial - wide, number flush left, readout column, elapsed rail
#   dial      - square, the count inside a ring that closes as the date nears
#   stacked   - the original centred number / DAYS / date
LAYOUTS = ("editorial", "dial", "stacked")

# How the widget sits against your other windows:
#   top     - always above normal windows. Always visible, but it does cover
#             whatever is underneath it.
#   normal  - an ordinary window. Never in the way, but apps bury it.
#   desktop - shown only while nothing covers its corner of the desktop. Never
#             in the way, but you only see it when the desktop is exposed.
# "top" is the default: a countdown you cannot see is not doing its job.
LAYERS = ("top", "normal", "desktop")


def config_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_NAME)


def config_path():
    return os.path.join(config_dir(), "settings.json")


class Settings(dict):
    def __init__(self):
        super().__init__(DEFAULTS)
        self.load()

    def load(self):
        data = {}
        try:
            with open(config_path(), "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                data = loaded
                for k in DEFAULTS:
                    if k in data:
                        self[k] = data[k]
        except (OSError, ValueError):
            pass
        if self.get("size") not in SIZES:
            self["size"] = "standard"
        if self.get("layout") not in LAYOUTS:
            self["layout"] = "editorial"
        # A partial or malformed position cannot be passed to Win32.
        if not all(type(v) is int and -(2**31) <= v < 2**31
                   for v in (self["x"], self["y"])):
            self["x"] = self["y"] = None
        for key in ("ambient", "hidden"):
            if not isinstance(self[key], bool):
                self[key] = DEFAULTS[key]
        if data.get("layer") not in LAYERS:
            # Migrate settings written before the three-way layer choice.
            self["layer"] = "normal" if data.get("always_on_top") is False else "top"
        return self

    def target_date(self):
        from .countdown import parse_date
        return parse_date(self.get("target"))

    def start_date(self):
        """The day the countdown was set - the origin the progress rail and
        the dial measure from. Seeded on first run."""
        import datetime as _dt
        from .countdown import parse_date
        start = parse_date(self.get("start"), _dt.date.today())
        self["start"] = start.isoformat()
        return start

    def set_target_date(self, date):
        """Changing the target restarts the countdown, so the origin moves
        with it - otherwise the rail would show progress against a wait that
        no longer exists."""
        import datetime as _dt
        self["target"] = date.isoformat()
        self["start"] = _dt.date.today().isoformat()
        self.save()

    def save(self):
        try:
            os.makedirs(config_dir(), exist_ok=True)
            tmp = config_path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(dict(self), fh, indent=2)
            os.replace(tmp, config_path())
        except OSError:
            pass

    def reset_position(self):
        self["x"] = None
        self["y"] = None
        self.save()


# --- run at login ------------------------------------------------------------

def _launch_command():
    """The command Windows should run at login.

    Frozen (PyInstaller) build: the exe itself. Source checkout: pythonw.exe on
    main.py, so no console window flashes up.
    """
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = os.path.join(root, "main.py")
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    exe = pyw if os.path.exists(pyw) else sys.executable
    return f'"{exe}" "{script}"'


def run_at_login_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, RUN_VALUE)
            return bool(value)
    except OSError:
        return False


def set_run_at_login(enabled):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ,
                                  _launch_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False
