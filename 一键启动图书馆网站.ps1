$ErrorActionPreference = 'Stop'

$projectDir = Join-Path $PSScriptRoot 'library_app'
$pythonExe = Join-Path $projectDir '.venv\Scripts\python.exe'
$managePy = Join-Path $projectDir 'manage.py'
$logDir = Join-Path $projectDir 'logs'
$stdoutLog = Join-Path $logDir 'website.stdout.log'
$stderrLog = Join-Path $logDir 'website.stderr.log'

if (-not (Test-Path -LiteralPath $pythonExe)) {
    throw "Python environment not found: $pythonExe"
}
if (-not (Test-Path -LiteralPath $managePy)) {
    throw "Django entry point not found: $managePy"
}

New-Item -ItemType Directory -Path $logDir -Force | Out-Null

Write-Host 'Updating database and starting the current project version...'
Push-Location $projectDir
try {
    & $pythonExe $managePy migrate --noinput
    if ($LASTEXITCODE -ne 0) {
        throw "Database update failed with exit code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}

function Test-PortInUse([int]$port) {
    $tcpClient = New-Object System.Net.Sockets.TcpClient
    try {
        $tcpClient.Connect('127.0.0.1', $port)
        return $true
    }
    catch {
        return $false
    }
    finally {
        $tcpClient.Close()
    }
}

$selectedPort = $null
foreach ($candidatePort in 8765..8790) {
    if (-not (Test-PortInUse $candidatePort)) {
        $selectedPort = $candidatePort
        break
    }
}

if (-not $selectedPort) {
    throw 'Ports 8765 through 8790 are occupied by other programs.'
}

$url = "http://127.0.0.1:$selectedPort/"
Remove-Item -LiteralPath $stdoutLog, $stderrLog -Force -ErrorAction SilentlyContinue
Write-Host "Starting website: $url"
Start-Process -FilePath $pythonExe `
    -ArgumentList @($managePy, 'runserver', "127.0.0.1:$selectedPort", '--noreload') `
    -WorkingDirectory $projectDir `
    -WindowStyle Hidden `
    -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog

$ready = $false
for ($attempt = 0; $attempt -lt 40; $attempt++) {
    Start-Sleep -Milliseconds 750
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 2
        if ($response.StatusCode -eq 200) {
            $ready = $true
            break
        }
    }
    catch {
        # The server may still be starting.
    }
}

if (-not $ready) {
    Write-Host "Website did not respond. Error log: $stderrLog"
    if (Test-Path -LiteralPath $stderrLog) {
        Get-Content -LiteralPath $stderrLog -Tail 30
    }
    throw 'Website startup failed.'
}

Start-Process $url
Write-Host "Opened current project version: $url"
