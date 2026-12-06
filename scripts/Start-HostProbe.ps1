param([switch]$Monitor)
$ErrorActionPreference = 'Stop'
$workspacePath = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot 'Probe-Processes.ps1')
$networkSettings = Get-LocalNetworkSettings -WorkspacePath $workspacePath
$hostPath = Join-Path $workspacePath 'host'
$runtimePath = Join-Path $workspacePath 'research\runtime'
if (!(Test-Path -LiteralPath (Join-Path $runtimePath 'host-secret.txt'))) { throw 'Start the local bootstrap first.' }
$arguments = @('-Server', '-Headless', '-IgnoreDlcUpdate', '-EnvironmentSwitcherUrl', 'http://127.0.0.1:18080/', '-DefaultProtocol', 'HTTP', '-LocalAnubisHost', $networkSettings.advertise_host, '-LocalAnubisLobbyPort', '51740', '-LocalAnubisControllerPort', '51741', '-LocalAnubisFinderPort', '51750')
$probe = Start-Process -FilePath (Join-Path $hostPath 'ModernCombatVersus.exe') -WorkingDirectory $hostPath -ArgumentList $arguments -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimePath 'host-stdout.log') -RedirectStandardError (Join-Path $runtimePath 'host-stderr.log')
$probeHandle = $probe.Handle
$record = [ordered]@{ pid=$probe.Id; executable=(Join-Path $hostPath 'ModernCombatVersus.exe'); arguments=$arguments; started_utc=[DateTime]::UtcNow.ToString('o'); mode='host-prototype'; network_mode=$networkSettings.mode; advertise_host=$networkSettings.advertise_host }
$record | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $runtimePath 'host-process.json') -Encoding UTF8
$record | ConvertTo-Json -Compress
if ($Monitor) {
    $probe.WaitForExit()
    $exitRecord = [ordered]@{ pid=$probe.Id; exit_code=$probe.ExitCode; exited_utc=[DateTime]::UtcNow.ToString('o') }
    $exitRecord | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtimePath 'host-exit.json') -Encoding UTF8
    $exitRecord | ConvertTo-Json -Compress
}
