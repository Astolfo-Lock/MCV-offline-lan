param([switch]$Bootstrap)
$ErrorActionPreference = 'Stop'
$workspacePath = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot 'Probe-Processes.ps1')
$recordNames = @('host-process.json')
if ($Bootstrap) { $recordNames += 'bootstrap-process.json' }
foreach ($name in $recordNames) {
    $file = Join-Path $workspacePath ('research\runtime\' + $name)
    if (!(Test-Path -LiteralPath $file)) { continue }
    if ($name -eq 'bootstrap-process.json') {
        $ownedProbe = Get-OwnedProbe -WorkspacePath $workspacePath -RecordName $name -ExpectedExecutable (Get-Command python -ErrorAction Stop).Source -ExpectedScript (Join-Path $workspacePath 'src\bootstrap.py')
    } else {
        $ownedProbe = Get-OwnedProbe -WorkspacePath $workspacePath -RecordName $name -ExpectedExecutable (Join-Path $workspacePath 'host\ModernCombatVersus.exe')
    }
    if (!$ownedProbe) { continue }
    $ownedProbe.Kill()
    if (!$ownedProbe.WaitForExit(10000)) { throw 'The owned process did not exit in time.' }
    Write-Output ('Stopped owned probe ' + $ownedProbe.Id)
}
