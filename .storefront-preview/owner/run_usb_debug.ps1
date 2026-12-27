param(
    [string]$DeviceId
)

$ErrorActionPreference = 'Stop'
$adb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
if (-not (Test-Path $adb)) {
    throw "Android Debug Bridge was not found at $adb."
}

$adbTargetArgs = @()
if ($DeviceId) {
    $adbTargetArgs += @('-s', $DeviceId)
}

$deviceState = & $adb @adbTargetArgs get-state 2>$null
if ($LASTEXITCODE -ne 0 -or $deviceState -ne 'device') {
    $deviceHint = if ($DeviceId) {
        " Device '$DeviceId' was not found or is not authorized."
    } else {
        ''
    }
    throw "No authorized USB-debugging device is connected.$deviceHint Unlock the phone and authorize this computer."
}

$envFile = Join-Path $PSScriptRoot '.env'
if (-not (Test-Path $envFile)) {
throw "Flutter environment file not found at $envFile."
}

$apiUrlLine = Get-Content $envFile |
Where-Object { $_ -match '^\s*DJANGO_API_URL\s*=' } |
Select-Object -First 1
if (-not $apiUrlLine) {
throw 'DJANGO_API_URL is missing from app/applet/.env.'
}

$backendUrl = ($apiUrlLine -split '=', 2)[1].Trim().Trim('"').Trim("'").TrimEnd('/')
$backendUri = $null
$validBackendUrl = [Uri]::TryCreate($backendUrl, [UriKind]::Absolute, [ref]$backendUri)
if (-not $validBackendUrl -or $backendUri.Scheme -notin @('http', 'https')) {
throw 'DJANGO_API_URL must be an absolute HTTP or HTTPS URL.'
}

if ($backendUri.IsLoopback) {
$port = $backendUri.Port
& $adb @adbTargetArgs reverse "tcp:$port" "tcp:$port"
if ($LASTEXITCODE -ne 0) {
    throw "Could not forward phone port $port. Reconnect USB debugging and retry."
}
}

try {
$health = Invoke-WebRequest `
    -Uri "$backendUrl/api/shops/" `
    -TimeoutSec 5 `
    -UseBasicParsing
if ($health.StatusCode -lt 200 -or $health.StatusCode -ge 300) {
    throw "Django returned HTTP $($health.StatusCode) from /api/shops/."
}
}
catch {
throw "Django is not responding at $backendUrl/api/shops/. Start it from the shared backend with: python manage.py runserver 127.0.0.1:8000. Details: $($_.Exception.Message)"
}

$flutterArgs = @(
'run',
"--dart-define=BASE_URL=$backendUrl"
)
$geoapifyConfig = Join-Path $PSScriptRoot 'geoapify.local.json'
if (Test-Path -LiteralPath $geoapifyConfig -PathType Leaf) {
    $flutterArgs += "--dart-define-from-file=$geoapifyConfig"
}
if ($DeviceId) {
$flutterArgs += @('-d', $DeviceId)
}

Push-Location $PSScriptRoot
try {
& flutter @flutterArgs
if ($LASTEXITCODE -ne 0) {
    throw "flutter run failed with exit code $LASTEXITCODE."
}
}
finally {
Pop-Location
}
