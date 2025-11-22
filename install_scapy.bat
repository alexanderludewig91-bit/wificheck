@echo off
echo Installiere scapy fuer Netzwerk-Monitoring...
echo.
echo HINWEIS: Dieses Feature benoetigt Administratorrechte!
echo.
echo Waehle Installations-Methode:
echo 1. Installiere fuer aktuellen Benutzer (empfohlen)
echo 2. Installiere systemweit (benoetigt Admin-Rechte)
echo.
set /p choice="Deine Wahl (1 oder 2): "

if "%choice%"=="2" (
    echo.
    echo Fordere Administratorrechte an...
    powershell -Command "Start-Process cmd -ArgumentList '/c cd /d \"%cd%\" && python -m pip install scapy && pause' -Verb RunAs"
    if %errorlevel% == 0 (
        goto :test_install
    )
    powershell -Command "Start-Process cmd -ArgumentList '/c cd /d \"%cd%\" && py -m pip install scapy && pause' -Verb RunAs"
    if %errorlevel% == 0 (
        goto :test_install
    )
    echo.
    echo Bitte installiere manuell mit Admin-Rechten:
    echo python -m pip install scapy
    pause
    exit /b 1
) else (
    echo.
    echo Installiere fuer aktuellen Benutzer...
    python -m pip install scapy
    if %errorlevel% == 0 (
        goto :test_install
    )
    py -m pip install scapy
    if %errorlevel% == 0 (
        goto :test_install
    )
    python3 -m pip install scapy
    if %errorlevel% == 0 (
        goto :test_install
    )
    echo.
    echo FEHLER: Installation fehlgeschlagen!
    pause
    exit /b 1
)

:test_install
echo.
echo Teste Installation...
python -c "import scapy; print('scapy erfolgreich installiert!')" 2>nul
if %errorlevel% == 0 (
    echo OK: scapy funktioniert!
    goto :success
)

py -c "import scapy; print('scapy erfolgreich installiert!')" 2>nul
if %errorlevel% == 0 (
    echo OK: scapy funktioniert!
    goto :success
)

echo.
echo WARNUNG: scapy wurde installiert, aber kann nicht importiert werden.
echo Versuche es erneut mit: install_scapy.bat
pause
exit /b 1

:success
echo.
echo Installation erfolgreich!
echo.
echo Starte die Anwendung mit: start_admin.bat
pause
exit /b 0

