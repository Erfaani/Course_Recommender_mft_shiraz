<#
.SYNOPSIS
    Start the whole project (database + backend + frontend) in ONE window.

.DESCRIPTION
    1. Starts the local test PostgreSQL (scripts\start-test-db.ps1)
    2. Applies migrations and seeds starter data
    3. Runs the Django backend on http://localhost:8000
    4. Runs the Next.js frontend on http://localhost:3100 and opens the browser

    Output of the backend and frontend is shown in this same window.
    Press Ctrl+C (or close the window) to stop everything.

.PARAMETER NoBrowser
    Don't open the browser automatically.

.PARAMETER KeepDb
    Leave the database running when you stop.

.EXAMPLE
    .\run.ps1
#>

param(
    [switch]$NoBrowser,
    [switch]$KeepDb,
    [int]$FrontendPort = 3100,
    [int]$BackendPort = 8000
)

$ErrorActionPreference = 'Stop'
$root     = $PSScriptRoot
$backend  = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$python   = Join-Path $backend '.venv\Scripts\python.exe'

function Write-Step($text) { Write-Host "`n==> $text" -ForegroundColor Cyan }

function Test-PortBusy([int]$port) {
    [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

function Stop-Tree($proc) {
    if ($proc -and -not $proc.HasExited) {
        & taskkill.exe /PID $proc.Id /T /F 2>$null | Out-Null
    }
}

# --- pre-flight ---------------------------------------------------------------
if (-not (Test-Path (Join-Path $root '.env'))) {
    Write-Host "ERROR: .env not found. Copy .env.example to .env and fill it in first." -ForegroundColor Red
    exit 1
}
if (-not (Test-Path $python)) {
    Write-Step "Creating backend virtualenv (first run only)"
    & py -3.12 -m venv (Join-Path $backend '.venv')
    & $python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
    & $python -m pip install -r (Join-Path $backend 'requirements-dev.txt')
}
if (-not (Test-Path (Join-Path $frontend 'node_modules'))) {
    Write-Step "Installing frontend packages (first run only)"
    Push-Location $frontend; try { & npm.cmd install } finally { Pop-Location }
}
foreach ($p in $BackendPort, $FrontendPort) {
    if (Test-PortBusy $p) {
        Write-Host "ERROR: port $p is already in use. Is the project already running?" -ForegroundColor Red
        exit 1
    }
}

$backendProc  = $null
$frontendProc = $null

try {
    # --- database -------------------------------------------------------------
    Write-Step "Starting database"
    & (Join-Path $root 'scripts\start-test-db.ps1')
    if ($LASTEXITCODE -ne 0) { throw "Database failed to start." }

    # --- backend --------------------------------------------------------------
    Write-Step "Migrating + seeding"
    Push-Location $backend
    try {
        & $python manage.py migrate --noinput
        if ($LASTEXITCODE -ne 0) { throw "migrate failed." }
        & $python manage.py seed_data
        if ($LASTEXITCODE -ne 0) { throw "seed_data failed." }
    } finally { Pop-Location }

    Write-Step "Starting backend  -> http://localhost:$BackendPort"
    $backendProc = Start-Process -FilePath $python `
        -ArgumentList @('manage.py', 'runserver', "127.0.0.1:$BackendPort") `
        -WorkingDirectory $backend -NoNewWindow -PassThru

    # --- frontend -------------------------------------------------------------
    Write-Step "Starting frontend -> http://localhost:$FrontendPort"
    $env:INTERNAL_API_URL = "http://127.0.0.1:$BackendPort"
    $frontendProc = Start-Process -FilePath 'npm.cmd' `
        -ArgumentList @('run', 'dev', '--', '--port', "$FrontendPort") `
        -WorkingDirectory $frontend -NoNewWindow -PassThru

    # --- wait until both servers answer, then open the browser ---------------
    # The backend loads the embedding model before it listens, so it is often
    # ready after the frontend.
    $url = "http://localhost:$FrontendPort"
    $health = "http://127.0.0.1:$BackendPort/health"
    $up = $false
    $frontendUp = $false
    foreach ($i in 1..180) {
        Start-Sleep -Seconds 1
        if ($frontendProc.HasExited) { throw "Frontend exited unexpectedly." }
        if ($backendProc.HasExited)  { throw "Backend exited unexpectedly." }
        try {
            if (-not $frontendUp) {
                Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 60 | Out-Null
                $frontendUp = $true
            }
            Invoke-WebRequest -Uri $health -UseBasicParsing -TimeoutSec 5 | Out-Null
            $up = $true; break
        } catch { }
    }

    Write-Host ""
    if ($up) {
        Write-Host "======================================================" -ForegroundColor Green
        Write-Host "  Project is running:  $url" -ForegroundColor Green
        Write-Host "  API:                 http://localhost:$BackendPort" -ForegroundColor Green
        Write-Host "  Press Ctrl+C to stop everything." -ForegroundColor Green
        Write-Host "======================================================" -ForegroundColor Green
        if (-not $NoBrowser) { Start-Process $url }
    } else {
        Write-Host "Servers didn't answer within 3 minutes; check the log above." -ForegroundColor Yellow
    }

    # Keep the window alive while both servers run.
    while (-not $backendProc.HasExited -and -not $frontendProc.HasExited) {
        Start-Sleep -Seconds 1
    }
    Write-Host "`nA server stopped; shutting the rest down." -ForegroundColor Yellow
}
catch {
    Write-Host "`nERROR: $_" -ForegroundColor Red
}
finally {
    Write-Host "`nStopping..." -ForegroundColor DarkGray
    Stop-Tree $frontendProc
    Stop-Tree $backendProc
    if (-not $KeepDb) {
        & (Join-Path $root 'scripts\stop-test-db.ps1') | Out-Null
    }
    Write-Host "Stopped." -ForegroundColor DarkGray
}
