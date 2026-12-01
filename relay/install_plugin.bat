@echo off
setlocal
net session >nul 2>&1
if errorlevel 1 (
  echo Pidiendo permisos de administrador...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
cd /d "%~dp0"
echo Instalando el plugin de telemetria en American Truck Simulator...
"%~dp0ats-dash-server.exe" --install-plugin
echo.
pause
