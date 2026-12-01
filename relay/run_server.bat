@echo off
cd /d "%~dp0"
echo Iniciando ATS Dash Server...
echo Deja esta ventana abierta mientras juegas.
echo.
"%~dp0ats-dash-server.exe" --open-browser
echo.
echo El servidor se detuvo.
pause
