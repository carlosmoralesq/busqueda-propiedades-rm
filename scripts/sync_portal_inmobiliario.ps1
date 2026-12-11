param(
    [switch]$Force
)

$ErrorActionPreference = "Continue"
$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

$LogDir = Join-Path $RootDir "data\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir "portal_inmobiliario.log"
$StampFile = Join-Path $LogDir "last_pi_sync.txt"

function Write-Log($msg) {
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Path $LogFile -Value "[$ts] $msg" -Encoding UTF8
}

# 1. Evitar corridas duplicadas si ya se ejecutó hace menos de 6 horas (salvo -Force)
if (-not $Force -and (Test-Path $StampFile)) {
    try {
        $lastRun = [DateTime]::Parse((Get-Content $StampFile -Raw).Trim())
        $hoursAgo = ((Get-Date) - $lastRun).TotalHours
        if ($hoursAgo -lt 6) {
            Write-Log ("Omitido: ya se sincronizó hace {0:N1}h (< 6h)." -f $hoursAgo)
            exit 0
        }
    } catch {}
}

# 2. Esperar conexión Wi-Fi / Internet al encender el notebook (máx. 60s)
$connected = $false
for ($i = 0; $i -lt 12; $i++) {
    try {
        $null = [System.Net.Dns]::GetHostEntry("www.portalinmobiliario.com")
        $connected = $true
        break
    } catch {
        Start-Sleep -Seconds 5
    }
}
if (-not $connected) {
    Write-Log "Sin conexión a internet tras 60s; se reintentará en el próximo encendido."
    exit 0
}

# 3. Localizar Git y Python del virtualenv
$GitExe = "C:\Users\moral\AppData\Local\Microsoft\WinGet\Packages\Git.MinGit_Microsoft.Winget.Source_8wekyb3d8bbwe\cmd\git.exe"
if (-not (Test-Path $GitExe)) { $GitExe = "git" }
$PyExe = Join-Path $RootDir ".venv\Scripts\python.exe"
$env:GIT_TERMINAL_PROMPT = "0"

Write-Log "Iniciando sincronización automática de Portal Inmobiliario y Yapo..."

& $GitExe pull --rebase origin main 2>&1 | Out-File -FilePath $LogFile -Append -Encoding UTF8
& $PyExe src\main.py run --only portal_inmobiliario,yapo 2>&1 | Out-File -FilePath $LogFile -Append -Encoding UTF8

if ($LASTEXITCODE -eq 0) {
    & $GitExe add data\propiedades.db output\dashboard.html output\propiedades.xlsx output\propiedades.csv 2>&1 | Out-File -FilePath $LogFile -Append -Encoding UTF8
    $diffStatus = & $GitExe diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        $fecha = Get-Date -Format "yyyy-MM-dd HH:mm"
        & $GitExe commit -m "Actualizacion Portal Inmobiliario y Yapo desde notebook ($fecha)" 2>&1 | Out-File -FilePath $LogFile -Append -Encoding UTF8
        & $GitExe pull --rebase -X ours origin main 2>&1 | Out-File -FilePath $LogFile -Append -Encoding UTF8
        & $GitExe push origin main 2>&1 | Out-File -FilePath $LogFile -Append -Encoding UTF8
        if ($LASTEXITCODE -eq 0) {
            (Get-Date).ToString("o") | Set-Content -Path $StampFile -Encoding UTF8
            Write-Log "Sincronización y push completados correctamente."
        } else {
            Write-Log "Error en git push (se reintentará en el próximo encendido)."
        }
    } else {
        (Get-Date).ToString("o") | Set-Content -Path $StampFile -Encoding UTF8
        Write-Log "Sin cambios nuevos en Portal Inmobiliario ni Yapo."
    }
} else {
    Write-Log "Error ejecutando main.py run --only portal_inmobiliario,yapo (exit=$LASTEXITCODE)."
}
