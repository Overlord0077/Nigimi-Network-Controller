# Проверяет установщик на чистой Windows: поверх старых версий, запуск, повторный запуск, починка, удаление без следов.
param([string]$Setup, [string]$OldSetup = "", [string]$Program = "")
$ErrorActionPreference = "Stop"
$fails = 0
function Check($name, $ok, $note = "") {
    if ($ok) { Write-Host "  ok    $name $note" } else { Write-Host "  ПЛОХО $name $note"; $script:fails++ }
}
function Run($file, $arguments, $seconds = 240) {
    # -Wait дождался бы и программы, которую открыл установщик, поэтому следим только за ним самим
    $p = Start-Process -FilePath $file -ArgumentList $arguments -PassThru
    $null = $p.Handle
    if (-not $p.WaitForExit($seconds * 1000)) {
        Write-Host "  не дождалась: $file"
        $p.Kill()
        return -1
    }
    return $p.ExitCode
}
function Left($folder) {
    # для несуществующей папки Get-ChildItem -Recurse обошёл бы всю родительскую
    if (Test-Path $folder) { "осталось: " + ((Get-ChildItem $folder -Recurse | Select-Object -First 5 | ForEach-Object Name) -join ", ") }
}
$app = "$env:ProgramFiles\Nigimi\Nigimi.exe"
$uninstaller = "$env:ProgramFiles\Nigimi\unins000.exe"
$silent = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
$oldKey = "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Nigimi_is1"
$oddKey = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{0DD0DD00-0000-4000-8000-000000000001}_is1"
$odd = "$env:ProgramFiles\Nigimi Network Controller"
$autoruns = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"

if ($OldSetup) {
    Write-Host "Ставлю версию 2.0"
    Run $OldSetup $silent | Out-Null
    $folder = (Get-ItemProperty $oldKey -ErrorAction SilentlyContinue).InstallLocation
    Write-Host "  папка: $folder"
    if ($folder) {
        Get-ChildItem $folder | ForEach-Object { Write-Host "    $($_.Name) $($_.Length)" }
        # обычный случай: старая программа открыта, когда ставят новую
        if (-not (Get-Process | Where-Object { $_.Path -like "$folder*" })) {
            Get-ChildItem $folder -Filter *.exe | Where-Object Name -notlike "unins*" | Select-Object -First 1 | ForEach-Object { Start-Process $_.FullName }
            Start-Sleep 6
        }
        Write-Host "  открыта: $(@(Get-Process | Where-Object { $_.Path -like "$folder*" }).Count) процессов"
    }
    New-NetFirewallRule -DisplayName "Nigimi_Rule_test" -Direction Outbound -Action Block -Program "C:\nope\nope.exe" | Out-Null
    New-ItemProperty $autoruns -Name NigimiNetworkController -Value "x" -Force | Out-Null
    New-ItemProperty $autoruns -Name "Nigimi Overlord" -Value "`"$odd\Nigimi.exe`"" -Force | Out-Null
    New-ItemProperty $autoruns -Name Neighbour -Value "C:\Neighbour\neighbour.exe" -Force | Out-Null

    # ещё одна старая версия: другая папка и другое имя в реестре, а её удаление просто стирает себя
    New-Item $odd -ItemType Directory -Force | Out-Null
    Set-Content "$odd\unins000.cmd" '@del "%~f0"' -Encoding ascii
    New-Item $oddKey -Force | Out-Null
    New-ItemProperty $oddKey -Name DisplayName -Value "Nigimi Network Controller 1.0" | Out-Null
    New-ItemProperty $oddKey -Name UninstallString -Value "`"$odd\unins000.cmd`"" | Out-Null
}
if ($Program) {
    # так вышло у первого же человека: в нашей папке лежал старый Nigimi.exe без своих файлов.
    # Запускать его нельзя: он показывает окно с ошибкой и ждёт
    New-Item (Split-Path $app) -ItemType Directory -Force | Out-Null
    Copy-Item $Program $app
}

Write-Host "Ставлю новую версию"
$watch = [Diagnostics.Stopwatch]::StartNew()
$code = Run $Setup "$silent /TASKS=`"desktopicon,autostart`" /LOG=setup.log"
Check "установка" ($code -eq 0) "код $code, $([int]$watch.Elapsed.TotalSeconds) с"
Check "программа на месте" (Test-Path $app)
Check "ярлык в «Пуске»" (Test-Path "$env:ProgramData\Microsoft\Windows\Start Menu\Programs\Nigimi.lnk")
Check "автозапуск" ((schtasks /Query /TN Nigimi 2>$null | Out-String) -match "Nigimi")
if ($OldSetup) {
    Check "версия 2.0 удалена" (-not (Test-Path $oldKey))
    Check "папка версии 2.0 убрана" (-not $folder -or -not (Test-Path $folder)) (Left $folder)
    Check "старые правила брандмауэра убраны" (-not (Get-NetFirewallRule -DisplayName "Nigimi_Rule_*" -ErrorAction SilentlyContinue))
    Check "версия с другим именем удалена" (-not (Test-Path "$odd\unins000.cmd"))
    $left = (Get-ItemProperty $autoruns).PSObject.Properties.Name
    Check "старый автозапуск убран" ("NigimiNetworkController" -notin $left -and "Nigimi Overlord" -notin $left)
    Check "чужой автозапуск цел" ("Neighbour" -in $left)
    Remove-ItemProperty $autoruns -Name Neighbour
    Remove-Item $oddKey, $odd -Recurse -Force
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

Write-Host "Обновляю кнопкой из самой программы"
$desktop = "$env:PUBLIC\Desktop\Nigimi.lnk"
Check "ярлык на рабочем столе был" (Test-Path $desktop)
Remove-Item $desktop -ErrorAction SilentlyContinue
$code = Run $Setup "/SILENT /NORESTART /MERGETASKS=autostart,!desktopicon /RELAUNCH=1"
Start-Sleep 8
$running = @(Get-Process Nigimi -ErrorAction SilentlyContinue)
Check "открылась сама, окно видно" ($code -eq 0 -and $running.Count -eq 1 -and $running[0].MainWindowHandle -ne 0) "код $code, процессов: $($running.Count)"
Check "убранный ярлык не вернулся" (-not (Test-Path $desktop))
Check "автозапуск остался" ((schtasks /Query /TN Nigimi 2>$null | Out-String) -match "Nigimi")
Check "виртуальный микрофон в комплекте" (Test-Path "$env:ProgramFiles\Nigimi\app\bin\VBCABLE_Driver_Pack46.zip")

Write-Host "Обновляю посреди игры"
Add-Type @"
using System; using System.Collections.Generic; using System.Runtime.InteropServices; using System.Text;
public static class Desk {
    delegate bool Each(IntPtr window, IntPtr data);
    [DllImport("user32.dll")] static extern bool EnumWindows(Each each, IntPtr data);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint pid);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr window, StringBuilder text, int size);
    static string Title(IntPtr window) { var text = new StringBuilder(200); GetWindowText(window, text, 200); return text.ToString(); }
    public static string Front() { return Title(GetForegroundWindow()); }
    public static string[] Ours() {
        var found = new List<string>();
        EnumWindows((window, data) => { if (IsWindowVisible(window) && Title(window).StartsWith("Nigimi")) found.Add(Title(window)); return true; }, IntPtr.Zero);
        return found.ToArray(); }
}
"@
$folder = "$env:TEMP\Grand Theft Auto V"
New-Item $folder -ItemType Directory -Force | Out-Null
Copy-Item "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" "$folder\GTA5.exe"
Set-Content "$folder\game.ps1" -Encoding utf8 @'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -Namespace Win -Name Front -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr w); [DllImport("user32.dll")] public static extern void keybd_event(byte k, byte s, uint f, UIntPtr e);'
$form = New-Object Windows.Forms.Form -Property @{ Text = "Fake game"; FormBorderStyle = "None"; StartPosition = "Manual"; BackColor = "DarkGreen" }
$form.Bounds = [Windows.Forms.Screen]::PrimaryScreen.Bounds
$form.Add_Shown({ [Win.Front]::keybd_event(18, 0, 0, [UIntPtr]::Zero); [void][Win.Front]::SetForegroundWindow($form.Handle); [Win.Front]::keybd_event(18, 0, 2, [UIntPtr]::Zero) })
[void]$form.ShowDialog()
'@
function Session {
    # номер включённого сейчас игрового режима: у каждого включения он свой
    (Get-Content "$env:ProgramData\Nigimi\journal.json" -Raw | ConvertFrom-Json | Where-Object { $_.kind -eq "session" -and $_.active }).id
}
$game = Start-Process "$folder\GTA5.exe" "-NoProfile -ExecutionPolicy Bypass -File `"$folder\game.ps1`"" -PassThru -WindowStyle Hidden
Start-Sleep 12
Write-Host "    впереди: $([Desk]::Front())"
# человек свернулся к окну Nigimi поверх игры и нажал в нём «Обновить»
Start-Process $app
Start-Sleep 3
Write-Host "    впереди: $([Desk]::Front()), окна: $([Desk]::Ours() -join ', ')"
$before = Session
$p = Start-Process $Setup "/VERYSILENT /NORESTART /MERGETASKS=autostart,!desktopicon /RELAUNCH=1" -PassThru
$null = $p.Handle
$watch = [Diagnostics.Stopwatch]::StartNew()
$fronts = @(); $windows = @(); $done = 0
while ($watch.Elapsed.TotalSeconds -lt 90 -and (-not $done -or $watch.Elapsed.TotalSeconds -lt $done + 12)) {
    if (-not $done -and $p.HasExited) { $done = $watch.Elapsed.TotalSeconds }
    $now = [Desk]::Front()
    if (-not $fronts -or $fronts[-1] -ne $now) { $fronts += $now }
    if ($done) { $windows += [Desk]::Ours() }
    Start-Sleep -Milliseconds 100
}
$windows = @($windows | Select-Object -Unique)
$running = @(Get-Process Nigimi -ErrorAction SilentlyContinue)
Check "встала за время игры" ($done -and $p.ExitCode -eq 0 -and $running.Count -eq 1) "код $($p.ExitCode), $([int]$done) с, процессов: $($running.Count)"
Check "игра осталась впереди" ($fronts[-1] -eq "Fake game") "впереди были: $($fronts -join ' > ')"
Check "вместо окна короткая надпись" ("Nigimi" -notin $windows -and "Nigimi hud" -in $windows) "окна: $($windows -join ', ')"
$after = Session
Check "игровой режим выключился и включился снова" ($before -and $after -and $before -ne $after) "был $before, стал $after"
Check "игра цела" (-not $game.HasExited)
Stop-Process $game -Force -ErrorAction SilentlyContinue
Start-Sleep 1
Remove-Item $folder -Recurse -Force -ErrorAction SilentlyContinue

Write-Host "Обновляю поверх работающей"
$code = Run $Setup $silent
Check "обновление" ($code -eq 0 -and -not (Get-Process Nigimi -ErrorAction SilentlyContinue)) "код $code"

Write-Host "Чиню повреждённую"
Get-ChildItem "$env:ProgramFiles\Nigimi\app\python3*.dll" | Where-Object Name -ne "python3.dll" | Remove-Item
$code = Run $Setup $silent 90
Start-Process $app -ArgumentList "--tray"
Start-Sleep 6
Check "повторная установка починила" ($code -eq 0 -and @(Get-Process Nigimi -ErrorAction SilentlyContinue).Count -eq 1) "код $code"

Write-Host "Меняю Windows и удаляю программу"
Start-Process $app -ArgumentList "--tray"
Start-Sleep 5
$code = Run $uninstaller $silent
Start-Sleep 4
Check "удаление" ($code -eq 0) "код $code"
Check "папка удалена" (-not (Test-Path "$env:ProgramFiles\Nigimi")) (Left "$env:ProgramFiles\Nigimi")
Check "процессов не осталось" (-not (Get-Process Nigimi -ErrorAction SilentlyContinue))
Check "автозапуск убран" (-not ((schtasks /Query /TN Nigimi 2>$null | Out-String) -match "Nigimi"))
Check "данные убраны" (-not (Test-Path "$env:LOCALAPPDATA\Nigimi") -and -not (Test-Path "$env:ProgramData\Nigimi"))
Check "драйвера не осталось" (-not (Get-Service WinDivert -ErrorAction SilentlyContinue))

if ($OldSetup) {
    Write-Host "Старая версия открыта из той же папки"
    Run $OldSetup "$silent /DIR=`"$(Split-Path $app)`"" | Out-Null
    if (-not (Get-Process Nigimi -ErrorAction SilentlyContinue)) { Start-Process $app; Start-Sleep 6 }
    Write-Host "  открыта: $(@(Get-Process | Where-Object Path -eq $app).Count) процессов, запись в реестре: $(Test-Path $oldKey)"
    $code = Run $Setup $silent
    Check "заменена" ($code -eq 0 -and -not (Test-Path $oldKey) -and (Get-Item $app).VersionInfo.FileVersion -eq (Get-Item $Program).VersionInfo.FileVersion) "код $code"
    Start-Process $app -ArgumentList "--tray"
    Start-Sleep 6
    Check "новая работает" (@(Get-Process Nigimi -ErrorAction SilentlyContinue).Count -eq 1)
    $code = Run $uninstaller $silent
    Start-Sleep 4
    Check "и удаляется" ($code -eq 0 -and -not (Test-Path (Split-Path $app))) "код $code $(Left (Split-Path $app))"
}
exit $fails
