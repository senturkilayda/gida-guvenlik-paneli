@echo off
REM Gida Rapor Ajani - her gun 08:30'da calisan zamanlanmis gorevi kurar
chcp 65001 >nul
cd /d "%~dp0"
if not exist data mkdir data
set "RUNBAT=%~dp0scripts\run_daily.bat"
set "WORKDIR=%~dp0"
set LOG=data\zamanlayici_log.txt

echo Zamanlanmis gorev kuruluyor...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='Stop';" ^
  "try {" ^
  "  $a = New-ScheduledTaskAction -Execute $env:RUNBAT -WorkingDirectory $env:WORKDIR;" ^
  "  $t = New-ScheduledTaskTrigger -Daily -At '08:30';" ^
  "  $s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 1);" ^
  "  Register-ScheduledTask -TaskName 'GidaRaporAjani' -Action $a -Trigger $t -Settings $s -Description 'Gida guvenligi raporu: veri topla + gunluk/haftalik/aylik rapor' -Force | Out-Null;" ^
  "  $g = Get-ScheduledTask -TaskName 'GidaRaporAjani'; $i = Get-ScheduledTaskInfo -TaskName 'GidaRaporAjani';" ^
  "  'DURUM: ' + $g.State; 'SONRAKI_CALISMA: ' + $i.NextRunTime; 'KOMUT: ' + $g.Actions[0].Execute;" ^
  "  'START_WHEN_AVAILABLE: ' + $g.Settings.StartWhenAvailable" ^
  "} catch { 'HATA: ' + $_.Exception.Message; exit 1 }" > "%LOG%" 2>&1

type "%LOG%"
echo.
echo Ayrintilar: %LOG%
pause
