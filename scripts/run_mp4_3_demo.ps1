<#
.SYNOPSIS
    Run the whole Mini Project 4.3 demonstration as one timed sequence.

.DESCRIPTION
    1. aggregator.py (one subscription: plant1/#)
    2. three sensors on a shared hierarchy, each its own process, interval and QoS 1;
       plant1/lineA/temperature has an LWT and retained readings
    3. after 20 s: a NEW sensor plant1/lineB/humidity (the aggregator is not changed)
    4. a late subscriber joins and receives the retained reading and status at once
    5. plant1/lineA/temperature is hard-killed: the broker publishes its LWT "offline"
    6. waits for one more summary, then stops everything (-StopAtEnd)

    Every script appends to evidence\mp4_3\<script>.log; the aggregator also writes
    evidence\mp4_3\readings.csv.

.PARAMETER Hidden
    Run the aggregator and sensors without windows (for recording evidence unattended).
    Without it, each runs in its own visible PowerShell window, for a live presentation.

.EXAMPLE
    .\scripts\run_mp4_3_demo.ps1 -ClearRetained -ClearLogs
    .\scripts\run_mp4_3_demo.ps1 -ClearRetained -ClearLogs -Hidden -StopAtEnd
#>
[CmdletBinding()]
param(
    [switch]$ClearRetained,
    [switch]$ClearLogs,
    [switch]$Hidden,
    [switch]$StopAtEnd
)

$ErrorActionPreference = 'Stop'
$root   = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$mosquittoPub = 'C:\Program Files\mosquitto\mosquitto_pub.exe'
$brokerHost = if ($env:MQTT_HOST) { $env:MQTT_HOST } else { 'localhost' }
$brokerPort = if ($env:MQTT_PORT) { [int]$env:MQTT_PORT } else { 1883 }
$logDir = if ($env:MQTT_LOG_DIR) { $env:MQTT_LOG_DIR } else { Join-Path $root 'evidence\mp4_3' }

if (-not (Test-Path $python)) {
    throw "Virtual environment not found at $python. Run: python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt"
}
$tcp = New-Object System.Net.Sockets.TcpClient
try { $tcp.Connect($brokerHost, $brokerPort) }
catch { throw "MQTT broker not reachable on ${brokerHost}:${brokerPort}. Start it with: Start-Service mosquitto" }
finally { $tcp.Dispose() }
Write-Host "Broker reachable on ${brokerHost}:${brokerPort}"

$sensors = @(
    @{ Topic = 'plant1/lineA/temperature'; Args = '--min 70 --max 95 --interval 3 --lwt --retain' },
    @{ Topic = 'plant1/lineA/vibration';   Args = '--min 2 --max 8 --interval 4' },
    @{ Topic = 'plant1/lineB/temperature'; Args = '--min 60 --max 92 --interval 5' }
)
$newSensor = @{ Topic = 'plant1/lineB/humidity'; Args = '--min 40 --max 90 --interval 4' }

if ($ClearRetained) {
    if (-not (Test-Path $mosquittoPub)) { throw "mosquitto_pub not found at $mosquittoPub" }
    foreach ($s in $sensors + $newSensor) {
        foreach ($t in $s.Topic, "$($s.Topic)/status") {
            & $mosquittoPub -h $brokerHost -p $brokerPort -t $t -r -n   # empty retained = delete
        }
    }
    Write-Host 'Cleared retained messages under plant1/'
}
if ($ClearLogs) {
    Get-ChildItem -Path $logDir -Include '*.log', 'readings.csv' -Recurse -ErrorAction SilentlyContinue | Remove-Item
    Write-Host "Cleared logs in $logDir"
}

$shell = if (Get-Command pwsh -ErrorAction SilentlyContinue) { 'pwsh' } else { 'powershell' }

function Start-Part([string]$title, [string]$arguments) {
    if ($Hidden) {
        Start-Process -FilePath $python -WorkingDirectory $root -WindowStyle Hidden `
            -ArgumentList $arguments | Out-Null
    } else {
        $command = "`$host.UI.RawUI.WindowTitle = '$title'; Set-Location -LiteralPath '$root'; " +
                   "& '$python' $arguments"
        Start-Process -FilePath $shell -WorkingDirectory $root `
            -ArgumentList '-NoExit', '-NoProfile', '-Command', $command | Out-Null
    }
    Write-Host "$(Get-Date -Format HH:mm:ss)  started $title"
}

function Stop-Matching([string]$pattern) {
    # The venv python.exe is a launcher with a child interpreter: kill both.
    Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine -match $pattern } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

Start-Part 'MP4.3 Aggregator' 'mp4_3_dashboard\aggregator.py'
Start-Sleep -Seconds 2
foreach ($s in $sensors) {
    Start-Part "Sensor $($s.Topic)" "mp4_3_dashboard\sensor.py $($s.Topic) $($s.Args)"
    Start-Sleep -Milliseconds 500
}

Write-Host "Running 20 s with three sensors..."
Start-Sleep -Seconds 20
Start-Part "NEW sensor $($newSensor.Topic)" "mp4_3_dashboard\sensor.py $($newSensor.Topic) $($newSensor.Args)"

Start-Sleep -Seconds 10
Write-Host "`n--- Late subscriber joins now (retained messages arrive at once) ---"
& $python (Join-Path $root 'mp4_3_dashboard\late_subscriber.py') --seconds 3

Start-Sleep -Seconds 3
$killedAt = Get-Date -Format 'yyyy-MM-dd HH:mm:ss.fff'
Stop-Matching 'sensor\.py.*plant1/lineA/temperature'
Write-Host "`n$killedAt  plant1/lineA/temperature hard-killed (no DISCONNECT): the broker publishes its LWT"

Write-Host 'Waiting for the next aggregator summary...'
Start-Sleep -Seconds 16

if ($StopAtEnd) {
    Stop-Matching 'mp4_3_dashboard'
    Write-Host 'Stopped the aggregator and remaining sensors.'
}
Write-Host "`nEvidence: $logDir (aggregator.log, late_subscriber.log, sensor_*.log, readings.csv)"
