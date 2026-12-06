$ErrorActionPreference = 'Stop'
$workspacePath = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot 'Probe-Processes.ps1')
$networkSettings = Get-LocalNetworkSettings -WorkspacePath $workspacePath
$runtimePath = Join-Path $workspacePath 'research\runtime'
New-Item -ItemType Directory -Path $runtimePath -Force | Out-Null
$secretFile = Join-Path $runtimePath 'host-secret.txt'
if (!(Test-Path -LiteralPath $secretFile)) {
    $randomBytes = New-Object byte[] 48
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($randomBytes) } finally { $rng.Dispose() }
    [System.IO.File]::WriteAllText($secretFile, [Convert]::ToBase64String($randomBytes))
}
$pythonPath = (Get-Command python -ErrorAction Stop).Source
$arguments = @('-u', ('"' + (Join-Path $workspacePath 'src\bootstrap.py') + '"'), '--secret-file', ('"' + $secretFile + '"'))
if ($networkSettings.mode -eq 'lan') { $arguments += @('--listen-host', '0.0.0.0', '--advertise-host', $networkSettings.advertise_host) }
$probe = Start-Process -FilePath $pythonPath -ArgumentList $arguments -WorkingDirectory $workspacePath -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimePath 'bootstrap-stdout.log') -RedirectStandardError (Join-Path $runtimePath 'bootstrap-stderr.log')
$record = [ordered]@{ pid=$probe.Id; executable=$pythonPath; script=(Join-Path $workspacePath 'src\bootstrap.py'); started_utc=[DateTime]::UtcNow.ToString('o'); network_mode=$networkSettings.mode; advertise_host=$networkSettings.advertise_host }
$record | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtimePath 'bootstrap-process.json') -Encoding UTF8
$record | ConvertTo-Json -Compress
