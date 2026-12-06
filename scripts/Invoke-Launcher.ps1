param(
    [Parameter(Mandatory=$true)][ValidateSet('Server','Play','Menu','Stop')][string]$Action,
    [ValidateSet('local','lan')][string]$Mode = 'local',
    [string]$HostAddress = '127.0.0.1'
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
trap {
    Write-Output ('MCV_ERROR: ' + $_.Exception.Message)
    Write-Output $_.ScriptStackTrace
    exit 1
}
$workspacePath = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $workspacePath
. (Join-Path $PSScriptRoot 'Probe-Processes.ps1')

if ($Action -eq 'Stop') {
    # Require clients to save normally; never kill their game windows.
    & (Join-Path $PSScriptRoot 'Profile-EditorServices.ps1') -Action StopServices | Out-Null
    Write-Output 'Servidor detenido. Steam permanece abierto.'
    return
}
$current = Get-LocalNetworkSettings -WorkspacePath $workspacePath
if ($Mode -eq 'local') { $HostAddress = '127.0.0.1' }
else {
    $localAddresses = [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | ForEach-Object { $_.GetIPProperties().UnicastAddresses | ForEach-Object { $_.Address.IPAddressToString } }
    if ($HostAddress -notin $localAddresses) { throw 'La IP LAN debe pertenecer a este PC. Revisa la direccion seleccionada.' }
    $address = $null
    if (![System.Net.IPAddress]::TryParse($HostAddress, [ref]$address)) { throw 'IP LAN no valida.' }
    $bytes = $address.GetAddressBytes()
    if ($bytes.Length -ne 4 -or !($bytes[0] -eq 10 -or $bytes[0] -in @(25,26) -or ($bytes[0] -eq 172 -and $bytes[1] -ge 16 -and $bytes[1] -le 31) -or ($bytes[0] -eq 192 -and $bytes[1] -eq 168))) { throw 'Usa una IPv4 de tu LAN, Hamachi o Radmin VPN.' }
}
$status = & (Join-Path $PSScriptRoot 'Profile-EditorServices.ps1') | ConvertFrom-Json
if ($status.untracked_ports.Count) { throw 'Hay puertos ocupados por servicios no registrados. No se modificaron.' }
if ($status.clients.Count) {
    if ($current.mode -ne $Mode -or $current.advertise_host -ne $HostAddress) {
        throw 'Cierra el juego antes de cambiar entre Este PC y LAN para conservar su progreso.'
    }
    if (!$status.host_running -or !$status.bootstrap_running) {
        throw 'Cierra el juego antes de recuperar los servicios del servidor.'
    }
}
if ($Action -in @('Play','Menu')) {
    $record = Join-Path $workspacePath 'research\runtime\network-process.json'
    $existing = Get-OwnedProbe -WorkspacePath $workspacePath -RecordName 'network-process.json' -ExpectedExecutable (Join-Path $workspacePath 'network-client\ModernCombatVersus.exe')
    if ($existing -and ((Get-Content -LiteralPath $record -Raw | ConvertFrom-Json).arguments -contains '-LocalInitiationMenu')) {
        throw 'Cierra la ventana de iniciacion antes de abrir el juego normal.'
    }
}
if ($Action -eq 'Server') {
    & (Join-Path $PSScriptRoot 'Play-ServerLocal.ps1') -Mode $Mode -HostAddress $HostAddress -HeadlessOnly -MenuServicesOnly
    Write-Output ('Servidor listo en ' + $HostAddress + '. Puedes abrir el menu o conectar jugadores LAN.')
} elseif ($Action -eq 'Play') {
    & (Join-Path $PSScriptRoot 'Play-ServerLocal.ps1') -Mode $Mode -HostAddress $HostAddress
    Write-Output 'Juego abierto. Usa BATALLAS para las siguientes partidas.'
} else {
    & (Join-Path $PSScriptRoot 'Play-ServerLocal.ps1') -Mode $Mode -HostAddress $HostAddress -HeadlessOnly -MenuServicesOnly
    & (Join-Path $PSScriptRoot 'Join-LanGame.ps1') -MenuOnly
    Write-Output 'Menu abierto. Pulsa BATALLAS cuando quieras jugar.'
}
