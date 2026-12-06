param([ValidateSet('Status','StopServices')][string]$Action='Status')
$ErrorActionPreference='Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$workspacePath=Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot 'Probe-Processes.ps1')
function Get-EditorStatus {
    $hostPath=Join-Path $workspacePath 'host\ModernCombatVersus.exe'
    $gameProbes=@(Get-Process -Name ModernCombatVersus -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($workspacePath + '\',[StringComparison]::OrdinalIgnoreCase) })
    $clients=@($gameProbes | Where-Object { $_.Path -ne $hostPath } | ForEach-Object { $_.Id })
    $pythonExe=(Get-Command python -ErrorAction Stop).Source
    $bootstrap=Get-OwnedProbe -WorkspacePath $workspacePath -RecordName 'bootstrap-process.json' -ExpectedExecutable $pythonExe -ExpectedScript (Join-Path $workspacePath 'src\bootstrap.py')
    $hostRunning=@($gameProbes | Where-Object { $_.Path -eq $hostPath }).Count -gt 0
    $unknown=@()
    foreach ($port in @(18080,51740,51741)) {
        $socket=New-Object System.Net.Sockets.TcpClient
        try {
            $pending=$socket.ConnectAsync('127.0.0.1',$port)
            if ($pending.Wait(120) -and $socket.Connected -and (($port -eq 18080 -and !$bootstrap) -or ($port -ne 18080 -and !$hostRunning))) { $unknown += $port }
        } catch { } finally { $socket.Dispose() }
    }
    return [ordered]@{clients=$clients;host_running=$hostRunning;bootstrap_running=[bool]$bootstrap;untracked_ports=$unknown}
}
if ($Action -eq 'StopServices') {
    $status=Get-EditorStatus
    if ($status.clients.Count) { throw 'Cierra primero las ventanas del juego para guardar sus resultados.' }
    if ($status.untracked_ports.Count) { throw 'Hay servicios no registrados. No se detienen procesos ajenos.' }
    & (Join-Path $PSScriptRoot 'Stop-HostProbe.ps1') -Bootstrap | Out-Null
}
Get-EditorStatus | ConvertTo-Json -Compress
