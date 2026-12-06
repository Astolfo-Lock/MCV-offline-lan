param([switch]$Rebuild, [switch]$NewMatch, [ValidateSet('local','lan')][string]$Mode = 'local', [string]$HostAddress, [switch]$KeepNetworkMode, [switch]$HeadlessOnly, [switch]$MenuServicesOnly)
$ErrorActionPreference = 'Stop'
$workspacePath = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot 'Probe-Processes.ps1')
$settings = Get-LocalNetworkSettings -WorkspacePath $workspacePath
if ($KeepNetworkMode) { $Mode = $settings.mode; $HostAddress = $settings.advertise_host }
if ($Mode -eq 'local') { $HostAddress = '127.0.0.1' }
if ($Mode -eq 'lan' -and !$HostAddress) { throw 'Specify the private IPv4 address of the host PC.' }
$networkChanged = $settings.mode -ne $Mode -or $settings.advertise_host -ne $HostAddress
if ($NewMatch -or $networkChanged) {
    & (Join-Path $PSScriptRoot 'Stop-NetworkProbe.ps1')
    & (Join-Path $PSScriptRoot 'Stop-NetworkProbe.ps1') -Target network-client-two
    & (Join-Path $PSScriptRoot 'Stop-HostProbe.ps1') -Bootstrap
}
$configureArguments = @((Join-Path $PSScriptRoot 'configure_network.py'), '--mode', $Mode)
if ($Mode -eq 'lan') { $configureArguments += @('--host', $HostAddress) }
python @configureArguments
if ($LASTEXITCODE -ne 0) { throw 'Network configuration failed.' }
$networkExe = Join-Path $workspacePath 'network-client\ModernCombatVersus.exe'
$existingClient = Get-OwnedProbe -WorkspacePath $workspacePath -RecordName 'network-process.json' -ExpectedExecutable $networkExe
if ($existingClient) {
    if ($Rebuild) { throw 'Close the network game before rebuilding.' }
    Write-Output 'The server game is already running. Select its Modern Combat Versus window.'
    return
}
if (!(Get-Process -Name steam -ErrorAction SilentlyContinue)) {
    $steamExe = 'C:\Program Files (x86)\Steam\steam.exe'
    if (!(Test-Path -LiteralPath $steamExe)) { throw 'Steam was not found. Start Steam before playing.' }
    Start-Process -FilePath $steamExe -ArgumentList '-silent' -WindowStyle Hidden
}
$deadline = [DateTime]::UtcNow.AddSeconds(90)
do {
    $steamState = Get-ItemProperty 'HKCU:\Software\Valve\Steam\ActiveProcess' -ErrorAction SilentlyContinue
    if ($steamState -and $steamState.pid -gt 0 -and $steamState.ActiveUser -gt 0) { break }
    Start-Sleep -Milliseconds 500
} while ([DateTime]::UtcNow -lt $deadline)
if (!$steamState -or $steamState.pid -le 0 -or $steamState.ActiveUser -le 0) { throw 'Sign in to Steam, then run this launcher again.' }
if ($Rebuild -or !(Test-Path -LiteralPath (Join-Path $workspacePath 'host\EngineBridge.dll'))) {
    & (Join-Path $PSScriptRoot 'Prepare-HostProbe.ps1')
}
if ($Rebuild -or !(Test-Path -LiteralPath (Join-Path $workspacePath 'network-client\EngineBridge.dll'))) {
    & (Join-Path $PSScriptRoot 'Prepare-NetworkProbe.ps1')
}
$pythonExe = (Get-Command python -ErrorAction Stop).Source
$bootstrapScript = Join-Path $workspacePath 'src\bootstrap.py'
$addedAccounts = $false
foreach ($playerEntry in @(@{name='player-one';folder='network-client'}, @{name='player-two';folder='network-client-two'})) {
    $playerConfig = Join-Path $workspacePath ($playerEntry.folder + '\local-account.json')
    if (!(Test-Path -LiteralPath $playerConfig)) {
        python (Join-Path $workspacePath 'src\local_accounts.py') provision $playerEntry.name --client-config $playerConfig --bootstrap-url ('http://' + $HostAddress + ':18080/')
        if ($LASTEXITCODE -ne 0) { throw 'Player account preparation failed. Existing account passwords are never replaced automatically.' }
        $addedAccounts = $true
    }
}
if ($addedAccounts) { & (Join-Path $PSScriptRoot 'Stop-HostProbe.ps1') -Bootstrap }
$existingBootstrap = Get-OwnedProbe -WorkspacePath $workspacePath -RecordName 'bootstrap-process.json' -ExpectedExecutable $pythonExe -ExpectedScript $bootstrapScript
if (!$existingBootstrap) { & (Join-Path $PSScriptRoot 'Start-BootstrapProbe.ps1') | Out-Null }
Wait-LocalProbePort -Port 18080
$hostExe = Join-Path $workspacePath 'host\ModernCombatVersus.exe'
$existingHost = Get-OwnedProbe -WorkspacePath $workspacePath -RecordName 'host-process.json' -ExpectedExecutable $hostExe
if (!$existingHost) {
    python (Join-Path $PSScriptRoot 'provision_starter_profile.py')
    if ($LASTEXITCODE -ne 0) { throw 'Local starter profile preparation failed.' }
    & (Join-Path $PSScriptRoot 'Start-HostProbe.ps1') | Out-Null
}
Wait-LocalProbePort -Port 51740 -HostAddress $HostAddress
Wait-LocalProbePort -Port 51741 -HostAddress $HostAddress
if ($MenuServicesOnly) { Write-Output ('Menu services ready at ' + $HostAddress + '.'); return }
if ($HeadlessOnly) {
    Write-Output ('Host ready at ' + $HostAddress + '. A shared match is created only after selecting classic multiplayer.')
    return
}
& (Join-Path $PSScriptRoot 'Start-NetworkProbe.ps1') -Interactive -MenuOnly | Out-Null
Write-Output 'Game launched in the menu. Select BATALLAS, then Multijugador clasico to enter the shared server match.'
