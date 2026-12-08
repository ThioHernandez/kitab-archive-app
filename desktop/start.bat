@echo off
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
  py -3 server.py
) else (
  where python >nul 2>nul
  if not errorlevel 1 (
    python server.py
  ) else (
    echo Python 3 is required. Install it from https://www.python.org/downloads/ and select "Add Python to PATH".
    pause
  )
)
