param([switch]$Interactive, [switch]$MenuOnly, [switch]$Initiation, [switch]$WithMenus = $true, [switch]$ClaimMastery, [switch]$ShopProbe, [switch]$WeaponProbe, [switch]$WeaponVerify, [switch]$EditorInventoryProbe, [ValidateSet('network-client', 'network-client-two')][string]$Target = 'network-client')
$ErrorActionPreference = 'Stop'
$workspacePath = Split-Path $PSScriptRoot -Parent
$networkPath = Join-Path $workspacePath $Target
$runtimePath = Join-Path $workspacePath 'research\runtime'
if (!(Test-Path -LiteralPath (Join-Path $networkPath 'local-account.json'))) { throw 'Provision a player account for this client before connecting.' }
$initialLevel = if ($Initiation -or $MenuOnly -or $WithMenus) { 'Levels/Menus.level' } else { 'Levels/Port/Port_Tutorial.level' }
$arguments = @('-LocalRoomProbe', '-Level', $initialLevel, '-ServerLocation', 'None', '-AnubisCommand', 'None', '-Offline', '-IgnoreDlcUpdate', '-EnvironmentSwitcherUrl', 'http://127.0.0.1:18080/', '-DefaultProtocol', 'HTTP')
$arguments += $(if ($Initiation) { @("-LocalInitiationMenu") } elseif ($MenuOnly) { @("-LocalMenuProbe") } elseif ($WithMenus) { @("-LocalTransactionMenus") } else { @() })
$arguments += $(if ($ClaimMastery) { @("-LocalClaimMasteryProbe") } else { @() })
$arguments += $(if ($ShopProbe) { @("-LocalShopProbe") } else { @() })
$arguments += $(if ($WeaponProbe) { @("-LocalWeaponProbe") } else { @() })
$arguments += $(if ($WeaponVerify) { @("-LocalWeaponVerify") } else { @() })
$arguments += $(if ($EditorInventoryProbe) { @("-LocalEditorInventoryProbe") } else { @() })
$windowStyle = if ($Interactive) { 'Normal' } else { 'Hidden' }
$recordPrefix = if ($Target -eq 'network-client-two') { 'network-two' } else { 'network' }
$probe = Start-Process -FilePath (Join-Path $networkPath 'ModernCombatVersus.exe') -WorkingDirectory $networkPath -ArgumentList $arguments -WindowStyle $windowStyle -PassThru -RedirectStandardOutput (Join-Path $runtimePath ($recordPrefix + '-stdout.log')) -RedirectStandardError (Join-Path $runtimePath ($recordPrefix + '-stderr.log'))
$record = [ordered]@{ pid=$probe.Id; executable=(Join-Path $networkPath 'ModernCombatVersus.exe'); arguments=$arguments; started_utc=[DateTime]::UtcNow.ToString('o'); mode='network-prototype' }
$record | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $runtimePath ($recordPrefix + '-process.json')) -Encoding UTF8
$record | ConvertTo-Json -Compress
