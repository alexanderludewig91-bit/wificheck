@echo off
echo WLAN Check - Installation der benoetigten Pakete
echo.

REM Versuche verschiedene Python-Befehle
python --version >nul 2>&1
if %errorlevel% == 0 (
    echo Verwende: python
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
    goto :check_scapy
)

py --version >nul 2>&1
if %errorlevel% == 0 (
    echo Verwende: py
    py -m pip install --upgrade pip
    py -m pip install -r requirements.txt
    goto :check_scapy
)

python3 --version >nul 2>&1
if %errorlevel% == 0 (
    echo Verwende: python3
    python3 -m pip install --upgrade pip
    python3 -m pip install -r requirements.txt
    goto :check_scapy
)

echo FEHLER: Python konnte nicht gefunden werden!
echo.
echo Bitte installiere Python von https://www.python.org/downloads/
echo Stelle sicher, dass "Add Python to PATH" beim Installieren aktiviert ist!
pause
exit /b 1

:check_scapy
echo.
echo Pruefe scapy Installation...
python -c "import scapy" >nul 2>&1
if %errorlevel% == 0 (
    echo OK: scapy ist installiert
    goto :success
)

py -c "import scapy" >nul 2>&1
if %errorlevel% == 0 (
    echo OK: scapy ist installiert
    goto :success
)

echo.
echo WARNUNG: scapy ist NICHT installiert!
echo.
echo Fuer Netzwerk-Monitoring ist scapy erforderlich.
echo Fuehre install_scapy.bat aus um scapy zu installieren.
echo.
pause

:success
echo.
echo Installation abgeschlossen!
echo.
echo Starte die Anwendung mit: start.bat
echo oder mit: python wifi_check.py
echo.
echo Fuer Netzwerk-Monitoring: start_admin.bat (benoetigt Admin-Rechte)
echo.
pause

