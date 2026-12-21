@echo off
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
    py -3 ffmpeg_auto.py
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        echo Python 3 not found. Install Python 3 and add it to PATH.
        pause
        exit /b 1
    )
    python ffmpeg_auto.py
)
if errorlevel 1 pause
