<#
.SYNOPSIS
    Stop the throwaway test PostgreSQL started by start-test-db.ps1.

.PARAMETER Delete
    Also remove the data directory, discarding all synchronised courses. Without
    it the data survives, so a restart resumes where you left off.

.EXAMPLE
    .\scripts\stop-test-db.ps1
    .\scripts\stop-test-db.ps1 -Delete
#>

param([switch]$Delete)

$ErrorActionPreference = 'Continue'

# See the note in start-test-db.ps1 on why the roots are collected first.
$roots = @()
if ($env:ProgramFiles) { $roots += $env:ProgramFiles }
$x86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
if ($x86) { $roots += $x86 }

$bin = $null
foreach ($version in 18, 17, 16, 15) {
    foreach ($root in $roots) {
        $candidate = Join-Path $root "PostgreSQL\$version\bin"
        if (Test-Path (Join-Path $candidate 'pg_ctl.exe')) { $bin = $candidate; break }
    }
    if ($bin) { break }
}

# Must match start-test-db.ps1 — see the note there on why it lives outside the
# repository.
$dataDir = Join-Path $env:LOCALAPPDATA 'mft-recommender\testdb'

if (-not (Test-Path -LiteralPath $dataDir)) {
    Write-Host "No test cluster found at $dataDir" -ForegroundColor Yellow
    exit 0
}

if ($bin) {
    & (Join-Path $bin 'pg_ctl.exe') -D $dataDir -m fast stop
} else {
    Write-Host "pg_ctl not found; cannot stop cleanly." -ForegroundColor Yellow
}

if ($Delete) {
    Start-Sleep -Seconds 2
    Remove-Item -LiteralPath $dataDir -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath (Join-Path $env:LOCALAPPDATA 'mft-recommender\testdb.log') `
        -Force -ErrorAction SilentlyContinue
    Write-Host "Test cluster deleted." -ForegroundColor Green
} else {
    Write-Host "Stopped. Data kept — re-run start-test-db.ps1 to resume." -ForegroundColor Green
}
