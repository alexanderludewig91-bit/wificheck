@echo off
setlocal enabledelayedexpansion

:: Funktion: Finde Python im Benutzer-PATH
set PYTHON_CMD=
where python >nul 2>&1
if %errorlevel% == 0 (
    for /f "delims=" %%i in ('where python') do (
        set PYTHON_CMD=%%i
        goto :found_python
    )
)

where py >nul 2>&1
if %errorlevel% == 0 (
    for /f "delims=" %%i in ('where py') do (
        set PYTHON_CMD=%%i
        goto :found_python
    )
)

where python3 >nul 2>&1
if %errorlevel% == 0 (
    for /f "delims=" %%i in ('where python3') do (
        set PYTHON_CMD=%%i
        goto :found_python
    )
)

:: Versuche Python in bekannten Pfaden zu finden
if exist "%LOCALAPPDATA%\Programs\Python\Python3*\python.exe" (
    for /f "delims=" %%i in ('dir /b /s "%LOCALAPPDATA%\Programs\Python\Python3*\python.exe" 2^>nul') do (
        set PYTHON_CMD=%%i
        goto :found_python
    )
)

if exist "%PROGRAMFILES%\Python3*\python.exe" (
    for /f "delims=" %%i in ('dir /b /s "%PROGRAMFILES%\Python3*\python.exe" 2^>nul') do (
        set PYTHON_CMD=%%i
        goto :found_python
    )
)

if exist "%PROGRAMFILES(X86)%\Python3*\python.exe" (
    for /f "delims=" %%i in ('dir /b /s "%PROGRAMFILES(X86)%\Python3*\python.exe" 2^>nul') do (
        set PYTHON_CMD=%%i
        goto :found_python
    )
)

:: Prüfe ob Admin-Rechte vorhanden sind
net session >nul 2>&1
if %errorlevel% == 0 (
    echo Administratorrechte vorhanden. Suche Python...
    goto :run_with_admin
)

:: Keine Admin-Rechte - Python finden und dann Admin-Rechte anfordern
if not defined PYTHON_CMD (
    echo FEHLER: Python konnte nicht gefunden werden!
    echo.
    echo Bitte installiere Python von https://www.python.org/downloads/
    echo Stelle sicher, dass "Add Python to PATH" aktiviert ist!
    pause
    exit /b 1
)

:found_python
echo Python gefunden: !PYTHON_CMD!
echo.
echo Fordere Administratorrechte an...
echo.

:: Hole Benutzer-PATH für Admin-Kontext
set USER_PATH=%PATH%

:: PowerShell-Script um Admin-Rechte mit korrektem PATH anzufordern
powershell -Command "$env:Path = '%USER_PATH%'; Start-Process -FilePath '!PYTHON_CMD!' -ArgumentList '\"%~dp0wifi_check.py\"' -WorkingDirectory '%~dp0' -Verb RunAs -Wait"
if %errorlevel% == 0 (
    exit /b 0
)

:: Alternative: Verwende cmd mit korrektem PATH
powershell -Command "$env:Path = '%USER_PATH%'; Start-Process cmd -ArgumentList '/k cd /d \"%~dp0\" && \"!PYTHON_CMD!\" wifi_check.py && pause' -Verb RunAs"
if %errorlevel% == 0 (
    exit /b 0
)

echo FEHLER: Konnte Administratorrechte nicht erhalten!
echo.
echo Alternative: Rechtsklick auf diese Datei -> "Als Administrator ausführen"
pause
exit /b 1

:run_with_admin
:: Admin-Rechte vorhanden - Python finden und starten
:: Verwende Benutzer-PATH auch hier
set PATH=%PATH%;%LOCALAPPDATA%\Programs\Python\Python3*;%PROGRAMFILES%\Python3*;%PROGRAMFILES(X86)%\Python3*

python wifi_check.py
if %errorlevel% == 0 (
    exit /b 0
)

py wifi_check.py
if %errorlevel% == 0 (
    exit /b 0
)

python3 wifi_check.py
if %errorlevel% == 0 (
    exit /b 0
)

:: Versuche vollständige Pfade
if exist "%LOCALAPPDATA%\Programs\Python\Python3*\python.exe" (
    for /f "delims=" %%i in ('dir /b /s "%LOCALAPPDATA%\Programs\Python\Python3*\python.exe" 2^>nul') do (
        "%%i" wifi_check.py
        exit /b %errorlevel%
    )
)

echo FEHLER: Python konnte nicht gefunden werden!
echo.
echo Bitte installiere Python von https://www.python.org/downloads/
echo Stelle sicher, dass "Add Python to PATH" aktiviert ist!
pause
exit /b 1

