$ErrorActionPreference = 'Stop'
$workspacePath = Split-Path $PSScriptRoot -Parent
$clientPath = Join-Path $workspacePath 'client'
if (Get-Process -Name ModernCombatVersus -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq (Join-Path $clientPath 'ModernCombatVersus.exe') }) {
    throw 'Close the workspace game probe before building.'
}
& (Join-Path $PSScriptRoot 'Build-DiagnosticBridge.ps1')
python (Join-Path $PSScriptRoot 'prepare_local_probe.py')
if ($LASTEXITCODE -ne 0) { throw 'Local data preparation failed.' }
$cecilDll = Get-ChildItem -LiteralPath (Join-Path $workspacePath '.tools\ilspy') -Filter Mono.Cecil.dll -Recurse | Select-Object -First 1
if (!$cecilDll) { throw 'Mono.Cecil from the installed ILSpy tool was not found.' }
dotnet build (Join-Path $workspacePath 'src\Patcher\Patcher.csproj') ('-p:CecilPath=' + $cecilDll.FullName) --ignore-failed-sources -v minimal
if ($LASTEXITCODE -ne 0) { throw 'Patcher build failed.' }
dotnet (Join-Path $workspacePath 'src\Patcher\bin\Debug\net10.0\Patcher.dll') $workspacePath
if ($LASTEXITCODE -ne 0) { throw 'Patcher execution failed.' }
