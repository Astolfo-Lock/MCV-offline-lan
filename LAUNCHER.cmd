@echo off
setlocal
if exist "%~dp0client\Data\3483670556.f" if exist "%~dp0host\EngineBridge.dll" if exist "%~dp0network-client\ModernCombatVersus.exe" if exist "%~dp0network-client-two\ModernCombatVersus.exe" if exist "%~dp0research\network-client-two-instance-patch.json" goto launch
where python.exe >nul 2>&1
if errorlevel 1 (
    echo Instala Python 3.10 o posterior, marca Add Python to PATH y vuelve a abrir LAUNCHER.cmd.
    pause
    exit /b 1
)
python -B "%~dp0scripts\setup_steam.py"
if errorlevel 1 (
    pause
    exit /b 1
)
:launch
if exist "%~dp0.tools\venv\Scripts\python.exe" set "PATH=%~dp0.tools\venv\Scripts;%PATH%"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\Start-Launcher.ps1"
if errorlevel 1 pause
