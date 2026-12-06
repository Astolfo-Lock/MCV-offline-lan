$ErrorActionPreference = 'Stop'
$workspacePath = Split-Path $PSScriptRoot -Parent
$clientPath = Join-Path $workspacePath 'client'
$hostPath = Join-Path $workspacePath 'host'
New-Item -ItemType Directory -Path $hostPath -Force | Out-Null
if (Get-Process -Name ModernCombatVersus -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq (Join-Path $hostPath 'ModernCombatVersus.exe') }) { throw 'Close the host before rebuilding.' }
Get-ChildItem -LiteralPath $clientPath -File | Where-Object { $_.Extension -notin @('.dmp', '.log') } | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $hostPath $_.Name) -Force
}
# Share the copied assets without duplicating 3.72 GB. The Steam installation is never a link target.
foreach ($folder in @('Data', 'Assets', 'Strings')) {
    $linkPath = Join-Path $hostPath $folder
    if (!(Test-Path -LiteralPath $linkPath)) {
        New-Item -ItemType Junction -Path $linkPath -Target (Join-Path $clientPath $folder) | Out-Null
    }
}
Copy-Item -LiteralPath (Join-Path $workspacePath 'research\backups\Game.dll.original') -Destination (Join-Path $hostPath 'Game.dll') -Force
& (Join-Path $PSScriptRoot 'Build-DiagnosticBridge.ps1') -Target host
$cecilDll = Get-ChildItem -LiteralPath (Join-Path $workspacePath '.tools\ilspy') -Filter Mono.Cecil.dll -Recurse | Select-Object -First 1
dotnet build (Join-Path $workspacePath 'src\Patcher\Patcher.csproj') ('-p:CecilPath=' + $cecilDll.FullName) --no-restore -v minimal
if ($LASTEXITCODE -ne 0) { throw 'Patcher build failed.' }
dotnet (Join-Path $workspacePath 'src\Patcher\bin\Debug\net10.0\Patcher.dll') $workspacePath host
if ($LASTEXITCODE -ne 0) { throw 'Host patch failed.' }
