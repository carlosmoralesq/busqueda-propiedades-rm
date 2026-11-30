@echo off
cd /d "%~dp0"
if not exist "data\logs" mkdir "data\logs"
echo [%date% %time%] Iniciando actualizacion de propiedades RM...
.\.venv\Scripts\python.exe src\main.py run
echo.
echo Listo. Puedes abrir output\dashboard.html o output\propiedades.xlsx
pause
