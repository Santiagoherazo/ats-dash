@echo off
setlocal
net session >nul 2>&1
if errorlevel 1 (
  echo Pidiendo permisos de administrador...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
echo Abriendo los puertos del servidor en el Firewall de Windows...
netsh advfirewall firewall delete rule name="ATS Dash Server TCP" >nul 2>&1
netsh advfirewall firewall delete rule name="ATS Dash Server UDP" >nul 2>&1
netsh advfirewall firewall add rule name="ATS Dash Server TCP" dir=in action=allow protocol=TCP localport=8765 profile=any
netsh advfirewall firewall add rule name="ATS Dash Server UDP" dir=in action=allow protocol=UDP localport=49321 profile=any
echo.
echo Listo. Si usas otra red, marca la red como "Privada" en Windows.
pause
