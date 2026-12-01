# One-command (re)load on Windows PowerShell: start the stack, load the GeoPackage into PostGIS, configure GeoServer.
# Usage (from this folder):  powershell -ExecutionPolicy Bypass -File .\load.ps1
$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot

function New-Secret([int]$n = 32) {
  $chars = [char[]]'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'
  $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
  $bytes = New-Object byte[] ($n * 4)
  $rng.GetBytes($bytes)
  -join (0..($n - 1) | ForEach-Object { $chars[[BitConverter]::ToUInt32($bytes, $_ * 4) % $chars.Length] })
}

if (-not (Test-Path '.env')) {
  Write-Host 'Creating .env with random passwords'
  $lines = Get-Content '.env.example' | ForEach-Object {
    if ($_ -match '^(POSTGRES_PASSWORD|GS_DB_PASSWORD|GEOSERVER_ADMIN_PASSWORD)=') { "$($Matches[1])=$(New-Secret)" } else { $_ }
  }
  # LF line endings, no BOM, so the same .env works on Linux
  [System.IO.File]::WriteAllText((Join-Path $PSScriptRoot '.env'), (($lines -join "`n") + "`n"), (New-Object System.Text.UTF8Encoding $false))
}

function Invoke-Step([string]$label, [scriptblock]$cmd) {
  Write-Host "== $label"
  & $cmd
  if ($LASTEXITCODE -ne 0) { throw "$label failed (exit $LASTEXITCODE)" }
}

Invoke-Step 'start postgis + geoserver + analysis + globe' { docker compose up -d --wait --wait-timeout 900 postgis geoserver analysis globe }
Invoke-Step 'load GeoPackage into PostGIS' { docker compose --profile tools run --rm loader }
Invoke-Step 'configure GeoServer' { docker compose --profile tools run --rm configure }
Write-Host 'Done. GeoServer: http://localhost:8085/geoserver  Globe: http://localhost:8086  (credentials in .env)'
