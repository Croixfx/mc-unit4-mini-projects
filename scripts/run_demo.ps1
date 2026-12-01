<#
.SYNOPSIS
    Start the Part A demo: dashboard, alert subscriber, then sensor publisher,
    each in its own PowerShell window (Mini Project 4.1, procedure step 8).

.DESCRIPTION
    Subscribers start first so they see the publisher's first messages live.
    Each script also appends its output to evidence\logs\<script>.log.

.PARAMETER ClearRetained
    Delete the retained temperature and status on the broker before starting, so the
    run begins from a clean state (no leftovers from previous runs).

.PARAMETER ClearLogs
    Delete the existing evidence\logs\*.log files before starting.

.EXAMPLE
    .\scripts\run_demo.ps1 -ClearRetained -ClearLogs
#>
[CmdletBinding()]
param(
    [switch]$ClearRetained,
    [switch]$ClearLogs
)

$ErrorActionPreference = 'Stop'
$root   = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$mosquittoPub = 'C:\Program Files\mosquitto\mosquitto_pub.exe'
$brokerHost = if ($env:MQTT_HOST) { $env:MQTT_HOST } else { 'localhost' }
$brokerPort = if ($env:MQTT_PORT) { [int]$env:MQTT_PORT } else { 1883 }

if (-not (Test-Path $python)) {
    throw "Virtual environment not found at $python. Run: python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt"
}

# Broker reachable?
$tcp = New-Object System.Net.Sockets.TcpClient
try {
    $tcp.Connect($brokerHost, $brokerPort)
} catch {
    throw "MQTT broker not reachable on ${brokerHost}:${brokerPort}. Start it with: Start-Service mosquitto"
} finally {
    $tcp.Dispose()
}
Write-Host "Broker reachable on ${brokerHost}:${brokerPort}"

if ($ClearRetained) {
    if (-not (Test-Path $mosquittoPub)) { throw "mosquitto_pub not found at $mosquittoPub" }
    foreach ($topic in 'factory/line3/temperature', 'factory/line3/status') {
        # An empty retained message (-r -n) deletes the retained value for that topic.
        & $mosquittoPub -h $brokerHost -p $brokerPort -t $topic -r -n
    }
    Write-Host 'Cleared retained messages on factory/line3/temperature and factory/line3/status'
}

if ($ClearLogs) {
    $logDir = if ($env:MQTT_LOG_DIR) { $env:MQTT_LOG_DIR } else { Join-Path $root 'evidence\logs' }
    Get-ChildItem -Path $logDir -Filter '*.log' -ErrorAction SilentlyContinue | Remove-Item
    Write-Host "Cleared logs in $logDir"
}

# Prefer PowerShell 7 if installed, else Windows PowerShell.
$shell = if (Get-Command pwsh -ErrorAction SilentlyContinue) { 'pwsh' } else { 'powershell' }

function Start-DemoWindow([string]$title, [string]$script) {
    $command = "`$host.UI.RawUI.WindowTitle = '$title'; " +
               "Set-Location -LiteralPath '$root'; " +
               "& '$python' 'part_a_mqtt\$script'"
    Start-Process -FilePath $shell -WorkingDirectory $root `
        -ArgumentList '-NoExit', '-NoProfile', '-Command', $command | Out-Null
    Write-Host "Started $title ($script)"
}

Start-DemoWindow 'MQTT 1 - Dashboard subscriber' 'dashboard_subscriber.py'
Start-Sleep -Seconds 2
Start-DemoWindow 'MQTT 2 - Alert subscriber'     'alert_subscriber.py'
Start-Sleep -Seconds 2
Start-DemoWindow 'MQTT 3 - Sensor publisher'     'sensor_publisher.py'

Write-Host ''
Write-Host 'Demo running. Next steps:'
# Note: the scripts were started with -Command, so their command is not in the window's
# history; Up arrow does not bring it back. Print the exact command to type instead.
Write-Host '  Retained (step 9): in the Dashboard window press Ctrl+C, then type:'
Write-Host "                     & '.venv\Scripts\python.exe' 'part_a_mqtt\dashboard_subscriber.py'"
Write-Host '                     The latest reading and status appear at once, marked [RETAINED].'
Write-Host '  LWT (step 10):     .\scripts\kill_publisher.ps1'
Write-Host '                     Both subscriber windows receive "offline".'
