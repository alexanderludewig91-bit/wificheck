@echo off
echo WLAN Check wird gestartet...
echo.

REM Versuche verschiedene Python-Befehle
python wifi_check.py >nul 2>&1
if %errorlevel% == 0 (
    exit /b 0
)

py wifi_check.py >nul 2>&1
if %errorlevel% == 0 (
    exit /b 0
)

python3 wifi_check.py >nul 2>&1
if %errorlevel% == 0 (
    exit /b 0
)

echo FEHLER: Python konnte nicht gefunden werden!
echo.
echo Bitte installiere Python von https://www.python.org/downloads/
echo oder fuehre zuerst install.bat aus!
echo.
pause

