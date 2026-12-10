@echo off
cd /d "%~dp0"
if not exist "data\logs" mkdir "data\logs"
set GIT_EXE=C:\Users\moral\AppData\Local\Microsoft\WinGet\Packages\Git.MinGit_Microsoft.Winget.Source_8wekyb3d8bbwe\cmd\git.exe
if not exist "%GIT_EXE%" set GIT_EXE=git

echo [%date% %time%] Sincronizando repo desde GitHub... >> data\logs\portal_inmobiliario.log
"%GIT_EXE%" pull --rebase origin main >> data\logs\portal_inmobiliario.log 2>&1

echo [%date% %time%] Actualizando Portal Inmobiliario desde IP chilena... >> data\logs\portal_inmobiliario.log
.\.venv\Scripts\python.exe src\main.py run --only portal_inmobiliario >> data\logs\portal_inmobiliario.log 2>&1

"%GIT_EXE%" add data\propiedades.db output\dashboard.html output\propiedades.xlsx output\propiedades.csv >> data\logs\portal_inmobiliario.log 2>&1
"%GIT_EXE%" commit -m "Actualizacion Portal Inmobiliario desde IP local Chile" >> data\logs\portal_inmobiliario.log 2>&1
"%GIT_EXE%" pull --rebase -X ours origin main >> data\logs\portal_inmobiliario.log 2>&1
"%GIT_EXE%" push origin main >> data\logs\portal_inmobiliario.log 2>&1
echo [%date% %time%] Listo. >> data\logs\portal_inmobiliario.log
