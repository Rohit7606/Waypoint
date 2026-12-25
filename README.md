[![Waypoint for Windows. The Editorial layout shows 297 days until 30 June 2027 and 44% of the wait complete.](docs/assets/waypoint.png)](docs/assets/waypoint.png)

**Waypoint** keeps one date in view on your Windows desktop. It counts down in calendar days, shows **TODAY** when the date arrives, then counts the days since.

[![Windows](docs/assets/windows.svg)](widget/w32.py)
[![Python](docs/assets/python.svg)](main.py)
[![Pillow](docs/assets/pillow.svg)](requirements.txt)
[![PyInstaller](docs/assets/build.svg)](build.bat)

[Get started](#get-started) · [Layouts](#layouts) · [How it works](#how-it-works) · [Build and test](#build-and-test)

## Get started

On Windows with Python 3.12, open PowerShell in the project folder. Install Pillow and launch the widget.

```powershell
python -m pip install -r requirements.txt
python main.py
```

Right-click the widget or its tray icon and choose **Change date…**. Enter a date such as `2027-06-30`, check the preview and select **Set**. For subsequent launches without a console, double-click `run.bat` with the same Python installation on your PATH.

- **Position** — Drag the widget into place. Double-click to cycle through three sizes.
- **Show** — Keep it on top, behind active windows or visible only when its part of the desktop is clear.
- **Tray** — Hide the widget and click its tray icon to bring it back. Choose **Start with Windows** to launch at sign-in.

## Layouts

Choose **Layout** from the right-click menu. The examples use the same target date so you can compare the space each layout takes.

### Editorial and Dial

Editorial pairs the date with a progress bar. Dial shows the same elapsed time as a ring around the day count.

[![Compact, standard and large Editorial cards above three Dial widgets, all showing 297 days remaining](docs/assets/layouts.png)](docs/assets/layouts.png)

<details>
<summary><strong>Stacked layout and sizes</strong></summary>

### Stacked

Stacked centres the number above the date. Compare the compact, standard and large sizes before choosing a spot on your desktop.

[![Three sizes of the Stacked widget with the day count above the target date](docs/assets/sizes.png)](docs/assets/sizes.png)

</details>

## How it works

[Countdown](widget/countdown.py) compares the target with the computer’s local date. Changing the target starts a new progress interval. Waypoint checks the date at least every five minutes while running, schedules a check just after midnight and responds to clock changes and wake events.

[Pillow](widget/render.py) draws the card. [Win32](widget/w32.py) displays it as a transparent window through Python’s `ctypes`. The [animation timer](widget/app.py) stops when transitions finish unless ambient glow is active.

Waypoint works offline. It saves [settings](widget/config.py) in `%APPDATA%\Waypoint\settings.json`. The optional sign-in setting uses the current user’s Windows Run key.

## Build and test

```powershell
python -m unittest tools.test_countdown
python tools\selftest.py
python -m pip install pyinstaller
.\build.bat
```

The [desktop test](tools/selftest.py) briefly opens real windows and uses temporary settings. The build creates `dist\Waypoint\Waypoint.exe`. Keep the folder together, or run `.\build.bat onefile` for a single executable.
