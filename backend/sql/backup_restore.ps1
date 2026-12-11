# EvidenceTrace PostgreSQL Backup & Restore Script (Windows PowerShell)
param(
    [Parameter(Mandatory=$true)][ValidateSet("backup","restore")][string]$Action,
    [string]$Target = ".\backups",
    [string]$DatabaseUrl = $env:DATABASE_ADMIN_URL
)

if (-not $DatabaseUrl) {
    $DatabaseUrl = "postgresql://postgres@localhost:5432/evidencetrace"
}

if ($Action -eq "backup") {
    New-Item -ItemType Directory -Force -Path $Target | Out-Null
    $ts = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
    $dumpFile = Join-Path $Target "evidencetrace_$ts.dump"
    & pg_dump $DatabaseUrl --format=custom --no-owner --no-privileges --file=$dumpFile
    if ($LASTEXITCODE -ne 0) { throw "pg_dump failed" }
    $hash = (Get-FileHash -Path $dumpFile -Algorithm SHA256).Hash.ToLower()
    "$hash  $(Split-Path $dumpFile -Leaf)" | Set-Content -Path "$dumpFile.sha256" -Encoding ASCII
    Write-Output "Backup created: $dumpFile (SHA-256: $hash)"
} elseif ($Action -eq "restore") {
    if (-not (Test-Path $Target)) { throw "Dump file not found: $Target" }
    & pg_restore --clean --if-exists --no-owner --dbname=$DatabaseUrl $Target
    if ($LASTEXITCODE -ne 0) { throw "pg_restore failed" }
    Write-Output "Database restore completed from $Target"
}
