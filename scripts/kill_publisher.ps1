<#
.SYNOPSIS
    Ungracefully terminate sensor_publisher.py (Mini Project 4.1, procedure step 10).

.DESCRIPTION
    Force-kills every process whose command line contains sensor_publisher.py. On
    Windows the venv python.exe is a launcher that starts the real interpreter as a
    child process, so both are killed.

    The publisher gets no chance to send an MQTT DISCONNECT, so the broker publishes
    its Last Will ("offline", retained) to factory/line3/status.

    Windows note: killing the process makes the OS close its TCP socket, so the
    broker notices at once and publishes the LWT immediately. The keep-alive timeout
    (1.5 x 10 s = 15 s) is only needed when the connection vanishes silently
    (power loss, cable pulled), with no socket close reaching the broker.
#>
[CmdletBinding()]
param()

# Only python.exe: the PowerShell window that launched the publisher stays open, so
# the abrupt end of its output is visible (useful for the screenshot).
$targets = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine -match 'sensor_publisher\.py' }

if (-not $targets) {
    Write-Host 'No running sensor_publisher.py process found.'
    exit 1
}

$killedAt = Get-Date -Format 'yyyy-MM-dd HH:mm:ss.fff'
foreach ($p in $targets) {
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
    Write-Host "Killed PID $($p.ProcessId): $($p.Name)"
}
Write-Host "$killedAt  sensor_publisher.py hard-killed (no MQTT DISCONNECT sent)."
Write-Host 'Watch both subscriber windows: the broker now publishes the LWT "offline".'
