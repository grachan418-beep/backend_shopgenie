param(
    [switch]$UseSqlite
)

$ErrorActionPreference = 'Stop'
$env:DJANGO_DEBUG = 'true'

$network = Get-NetIPConfiguration |
    Where-Object { $_.NetAdapter.Status -eq 'Up' -and $_.IPv4DefaultGateway -and $_.IPv4Address } |
    Select-Object -First 1
$lanAddress = $network.IPv4Address.IPAddress |
    Where-Object { $_ -notmatch '^(127\.|169\.254\.)' } |
    Select-Object -First 1

if (-not $lanAddress) {
    throw 'No active LAN IPv4 address was found. Connect this PC to the same Wi-Fi network as the phones.'
}

$existingHosts = @()
if ($env:DJANGO_ALLOWED_HOSTS) {
    $existingHosts = $env:DJANGO_ALLOWED_HOSTS -split ','
}
$env:DJANGO_ALLOWED_HOSTS = (@('localhost', '127.0.0.1', $lanAddress) + $existingHosts |
    ForEach-Object { $_.Trim() } |
    Where-Object { $_ } |
    Select-Object -Unique) -join ','

$existingOrigins = @()
if ($env:CORS_ALLOWED_ORIGINS) {
    $existingOrigins = $env:CORS_ALLOWED_ORIGINS -split ','
}
$lanOrigins = @(
    'http://localhost:3000',
    'http://127.0.0.1:3000',
    "http://${lanAddress}:3000",
    'http://localhost:5173',
    "http://${lanAddress}:5173"
)
$env:CORS_ALLOWED_ORIGINS = ($lanOrigins + $existingOrigins |
    ForEach-Object { $_.Trim() } |
    Where-Object { $_ } |
    Select-Object -Unique) -join ','

if ($UseSqlite) {
    $env:DB_ENGINE = 'django.db.backends.sqlite3'
    $env:DB_NAME = Join-Path $PSScriptRoot 'shopgenie_lan.sqlite3'
    Write-Host "Using local SQLite database: $env:DB_NAME"
    # Set the override inside Python so dotenv cannot restore a production URL
    # when PowerShell removes an empty environment variable.
    $sqliteManage = 'import os, runpy, sys; os.environ[''DATABASE_URL''] = ''''; sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name=''__main__'')'
    $managePath = Join-Path $PSScriptRoot 'manage.py'
    python -c $sqliteManage $managePath migrate --noinput
    if ($LASTEXITCODE -ne 0) {
        throw "SQLite migrations failed with exit code $LASTEXITCODE."
    }
    python -c $sqliteManage $managePath createcachetable shopgenie_cache
    if ($LASTEXITCODE -ne 0) {
        throw "SQLite throttle cache setup failed with exit code $LASTEXITCODE."
    }
}

Write-Host "ShopGenie API will be available to devices on this Wi-Fi at http://${lanAddress}:8000/api/"
Write-Host 'Keep this terminal open. Use a trusted private Wi-Fi network; this is a development server.'
if ($UseSqlite) {
    python -c $sqliteManage $managePath runserver 0.0.0.0:8000
} else {
    python manage.py runserver 0.0.0.0:8000
}
if ($LASTEXITCODE -ne 0) {
    throw "Django exited with code $LASTEXITCODE."
}
