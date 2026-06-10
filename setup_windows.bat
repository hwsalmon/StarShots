@echo off
REM StarShots — Windows setup script
REM Run once after cloning the repository.
REM Requires Python 3.10+ installed and on PATH.

echo ============================================================
echo  StarShots  ^|  TG-142 Starshot Analysis  ^|  Windows Setup
echo ============================================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found on PATH.
    echo Download from https://www.python.org/downloads/ and re-run.
    pause
    exit /b 1
)

echo Creating virtual environment...
python -m venv .venv
if errorlevel 1 ( echo ERROR creating venv & pause & exit /b 1 )

echo Activating virtual environment...
call .venv\Scripts\activate.bat

echo Installing dependencies...
pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 ( echo ERROR installing requirements & pause & exit /b 1 )

echo.
echo ============================================================
echo  Setup complete!  Run StarShots.bat to launch the app.
echo ============================================================
pause
