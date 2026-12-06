param([ValidateSet('network-client', 'network-client-two')][string]$Target = 'network-client')
$ErrorActionPreference = 'Stop'
$workspacePath = Split-Path $PSScriptRoot -Parent
$clientPath = Join-Path $workspacePath 'client'
$networkPath = Join-Path $workspacePath $Target
if (Get-Process -Name ModernCombatVersus -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq (Join-Path $networkPath 'ModernCombatVersus.exe') }) { throw 'Close the network probe before rebuilding.' }
New-Item -ItemType Directory -Path $networkPath -Force | Out-Null
Get-ChildItem -LiteralPath $clientPath -File | Where-Object { $_.Extension -notin @('.dmp', '.log') } | ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $networkPath $_.Name) -Force }
foreach ($folder in @('Data', 'Assets', 'Strings')) {
    $linkPath = Join-Path $networkPath $folder
    if (!(Test-Path -LiteralPath $linkPath)) { New-Item -ItemType Junction -Path $linkPath -Target (Join-Path $clientPath $folder) | Out-Null }
}
& (Join-Path $PSScriptRoot 'Build-DiagnosticBridge.ps1') -Target $Target
python (Join-Path $PSScriptRoot 'patch_probe_instance.py') --target $Target
if ($LASTEXITCODE -ne 0) { throw 'Network probe instance patch failed.' }
