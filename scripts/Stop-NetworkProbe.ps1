param([ValidateSet('network-client', 'network-client-two')][string]$Target = 'network-client')
$ErrorActionPreference = 'Stop'
$workspacePath = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot 'Probe-Processes.ps1')
$recordPrefix = if ($Target -eq 'network-client-two') { 'network-two' } else { 'network' }
$recordPath = Join-Path $workspacePath ('research\runtime\' + $recordPrefix + '-process.json')
if (!(Test-Path -LiteralPath $recordPath)) { return }
$expectedPath = Join-Path $workspacePath ($Target + '\ModernCombatVersus.exe')
$ownedProbe = Get-OwnedProbe -WorkspacePath $workspacePath -RecordName ($recordPrefix + '-process.json') -ExpectedExecutable $expectedPath
if (!$ownedProbe) { return }
$ownedProbe.Kill()
if (!$ownedProbe.WaitForExit(10000)) { throw 'The owned network process did not exit in time.' }
Write-Output ('Stopped owned network probe ' + $ownedProbe.Id)
