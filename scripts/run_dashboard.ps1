<#
.SYNOPSIS
    Start the web dashboard (optional extra) and open it in the browser.

.DESCRIPTION
    Runs part_a_mqtt\web_dashboard\app.py with the project's virtual environment.
    The dashboard subscribes to factory/# on the same broker as the Part A scripts
    (MQTT_HOST / MQTT_PORT environment variables, default localhost:1883) and
    serves http://localhost:<Port>. It works offline (no CDN).

.PARAMETER Port
    HTTP port for the dashboard (default 5000).

.PARAMETER NoBrowser
    Do not open the browser automatically.

.EXAMPLE
    .\scripts\run_dashboard.ps1
#>
[CmdletBinding()]
param(
    [int]$Port = 5000,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$root   = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    throw "Virtual environment not found at $python. Run: python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt"
}

$url = "http://localhost:$Port"
if (-not $NoBrowser) {
    # Open the browser once the server answers (in the background, so the server owns this window).
    Start-Job -ArgumentList $url -ScriptBlock {
        param($u)
        for ($i = 0; $i -lt 40; $i++) {
            try { Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 1 | Out-Null; Start-Process $u; return } catch { Start-Sleep -Milliseconds 250 }
        }
    } | Out-Null
}

Write-Host "Starting dashboard on $url (Ctrl+C to stop)"
& $python (Join-Path $root 'part_a_mqtt\web_dashboard\app.py') --port $Port
