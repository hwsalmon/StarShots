@echo off
REM StarShots launcher — double-click to run after setup_windows.bat

cd /d "%~dp0"

REM Prefer the local venv if it exists
if exist ".venv\Scripts\python.exe" (
    .venv\Scripts\python.exe main.py
) else (
    python main.py
)
