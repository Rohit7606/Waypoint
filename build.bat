@echo off
REM Build a standalone Waypoint executable.
REM
REM   build.bat            -> dist\Waypoint\Waypoint.exe  (fast start)
REM   build.bat onefile    -> dist\Waypoint.exe           (single file)
REM
REM Needs PyInstaller once:  python -m pip install pyinstaller

setlocal
cd /d "%~dp0"

set MODE=--onedir
if /i "%~1"=="onefile" set MODE=--onefile

REM Use the checked-in icon so builds leave the source tree unchanged.
echo Building (%MODE%)...
python -m PyInstaller ^
  %MODE% ^
  --noconsole ^
  --name Waypoint ^
  --icon assets\countdown.ico ^
  --exclude-module numpy ^
  --exclude-module tkinter ^
  --exclude-module unittest ^
  --exclude-module pydoc ^
  --exclude-module doctest ^
  --exclude-module email ^
  --exclude-module http ^
  --exclude-module xml ^
  --exclude-module PIL.ImageQt ^
  --exclude-module PIL.ImageTk ^
  --noconfirm ^
  --clean ^
  main.py || goto :err

echo.
echo Done. Executable is in the dist folder.
goto :eof

:err
echo.
echo Build failed.
exit /b 1
