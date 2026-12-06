$ErrorActionPreference = 'Stop'
$workspacePath = Split-Path $PSScriptRoot -Parent
$pythonExe = (Get-Command python -ErrorAction Stop).Source
$pythonGui = Join-Path (Split-Path $pythonExe -Parent) 'pythonw.exe'
if (!(Test-Path -LiteralPath $pythonGui)) { throw 'No se encontro pythonw.exe junto a Python.' }
& $pythonExe -c 'import PyQt6.QtWidgets'
if ($LASTEXITCODE -ne 0) { throw 'El launcher requiere PyQt6 en el Python configurado.' }
$runtimePath = Join-Path $workspacePath 'research\runtime'
New-Item -ItemType Directory -Path $runtimePath -Force | Out-Null
# This process owns the visible Qt window. Hidden also hides its first window.
# Each start gets a separate log so an existing window never holds the new log.
$stamp = [Guid]::NewGuid().ToString('N')
$errorLog = Join-Path $runtimePath ("launcher-$stamp-stderr.log")
$outputLog = Join-Path $runtimePath ("launcher-$stamp-stdout.log")
$launcher = Start-Process -FilePath $pythonGui -ArgumentList @('-m','src.launcher_gui') -WorkingDirectory $workspacePath -WindowStyle Normal -RedirectStandardError $errorLog -RedirectStandardOutput $outputLog -PassThru
$null = $launcher.Handle
Start-Sleep -Milliseconds 900
$launcher.Refresh()
if ($launcher.HasExited) {
    $launcher.WaitForExit()
    if ($null -ne $launcher.ExitCode -and $launcher.ExitCode -ne 0) {
        $detail = Get-Content -LiteralPath $errorLog -Raw -ErrorAction SilentlyContinue
        throw ("No se pudo abrir el launcher. Registro: $errorLog`n$detail")
    }
}
