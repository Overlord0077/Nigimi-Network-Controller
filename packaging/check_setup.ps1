# Проверяет установщик на чистой Windows: поверх версии 2.0, запуск, повторный запуск, удаление без следов.
param([string]$Setup, [string]$OldSetup = "")
$ErrorActionPreference = "Stop"
$fails = 0
function Check($name, $ok, $note = "") {
    if ($ok) { Write-Host "  ok    $name $note" } else { Write-Host "  ПЛОХО $name $note"; $script:fails++ }
}
function Run($file, $arguments) {
    $p = Start-Process -FilePath $file -ArgumentList $arguments -PassThru -Wait
    return $p.ExitCode
}
$app = "$env:ProgramFiles\Nigimi\Nigimi.exe"
$oldKey = "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Nigimi_is1"

if ($OldSetup) {
    Write-Host "Ставлю версию 2.0"
    Run $OldSetup "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" | Out-Null
    $folder = (Get-ItemProperty $oldKey -ErrorAction SilentlyContinue).InstallLocation
    Write-Host "  папка: $folder"
    if ($folder) { Get-ChildItem $folder | ForEach-Object { Write-Host "    $($_.Name) $($_.Length)" } }
    New-NetFirewallRule -DisplayName "Nigimi_Rule_test" -Direction Outbound -Action Block -Program "C:\nope\nope.exe" | Out-Null
    New-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name NigimiNetworkController -Value "x" -Force | Out-Null
}

Write-Host "Ставлю новую версию"
$watch = [Diagnostics.Stopwatch]::StartNew()
$code = Run $Setup "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /TASKS=`"desktopicon,autostart`" /LOG=setup.log"
Check "установка" ($code -eq 0) "код $code, $([int]$watch.Elapsed.TotalSeconds) с"
Check "программа на месте" (Test-Path $app)
Check "ярлык в «Пуске»" (Test-Path "$env:ProgramData\Microsoft\Windows\Start Menu\Programs\Nigimi.lnk")
Check "автозапуск" ((schtasks /Query /TN Nigimi 2>$null | Out-String) -match "Nigimi")
if ($OldSetup) {
    Check "версия 2.0 удалена" (-not (Test-Path $oldKey))
    Check "старые правила брандмауэра убраны" (-not (Get-NetFirewallRule -DisplayName "Nigimi_Rule_*" -ErrorAction SilentlyContinue))
    Check "старый автозапуск убран" (-not (Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run").NigimiNetworkController)
}

Write-Host "Запускаю"
Start-Process $app -ArgumentList "--tray"
Start-Sleep 8
$running = @(Get-Process Nigimi -ErrorAction SilentlyContinue)
Check "работает одна копия" ($running.Count -eq 1) "процессов: $($running.Count)"
if ($running) { Write-Host "    память в трее: $([int]($running[0].PrivateMemorySize64 / 1MB)) МБ" }
Start-Process $app
Start-Sleep 5
$running = @(Get-Process Nigimi -ErrorAction SilentlyContinue)
Check "второй запуск открыл окно, а не вторую копию" ($running.Count -eq 1 -and $running[0].MainWindowHandle -ne 0) "окно: $($running[0].MainWindowTitle)"

Write-Host "Обновляю поверх работающей"
$code = Run $Setup "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
Check "обновление" ($code -eq 0 -and -not (Get-Process Nigimi -ErrorAction SilentlyContinue)) "код $code"

Write-Host "Меняю Windows и удаляю программу"
Start-Process $app -ArgumentList "--tray"
Start-Sleep 5
$uninstaller = "$env:ProgramFiles\Nigimi\unins000.exe"
$code = Run $uninstaller "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
Start-Sleep 4
Check "удаление" ($code -eq 0) "код $code"
Check "папка удалена" (-not (Test-Path "$env:ProgramFiles\Nigimi")) ((Get-ChildItem "$env:ProgramFiles\Nigimi" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 5 | ForEach-Object Name) -join ", ")
Check "процессов не осталось" (-not (Get-Process Nigimi -ErrorAction SilentlyContinue))
Check "автозапуск убран" (-not ((schtasks /Query /TN Nigimi 2>$null | Out-String) -match "Nigimi"))
Check "данные убраны" (-not (Test-Path "$env:LOCALAPPDATA\Nigimi") -and -not (Test-Path "$env:ProgramData\Nigimi"))
Check "драйвера не осталось" (-not (Get-Service WinDivert -ErrorAction SilentlyContinue))
exit $fails
