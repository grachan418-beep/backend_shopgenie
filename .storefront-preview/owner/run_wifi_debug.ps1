param(
    [string]$DeviceId,
    [string]$BackendPath = 'R:\shopgenie backend\shopgenie_unified'
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $BackendPath -PathType Container)) {
    throw "Shared Django backend directory was not found at '$BackendPath'. Pass its location with -BackendPath."
}

$backendRunner = Join-Path $BackendPath 'run_lan.ps1'
$backendPython = Join-Path $BackendPath '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $backendRunner -PathType Leaf)) {
    throw "Django LAN runner was not found at '$backendRunner'."
}
if (-not (Test-Path -LiteralPath $backendPython -PathType Leaf)) {
    throw "Backend virtual-environment Python was not found at '$backendPython'."
}

$flutter = Get-Command flutter -ErrorAction SilentlyContinue
if (-not $flutter) {
    throw 'Flutter was not found on PATH. Open a Flutter-enabled PowerShell terminal and retry.'
}

$network = Get-NetIPConfiguration |
    Where-Object { $_.NetAdapter.Status -eq 'Up' -and $_.IPv4DefaultGateway -and $_.IPv4Address } |
    Select-Object -First 1
$lanAddress = $network.IPv4Address.IPAddress |
    Where-Object { $_ -notmatch '^(127\.|169\.254\.)' } |
    Select-Object -First 1
if (-not $lanAddress) {
    throw 'No active LAN IPv4 address was found. Connect this PC to the same Wi-Fi network as the phone.'
}

$backendUrl = "http://${lanAddress}:8000"
$healthUrl = "$backendUrl/api/shops/"
$backendReady = $false
$lastHealthError = $null

try {
    $health = Invoke-WebRequest -Uri $healthUrl -TimeoutSec 3 -UseBasicParsing
    $backendReady = $health.StatusCode -ge 200 -and $health.StatusCode -lt 300
}
catch {
    $lastHealthError = $_.Exception.Message
}

if ($backendReady) {
    Write-Host "Using the Django API already responding at $backendUrl"
}
else {
    Write-Host "Starting the shared Django backend for Wi-Fi access at $backendUrl ..."
    $originalPath = $env:Path
    try {
        $env:Path = "$(Split-Path -Parent $backendPython);$env:Path"
        $powershellExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
        $runnerArgument = '"{0}"' -f $backendRunner
        $backendProcess = Start-Process `
            -FilePath $powershellExe `
            -WorkingDirectory $BackendPath `
            -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-File', $runnerArgument) `
            -PassThru
    }
    finally {
        $env:Path = $originalPath
    }

    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        Start-Sleep -Seconds 2
        try {
            $health = Invoke-WebRequest -Uri $healthUrl -TimeoutSec 3 -UseBasicParsing
            if ($health.StatusCode -ge 200 -and $health.StatusCode -lt 300) {
                $backendReady = $true
                break
            }
            $lastHealthError = "Django returned HTTP $($health.StatusCode)."
        }
        catch {
            $lastHealthError = $_.Exception.Message
        }
    }

    if (-not $backendReady) {
        throw "Django did not become ready at $healthUrl. Check the backend PowerShell window (PID $($backendProcess.Id)); last health-check error: $lastHealthError"
    }
}

Write-Host "Django is ready at $backendUrl"
Write-Host 'Keep the backend window open. The phone and PC must remain on the same trusted Wi-Fi network.'

$flutterArgs = @('run', "--dart-define=BASE_URL=$backendUrl")
$geoapifyConfig = Join-Path $PSScriptRoot 'geoapify.local.json'
if (Test-Path -LiteralPath $geoapifyConfig -PathType Leaf) {
    $flutterArgs += "--dart-define-from-file=$geoapifyConfig"
}
if ($DeviceId) {
    $flutterArgs += @('-d', $DeviceId)
}

Push-Location $PSScriptRoot
try {
    & $flutter.Source @flutterArgs
    if ($LASTEXITCODE -ne 0) {
        throw "flutter run failed with exit code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}
