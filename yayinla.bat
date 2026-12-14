@echo off
REM Gida Rapor Ajani - projeyi GitHub'a ilk kez yukler (bir kez calistirilir)
chcp 65001 >nul
cd /d "%~dp0"
if not exist data mkdir data
set LOG=data\yayinla_log.txt
set REPO=https://github.com/senturkilayda/gida-guvenlik-paneli.git
echo ==== YAYINLA %date% %time% ==== > "%LOG%"

where git >nul 2>&1
if errorlevel 1 (
  echo HATA: git kurulu degil >> "%LOG%"
  echo HATA: Git kurulu degil. https://git-scm.com/download/win adresinden kurup tekrar calistirin.
  pause & exit /b 1
)
git --version >> "%LOG%" 2>&1

echo [1/4] Guncel veri disa aktariliyor...
call .venv\Scripts\activate.bat
set GIDA_AGENT_HOME=%cd%
set PYTHONUTF8=1
gida-agent export >> "%LOG%" 2>&1

echo [2/4] Git deposu hazirlaniyor...
if not exist .git (
  git init -b main >> "%LOG%" 2>&1
  git remote add origin %REPO% >> "%LOG%" 2>&1
)
git config user.name >nul 2>&1 || git config user.name "senturkilayda"
git config user.email >nul 2>&1 || git config user.email "senturkilayda@users.noreply.github.com"

echo [3/4] Dosyalar ekleniyor...
git add -A >> "%LOG%" 2>&1
git commit -m "Gida guvenligi izleme paneli: ilk surum" >> "%LOG%" 2>&1

echo [4/4] GitHub'a gonderiliyor (ilk seferde tarayicida GitHub girisi acilir)...
git push -u origin main >> "%LOG%" 2>&1
echo PUSH_EXIT=%errorlevel% >> "%LOG%"
git log --oneline -1 >> "%LOG%" 2>&1
git status -sb >> "%LOG%" 2>&1

echo.
type "%LOG%" | findstr /i "PUSH_EXIT error fatal"
echo Ayrintilar: %LOG%
pause
