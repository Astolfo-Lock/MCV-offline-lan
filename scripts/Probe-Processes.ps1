function Get-OwnedProbe {
    param([string]$WorkspacePath, [string]$RecordName, [string]$ExpectedExecutable, [string]$ExpectedScript)
    $recordPath = Join-Path $WorkspacePath ('research\runtime\' + $RecordName)
    if (!(Test-Path -LiteralPath $recordPath)) { return $null }
    $record = Get-Content -LiteralPath $recordPath -Raw | ConvertFrom-Json
    $probeId = 0
    $recordStart = [DateTime]::MinValue
    if (![int]::TryParse([string]$record.pid, [ref]$probeId) -or $probeId -le 0 -or
        ![DateTime]::TryParse([string]$record.started_utc, [ref]$recordStart) -or
        !($record.executable -is [string]) -or !$record.executable) {
        throw 'Invalid process record; service ownership could not be checked.'
    }
    # PIDs are reused by Windows after exit/reboot. A stale record is not a
    # running service and must never grant permission to stop the new process.
    # Leave the record intact; independent game/port checks still block edits
    # or startup when a real, untracked service is running.
    if ($record.executable -ne $ExpectedExecutable) { return $null }
    if ($ExpectedScript -and $record.script -ne $ExpectedScript) { return $null }
    $probe = Get-Process -Id $probeId -ErrorAction SilentlyContinue
    if (!$probe) { return $null }
    if ($probe.ProcessName -ne [IO.Path]::GetFileNameWithoutExtension($ExpectedExecutable)) { return $null }
    # Missing inspection data is not proof that a process is unrelated.
    if (!$probe.Path -or !$probe.StartTime) { throw 'Cannot inspect the recorded process; service ownership could not be checked.' }
    if ($probe.Path -ne $ExpectedExecutable -or [Math]::Abs(($probe.StartTime.ToUniversalTime() - $recordStart.ToUniversalTime()).TotalSeconds) -gt 10) { return $null }
    return $probe
}

function Wait-LocalProbePort {
    param([int]$Port, [int]$TimeoutSeconds = 30, [string]$HostAddress = '127.0.0.1')
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    do {
        $socket = New-Object System.Net.Sockets.TcpClient
        try {
            $connectionTask = $socket.ConnectAsync($HostAddress, $Port)
            if ($connectionTask.Wait(200) -and $socket.Connected) { return }
        } catch { } finally { $socket.Dispose() }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $deadline)
    throw ('Service did not listen at ' + $HostAddress + ':' + $Port)
}

function Get-LocalNetworkSettings {
    param([string]$WorkspacePath)
    $settingsPath = Join-Path $WorkspacePath 'research\runtime\network-settings.json'
    if (!(Test-Path -LiteralPath $settingsPath)) { return [pscustomobject]@{ mode='local'; advertise_host='127.0.0.1' } }
    $settings = Get-Content -LiteralPath $settingsPath -Raw | ConvertFrom-Json
    if ($settings.mode -eq 'local') { return [pscustomobject]@{ mode='local'; advertise_host='127.0.0.1' } }
    $address = $null
    if ($settings.mode -ne 'lan' -or ![System.Net.IPAddress]::TryParse($settings.advertise_host, [ref]$address)) { throw 'Invalid LAN configuration.' }
    $bytes = $address.GetAddressBytes()
    if ($bytes.Length -ne 4 -or !($bytes[0] -eq 10 -or $bytes[0] -in @(25,26) -or ($bytes[0] -eq 172 -and $bytes[1] -ge 16 -and $bytes[1] -le 31) -or ($bytes[0] -eq 192 -and $bytes[1] -eq 168))) { throw 'Use a LAN, Hamachi or Radmin IPv4 address.' }
    return $settings
}
