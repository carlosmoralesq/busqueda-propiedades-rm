@echo off
cd /d "%~dp0"
echo Ejecutando actualizacion manual de Portal Inmobiliario y Yapo hacia GitHub...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\sync_portal_inmobiliario.ps1" -Force
echo.
echo Listo. Revisa data\logs\portal_inmobiliario.log para ver el detalle.
pause
