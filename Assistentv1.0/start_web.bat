@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py gui.py
) else (
  python gui.py
)
echo.
echo Server stopped. Press any key to close this window.
pause >nul
