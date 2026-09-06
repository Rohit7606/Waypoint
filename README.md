# Waypoint — Zero-Cost Desktop Time Awareness 🕰️

<img width="1920" height="1280" alt="Image" src="<HERO_BANNER_URL>" />

[![Python](https://img.shields.io/badge/Python-3.9+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org)
[![Pillow](https://img.shields.io/badge/Pillow-9.0+-2C2D72?style=for-the-badge&logo=python&logoColor=white)](https://python-pillow.org)
[![Win32 API](https://img.shields.io/badge/Win32_API-ctypes-0078D6?style=for-the-badge&logo=windows&logoColor=white)](https://learn.microsoft.com/en-us/windows/win32/)
[![PyInstaller](https://img.shields.io/badge/PyInstaller-Standalone_EXE-FFD43B?style=for-the-badge&logo=python&logoColor=black)](https://pyinstaller.org)
[![Platform](https://img.shields.io/badge/Platform-Windows_11-0078D6?style=for-the-badge&logo=windows11&logoColor=white)](https://www.microsoft.com/windows)
[![Status](https://img.shields.io/badge/Status-Stable-brightgreen?style=for-the-badge)](https://github.com/Rohit7606/Waypoint/releases/latest)

---

## Problem Statement

- **Deadlines lose their weight when they are not visible.** A date living inside a calendar app is a date you have to go looking for. The dates that actually shape a year — an exam, a move, a graduation, a launch — need to be *ambient*, not queried.

- **Desktop widgets cost more than they are worth.** The common answer is an Electron or .NET gadget that idles at 80–200 MB of RAM and wakes the CPU every second to re-render a number that changes once a day. You pay a permanent tax for a glanceable fact.

- **Transparency is usually faked.** Most lightweight widgets use a colour-key chroma cutout, which produces hard fringed edges and breaks the moment the wallpaper behind it changes. Genuine rounded corners, soft shadows and translucency need a real alpha channel — something the standard GUI toolkits do not expose.

- **Always-on-top is a false binary.** A widget that is always topmost eventually covers something you are working in; one that is never topmost is invisible the moment any window opens. Neither is correct all the time, and almost no widget lets you choose.

- There is a critical need for a **Zero-Cost Ambient Widget** that renders with true per-pixel alpha, arbitrates its own z-order intelligently, and consumes literally no CPU while idle.

---

## Project Objective

**Waypoint** is a borderless Windows desktop widget engineered to keep a single important date permanently visible at effectively zero runtime cost.

The platform aims to:
- **True Per-Pixel Alpha Rendering:** Push Pillow-rendered pixels directly to a `WS_EX_LAYERED` window via `UpdateLayeredWindow`, so rounded corners, soft shadow and translucency are genuine — the card picks up the wallpaper behind it rather than sitting on an opaque rectangle.
- **Zero-Idle CPU Architecture:** Repaint only when something actually changes. The day count moves once per day, so the widget sleeps until the next local midnight instead of polling.
- **Three-Mode Layer Arbitration:** Let the user choose between always-visible, always-behind, and desktop-only — with the widget actively re-inserting itself below the foreground window rather than merely dropping its topmost flag.
- **Timezone- and Sleep-Proof Date Maths:** Derive the count from `date.today()` on every recalculation and store nothing, so the number survives DST shifts, hibernation, and manual clock changes.
- **Three Compositions, One Material:** Offer Editorial, Dial and Stacked layouts that share the same surface, typeface and edge falloff — only the composition changes.

---

## Proposed Solution

Waypoint uses a **"Layered Surface" Architecture**. Unlike toolkit-based gadgets that render into an opaque window and simulate transparency with a colour key, this widget composites a single premultiplied BGRA bitmap and hands it straight to the compositor — there is no widget tree, no toolkit, and no per-frame layout pass.

### Architecture & Workflow:

<img width="1672" height="941" alt="Waypoint architecture diagram" src="assets/architecture-diagram.png" />

*High-level system architecture showing the flow from stored settings through date maths and Pillow compositing to the layered Win32 surface*

1. **Settings Load:** `config.py` reads `%APPDATA%\Waypoint\settings.json` — target date, start date, position, size, layout, layer, ambient glow, hidden. Settings written by older builds are migrated automatically.
2. **Date Resolution:** `countdown.py` derives an immutable `Countdown` snapshot from `date.today()` — whole days remaining, weeks, months, and percent elapsed measured from the `start` origin.
3. **Surface Composition:** `render.py` draws the full card in Pillow — card body, specular edge, top-lit gradient number, hairline rule, progress rail or dial ring — into a single RGBA image at the active layout's geometry.
4. **Layered Presentation:** The image is emitted as premultiplied BGRA and pushed to the window with `UpdateLayeredWindow` under `ULW_ALPHA`, giving the surface a real alpha channel rather than a chroma cutout.
5. **Layer Arbitration:** Based on the chosen Show mode —
    * **Always on top:** `HWND_TOPMOST` — permanently visible.
    * **Behind active windows:** topmost cleared *and* the widget explicitly re-inserted below the foreground window on every app switch.
    * **Only when the desktop is in front:** an overlap test against the widget's own rectangle decides visibility, so **Win+D** reveals it rather than hiding it.
6. **Idle:** A timer wakes at the next local midnight, capped at five minutes so the widget recovers promptly after resume. `WM_TIMECHANGE` and power-resume broadcasts also force a recalculation. Between those events the process consumes no CPU.

---

## 🛠️ Technologies Used

### **Rendering Stack**
- **Compositor:** Pillow 9.0+ (RGBA surface composition, gradient fills, text layout)
- **Presentation:** Win32 `UpdateLayeredWindow` with `ULW_ALPHA` and premultiplied `AC_SRC_ALPHA` blending
- **Typography:** Segoe UI Variable, using the real *Light Display* optical-size cut for the number

### **Platform Stack**
- **Language:** Python 3.9+ (no GUI toolkit, no Electron, no .NET)
- **OS Bindings:** `ctypes` directly against `user32` / `gdi32` — bindings confined to `widget/w32.py`
- **Window Styles:** `WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE` — never steals focus, never appears in the taskbar or Alt-Tab
- **Event Sources:** `WM_TIMECHANGE`, `PBT_APMRESUMEAUTOMATIC` / `PBT_APMRESUMESUSPEND`, WinEvent foreground hooks

### **Persistence & Integration**
- **Settings:** JSON at `%APPDATA%\Waypoint\settings.json` with automatic schema migration
- **Startup:** Single value under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`
- **Shell:** Native tray icon with a shared context menu; single-instance guard reveals the running widget instead of duplicating it

### **Build & Tooling**
- **Packaging:** PyInstaller 6.0+ (one-folder for ~0.3 s start, or one-file for a single portable exe)
- **Icon Pipeline:** `tools/make_icon.py` regenerates `assets/countdown.ico` from the widget's own artwork at build time
- **Verification:** `tools/selftest.py` drives the real window with synthetic input

---

## 📸 System Visuals

### 1. Editorial Layout — Default
*Wide and short. The number sits flush left against a hairline rule, followed by a readout column: DAYS REMAINING, the date in sentence case, and a secondary line of weeks / months / percent done. A hairline rail along the lower edge shows how much of the wait is behind you.*

<img width="100%" alt="Editorial Layout" src="<EDITORIAL_SCREENSHOT_URL>" />

### 2. Dial Layout — Progress Without Reading
*Square. The count sits inside a thin ring that closes as the date approaches — progress you can read without reading a number.*

<img width="100%" alt="Dial Layout" src="<DIAL_SCREENSHOT_URL>" />

### 3. Stacked Layout — The Original
*Centred number, DAYS, and date. The same material and typeface as the other two, recomposed vertically.*

<img width="100%" alt="Stacked Layout" src="<STACKED_SCREENSHOT_URL>" />

### 4. Change Date Dialog
*Forgiving free-text parsing with live confirmation — "December 31, 2027 — 483 days away" — so you never have to guess whether it read you correctly.*

<img width="100%" alt="Change Date Dialog" src="<DIALOG_SCREENSHOT_URL>" />

---

## 📦 Installation

### Option 1 — Standalone Executable (Recommended)
Download the latest build from [Releases](https://github.com/Rohit7606/Waypoint/releases/latest) and run:

```
Waypoint.exe
```

The executable is fully self-contained. Python does not need to be installed on the target machine.

### Option 2 — Run From Source
Requires Python 3.9+ on Windows:

```bat
python -m pip install -r requirements.txt
```

Then launch by double-clicking `Waypoint.vbs` (no console window), or run `run.bat`, or `pythonw main.py`.

---

## 🎛️ Usage

### Controls

| Action | Result |
| :--- | :--- |
| Left-click + drag | Move it. Snaps to screen edges; position is remembered. |
| Double-click | Cycle size: compact → standard → large |
| Right-click | Context menu |
| Tray icon, right-click | Same menu |
| Tray icon, click | Brings the widget back if it is hidden |

The context menu leads with **Change date…** (showing the current target beside it), then **Layout**, **Show**, **Size**, **Ambient glow**, **Reset position**, **Start with Windows**, **Hide widget** and **Exit**.

### Changing the Date

Right-click the widget → **Change date…**. The field is forgiving about format — `2027-12-31`, `31 Dec 2027` and `31/12/2027` all work, and slashed dates follow your Windows locale's day/month order. Enter accepts, Esc cancels. The date is stored in settings, so it survives restarts and upgrades.

### The Show Menu — Where It Sits

This is the setting worth knowing about, because there is a real trade-off:

| Mode | Behaviour |
| :--- | :--- |
| **Always on top** *(default)* | Permanently visible — but it does cover whatever is under it. |
| **Behind active windows** | Always present, never in front. It actively drops below whatever window you switch to. |
| **Only when the desktop is in front** | Visible while its patch of desktop is uncovered; hidden the instant an app covers that spot. Never topmost, so it can never appear over an app. |

Only **Always on top** is ever a topmost window. The default is **Always on top**: a countdown you cannot see is not doing its job, and the widget is small and sits out of the way.

---

## 💻 Local Development Setup

### Prerequisites
- Windows 10 / 11
- Python 3.9+
- PyInstaller 6.0+ (only for building the standalone executable)

### 1. Clone the Repository
```bash
git clone https://github.com/Rohit7606/Waypoint.git
cd Waypoint
```

### 2. Install Dependencies
```bat
python -m pip install -r requirements.txt
```

### 3. Run From Source
```bat
pythonw main.py
```

### 4. Run the Self-Test
Drives the real window with synthetic input:
```bat
python tools\selftest.py
```

### 5. Build a Standalone Executable
```bat
python -m pip install pyinstaller
build.bat              REM -> dist\Waypoint\Waypoint.exe   (fast start)
build.bat onefile      REM -> dist\Waypoint.exe            (single file)
```

`build.bat` regenerates `assets\countdown.ico` from the widget's own artwork first. The one-folder build starts in about 0.3 s; the one-file build is a single portable exe but takes a second or two to unpack on launch.

---

## 📊 Project Status

| Domain | Status | Notes |
|:-------|:-------|:------|
| **Layered Rendering Engine** | ✅ **Stable** | True per-pixel alpha via `UpdateLayeredWindow`; premultiplied BGRA path |
| **Layouts** | ✅ **Complete** | Editorial, Dial and Stacked, each at three sizes |
| **Layer Arbitration** | ✅ **Stable** | All three Show modes, including overlap-based desktop detection |
| **Date Engine** | ✅ **Stable** | Timezone-, DST- and hibernation-safe; `WM_TIMECHANGE` and power-resume aware |
| **Change Date Dialog** | ✅ **Complete** | Locale-aware free-text parsing with live confirmation |
| **Persistence** | ✅ **Active** | JSON settings with automatic migration from older builds |
| **Tray Integration** | ✅ **Complete** | Shared context menu, single-instance guard, run-at-login |
| **Standalone Build** | ✅ **Production** | PyInstaller one-folder and one-file targets |
| **Idle Cost** | ✅ **Verified** | 0.00 % CPU at rest across three consecutive 15-second samples |

---

## 🪟 Rendering Methodology

The widget renders deterministically — no toolkit, no widget tree, no per-frame layout pass. A single Pillow image becomes a single Win32 surface.

### Per-Pixel Alpha via Layered Windows

Standard GUI toolkits expose only window-wide opacity or a colour-key cutout. Neither produces a genuine soft shadow. The widget instead creates a layered window and pushes its own bitmap:

```
Window styles: WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE

Pillow RGBA surface
  → img.tobytes("raw", "BGRa")          # premultiplied, as ULW_ALPHA requires
  → BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
  → UpdateLayeredWindow(..., ULW_ALPHA)
```

`WS_EX_LAYERED` gives the pixels a real alpha channel. `WS_EX_NOACTIVATE` means the widget never steals focus, `WS_EX_TOOLWINDOW` keeps it out of the taskbar and Alt-Tab, and clicks in the transparent margin fall through to the desktop.

### The Zero-Idle Timer Model

The displayed value changes exactly once per day, so polling is waste:

```
next_wake = min(local_midnight_after(now), now + 5 minutes)
```

The five-minute cap exists only so the widget recovers promptly after the machine resumes. `WM_TIMECHANGE` and `PBT_APMRESUMEAUTOMATIC` / `PBT_APMRESUMESUSPEND` additionally force an immediate recalculation. With ambient glow off (the default), the widget repaints only when something actually changes, and measures **0.00 % CPU at rest**. Working set is ~40 MB for the built exe, ~33 MB from source. Ambient glow is opt-in and animates at 6 fps for roughly 0.5 % of a 14-core machine — a fair trade if you like the motion, but the default really is free.

### Layer Arbitration

Clearing the topmost flag is not enough. A window that merely stops being topmost is parked at the *top* of the normal band, where it still covers every app that was already open. The **Behind active windows** mode therefore re-inserts the widget below the foreground window explicitly, and does so again on every app switch.

The **desktop** mode tests whether anything actually overlaps the widget's rectangle, rather than which window has focus. That distinction matters: **Show Desktop** (Win+D) does not change the foreground window, so a focus-based check would never bring the widget back. With an overlap test, Win+D reveals it.

### Graceful Degradation of the Secondary Line

Parts that have counted down to zero drop out rather than displaying zeros — the last week reads `98% DONE`, not `0 WEEKS · 0 MONTHS · 98% DONE`. On day one the percent is absent entirely, because "0% DONE" reads as a bug rather than as information. If the column is too narrow for the full line, detail is dropped from the right until it fits.

### Type Floor

Nothing in the Windows 11 type ramp is smaller than Caption at 12px, so nothing here is either. Labels and secondary lines hold a 12px floor in all three layouts; compact Editorial drops the secondary line altogether rather than shrinking below it.

---

## ⚙️ Settings & Project Layout

Settings live at `%APPDATA%\Waypoint\settings.json` — target date, start date, position, size, layout, layer, ambient glow, hidden. Delete the file to reset everything.

`start` is the day the countdown was set — the origin the rail and dial measure progress from, since "how far through am I?" is meaningless without one. It is seeded on first run and moves whenever you change the target, because changing the target restarts the wait.

```
main.py                 entry point
widget/
  app.py                window, input, tray, timers
  render.py             Pillow rendering of the surface
  theme.py              all colours, sizes and timings, per layout
  countdown.py          the date maths
  dialog.py             the native "change date" dialog
  config.py             settings + run-at-login
  w32.py                ctypes bindings for the Win32 APIs used
tools/
  selftest.py           drives the real window with synthetic input
  preview.py            renders design contact sheets
  on_wallpaper.py       composites the widget onto a wallpaper capture
  make_icon.py          builds assets/countdown.ico
```

All visual tokens live in [`widget/theme.py`](widget/theme.py) if you want to retune it.

---

## 🎯 Key Features

- ✅ **True Per-Pixel Alpha:** `UpdateLayeredWindow` with premultiplied BGRA gives genuine rounded corners, soft shadow and translucency — the card picks up the wallpaper behind it instead of sitting on an opaque rectangle.
- ✅ **0.00 % Idle CPU:** Event-driven repainting with a midnight-aligned timer. Three consecutive 15-second samples consumed literally zero CPU-milliseconds.
- ✅ **Three-Mode Layer Arbitration:** Always on top, actively-sinking behind active windows, or desktop-only with overlap-based detection that survives Win+D.
- ✅ **Three Layouts, One Material:** Editorial, Dial and Stacked share the same surface, typeface and edge falloff — only the composition changes.
- ✅ **Sleep- and Timezone-Proof Maths:** The count is derived from `date.today()` on every recalculation and never stored, so it is correct after any amount of sleep, hibernation, DST shift or clock change.
- ✅ **Forgiving Date Entry:** `2027-12-31`, `31 Dec 2027` and `31/12/2027` all parse, following your Windows locale's day/month order, with live confirmation of what was understood.
- ✅ **Honest Degradation:** The secondary line drops zeroed components rather than printing `0 WEEKS · 0 MONTHS`, and drops detail from the right when the column is too narrow.
- ✅ **Focus-Safe by Construction:** `WS_EX_NOACTIVATE` and `WS_EX_TOOLWINDOW` mean the widget never steals focus and never appears in the taskbar or Alt-Tab.
- ✅ **Edge Snapping with Memory:** Drag to move; the widget snaps to screen edges and remembers its position across restarts.
- ✅ **Zero-Dependency Runtime:** Pillow is the only runtime dependency. Everything else is the Windows API through `ctypes` — no Electron, no .NET, no GUI toolkit.
- ✅ **Self-Contained Distribution:** PyInstaller one-folder build starts in ~0.3 s; one-file build is a single portable exe. Neither requires Python on the target machine.

---

<p align="center">
  <strong>Keeping what matters in view — at no cost to the machine.</strong><br>
  Built with ❤️ by Rohit!
</p>
