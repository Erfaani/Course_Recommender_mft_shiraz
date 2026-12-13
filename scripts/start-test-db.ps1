<#
.SYNOPSIS
    Start the local test PostgreSQL.

.DESCRIPTION
    Runs an isolated PostgreSQL cluster on port 15432 using the PostgreSQL
    binaries already installed on this machine.

    It does NOT touch any existing cluster and does NOT need your postgres
    password: it initialises its own data directory with the credentials defined
    below, and listens on localhost only.

    Re-running RESUMES an existing cluster, keeping synchronised courses intact.
    Pass -Recreate to start from an empty database, which means synchronising the
    266 courses again.

.PARAMETER Recreate
    Delete the existing cluster and initialise a fresh one. Destroys all data.

.EXAMPLE
    .\scripts\start-test-db.ps1
    .\scripts\start-test-db.ps1 -Recreate
#>

param([switch]$Recreate)

$ErrorActionPreference = 'Stop'

# Below 49152 on purpose. Windows hands out the dynamic range (49152-65535) to
# Hyper-V/Docker in blocks that change on every boot, and a reserved port fails to
# bind with "Permission denied" — which is exactly what happened to 55432.
$port     = 15432
$user     = 'mft'
$password = 'mft_local_test'
$database = 'mft_recommender'

# --- locate the PostgreSQL binaries -----------------------------------------
# Roots are collected into a plain array first: the `${env:ProgramFiles(x86)}`
# brace syntax is a parse error inside a foreach list on Windows PowerShell 5.1.
$roots = @()
if ($env:ProgramFiles) { $roots += $env:ProgramFiles }
$x86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
if ($x86) { $roots += $x86 }

$bin = $null
foreach ($version in 18, 17, 16, 15) {
    foreach ($root in $roots) {
        $candidate = Join-Path $root "PostgreSQL\$version\bin"
        if (Test-Path (Join-Path $candidate 'initdb.exe')) { $bin = $candidate; break }
    }
    if ($bin) { break }
}

if (-not $bin) {
    Write-Host "ERROR: PostgreSQL binaries not found." -ForegroundColor Red
    Write-Host "Install PostgreSQL (any version 15+) from https://www.postgresql.org/download/windows/"
    Write-Host "Only the binaries are needed — the installer's own service is not used."
    exit 1
}
Write-Host "Using PostgreSQL binaries: $bin" -ForegroundColor DarkGray

# The cluster lives under LOCALAPPDATA, not in the repository, for two reasons:
#
#   1. PostgreSQL's native tools resolve paths through the Windows ANSI codepage,
#      so a project path containing non-ASCII characters — this one contains
#      "دسکتاپ" — makes initdb fail with "No such file or directory".
#   2. This project sits inside OneDrive. A live database directory being
#      continuously synced invites file-lock conflicts and corruption.
$dataDir = Join-Path $env:LOCALAPPDATA 'mft-recommender\testdb'
$logFile = Join-Path $env:LOCALAPPDATA 'mft-recommender\testdb.log'
$pwFile  = Join-Path $env:LOCALAPPDATA 'mft-recommender\testdb.pw'

New-Item -ItemType Directory -Force -Path (Split-Path $dataDir -Parent) | Out-Null

# --- create or resume --------------------------------------------------------
if ($Recreate -and (Test-Path -LiteralPath $dataDir)) {
    Write-Host "Removing existing cluster (-Recreate)..." -ForegroundColor Yellow
    & (Join-Path $bin 'pg_ctl.exe') -D $dataDir -m immediate stop 2>$null | Out-Null
    Start-Sleep -Seconds 2
    Remove-Item -LiteralPath $dataDir -Recurse -Force -ErrorAction SilentlyContinue
}

# Resuming keeps the synchronised catalogue, which is worth several minutes of
# crawling the institute's site. Only a genuinely absent cluster is initialised.
$isNewCluster = -not (Test-Path -LiteralPath $dataDir)

if ($isNewCluster) {
    Write-Host "Initialising cluster..." -ForegroundColor Cyan
    $password | Set-Content -LiteralPath $pwFile -Encoding ascii -NoNewline
    try {
        & (Join-Path $bin 'initdb.exe') -D $dataDir -U $user --pwfile=$pwFile `
            -E UTF8 --locale=C --auth-local=trust --auth-host=scram-sha-256 |
            Out-Null
    }
    finally {
        Remove-Item -LiteralPath $pwFile -Force -ErrorAction SilentlyContinue
    }
} else {
    Write-Host "Resuming existing cluster (use -Recreate for a clean one)..." -ForegroundColor DarkGray

    # A cluster killed rather than shut down leaves a stale postmaster.pid, and
    # pg_ctl then refuses to start. Removing it is safe once we have confirmed
    # nothing is actually listening on the port.
    $pidFile = Join-Path $dataDir 'postmaster.pid'
    $listening = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ((Test-Path -LiteralPath $pidFile) -and -not $listening) {
        Write-Host "  clearing stale postmaster.pid" -ForegroundColor DarkGray
        Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
    }
}

# Written once, on creation. Appending on every start would stack duplicate
# blocks in postgresql.conf until the file became unreadable.
if ($isNewCluster) {
    # Loopback only, and durability disabled — this is a disposable test cluster
    # and fsync=off makes the 266-course synchronisation noticeably faster.
    Add-Content -LiteralPath (Join-Path $dataDir 'postgresql.conf') -Value @"

# --- local test cluster overrides ---
port = $port
listen_addresses = 'localhost'
max_connections = 40
shared_buffers = 128MB
fsync = off
synchronous_commit = off
full_page_writes = off
"@
}

Write-Host "Starting on port $port..." -ForegroundColor Cyan
# Started without -w: pg_ctl's wait can hang on Windows even after the server is
# accepting connections, so readiness is polled with pg_isready below instead.
Start-Process -FilePath (Join-Path $bin 'pg_ctl.exe') `
    -ArgumentList @('-D', "`"$dataDir`"", '-l', "`"$logFile`"", '-o', "`"-p $port`"", 'start') `
    -NoNewWindow

$ready = $false
foreach ($attempt in 1..30) {
    Start-Sleep -Seconds 1
    & (Join-Path $bin 'pg_isready.exe') -h localhost -p $port -U $user -q 2>$null
    if ($LASTEXITCODE -eq 0) { $ready = $true; break }
}

if (-not $ready) {
    Write-Host "ERROR: server did not become ready. Log tail:" -ForegroundColor Red
    if (Test-Path -LiteralPath $logFile) { Get-Content -LiteralPath $logFile -Tail 20 }
    exit 1
}

$env:PGPASSWORD = $password

# Check for the database rather than letting createdb fail on an existing one.
# Redirecting a native command's stderr in Windows PowerShell wraps each line in
# an ErrorRecord, which under $ErrorActionPreference='Stop' aborts the script
# even though "already exists" is the expected outcome when resuming.
$exists = & (Join-Path $bin 'psql.exe') -h localhost -p $port -U $user -d postgres -tA `
    -c "SELECT 1 FROM pg_database WHERE datname = '$database'"
if (-not ($exists -and $exists.Trim() -eq '1')) {
    & (Join-Path $bin 'createdb.exe') -h localhost -p $port -U $user $database | Out-Null
    Write-Host "  created database $database" -ForegroundColor DarkGray
}

Write-Host ""
Write-Host "Test database ready." -ForegroundColor Green
Write-Host "  host/port : localhost:$port"
Write-Host "  database  : $database"
Write-Host "  user/pass : $user / $password"

# Report whether the catalogue survived, so it is obvious whether a sync is
# still needed before the app has anything to show.
$courseCount = & (Join-Path $bin 'psql.exe') -h localhost -p $port -U $user -d $database -tA `
    -c "SELECT count(*) FROM courses" 2>$null
if ($LASTEXITCODE -eq 0 -and $courseCount) {
    Write-Host "  courses   : $($courseCount.Trim())"
} else {
    Write-Host "  courses   : (schema not migrated yet)" -ForegroundColor DarkGray
}

Write-Host ""
Write-Host "Stop it with: .\scripts\stop-test-db.ps1" -ForegroundColor DarkGray
