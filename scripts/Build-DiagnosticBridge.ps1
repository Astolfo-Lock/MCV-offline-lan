param([ValidateSet('client', 'host', 'network-client', 'network-client-two')][string]$Target = 'client', [string]$OutputPath)
$ErrorActionPreference = 'Stop'
$workspacePath = Split-Path $PSScriptRoot -Parent
$clientPath = Join-Path $workspacePath $Target
$bridgePath = Join-Path $clientPath 'EngineBridge.dll'
if ($OutputPath) { $bridgePath = [IO.Path]::GetFullPath($OutputPath) }
if ($bridgePath -eq (Join-Path $clientPath 'EngineBridge.dll')) {
    if (Get-Process -Name ModernCombatVersus -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq (Join-Path $clientPath 'ModernCombatVersus.exe') }) {
        throw 'Close this game instance before rebuilding its bridge, or use a separate OutputPath.'
    }
}
New-Item -ItemType Directory -Path (Split-Path $bridgePath -Parent) -Force | Out-Null
$backupPath = Join-Path $workspacePath 'research\backups'
New-Item -ItemType Directory -Path $backupPath -Force | Out-Null
$originalBridge = Join-Path $backupPath 'EngineBridge.dll.original'
if (!(Test-Path -LiteralPath $originalBridge)) {
    Copy-Item -LiteralPath (Join-Path $clientPath 'EngineBridge.dll') -Destination $originalBridge
}
$compilerPath = 'C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe'
$references = @('Game.dll', 'Newtonsoft.Json.dll', 'Gameloft.Engine.dll', 'Gameloft.Templates.dll', 'Gameloft.Sequences.dll', 'Gameloft.Util.dll', 'Gameloft.OnlinePlatform.dll', 'Gameloft.Collections.dll') | ForEach-Object { '/reference:' + (Join-Path $clientPath $_) }
$references += '/reference:System.Net.Http.dll'
& $compilerPath /nologo /target:library /platform:x86 ('/out:' + $bridgePath) @references (Join-Path $workspacePath 'src\DiagnosticBridge.cs') (Join-Path $workspacePath 'src\NativeCrashObserver.cs') (Join-Path $workspacePath 'src\LobbyAuthorization.cs') (Join-Path $workspacePath 'src\LocalNetworking.cs')
if ($LASTEXITCODE -ne 0) { throw 'Diagnostic bridge compilation failed.' }
Get-FileHash -LiteralPath $bridgePath -Algorithm SHA256
