@echo off
REM Gunluk is: kaynaklari topla, raporlari uret, paneli guncelle (Gorev Zamanlayici icin)
chcp 65001 >nul
cd /d "%~dp0.."
call .venv\Scripts\activate.bat
set GIDA_AGENT_HOME=%cd%
set PYTHONUTF8=1
if not exist data mkdir data
gida-agent run >> data\run_daily.log 2>&1
REM Git deposu kuruluysa yeni veriyi GitHub'a gonder (web paneli buradan guncellenir)
if exist .git (
  git add public reports\weekly reports\monthly >> data\run_daily.log 2>&1
  git commit -m "Veri guncellemesi %date%" >> data\run_daily.log 2>&1
  git push >> data\run_daily.log 2>&1
)
