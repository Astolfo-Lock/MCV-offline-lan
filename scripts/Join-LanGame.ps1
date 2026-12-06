param([ValidateSet('network-client','network-client-two')][string]$Target = 'network-client', [switch]$MenuOnly, [switch]$Initiation)
$ErrorActionPreference = 'Stop'
$workspacePath = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot 'Probe-Processes.ps1')
$clientPath = Join-Path $workspacePath $Target
$playerConfig = Join-Path $clientPath 'local-account.json'
if (!(Test-Path -LiteralPath $playerConfig)) { throw 'Install a player configuration provisioned by the host first.' }
$account = Get-Content -LiteralPath $playerConfig -Raw | ConvertFrom-Json
$origin = [uri]$account.bootstrap_url
if ($origin.Scheme -ne 'http' -or $origin.Port -ne 18080) { throw 'Invalid player bootstrap URL.' }
$existingClient = Get-OwnedProbe -WorkspacePath $workspacePath -RecordName $(if ($Target -eq 'network-client-two') {'network-two-process.json'} else {'network-process.json'}) -ExpectedExecutable (Join-Path $clientPath 'ModernCombatVersus.exe')
if ($existingClient) { Write-Output 'The game is already running. Select its Modern Combat Versus window.'; return }
$steamState = Get-ItemProperty 'HKCU:\Software\Valve\Steam\ActiveProcess' -ErrorAction SilentlyContinue
if (!$steamState -or $steamState.pid -le 0 -or $steamState.ActiveUser -le 0) { throw 'Start Steam and sign in before joining a LAN game.' }
Wait-LocalProbePort -Port 18080 -HostAddress $origin.Host
Wait-LocalProbePort -Port 51740 -HostAddress $origin.Host
Wait-LocalProbePort -Port 51741 -HostAddress $origin.Host
& (Join-Path $PSScriptRoot 'Start-NetworkProbe.ps1') -Target $Target -Interactive -MenuOnly -Initiation:$Initiation | Out-Null
if ($MenuOnly) { Write-Output ('Game launched. Connecting to the original menu server at ' + $origin.Host + '.') }
else { Write-Output ('Menu opened. Select BATALLAS, then Multijugador clasico at ' + $origin.Host + '.') }
