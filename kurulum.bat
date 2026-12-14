@echo off
REM Gida Rapor Ajani - otomatik kurulum ve ilk calistirma
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist data mkdir data
set LOG=data\kurulum_log.txt
echo ==== KURULUM BASLADI %date% %time% ==== > "%LOG%"

echo [1/6] Python araniyor...
set PY=
where py >nul 2>&1 && (py -3 --version >nul 2>&1 && set "PY=py -3")
if not defined PY (where python >nul 2>&1 && (python --version >nul 2>&1 && set "PY=python"))
if not defined PY if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
if not defined PY (
  echo HATA: Python bulunamadi >> "%LOG%"
  echo HATA: Python bulunamadi. python.org adresinden kurun.
  pause & exit /b 1
)
echo PYTHON: %PY% >> "%LOG%"
%PY% --version >> "%LOG%" 2>&1

echo [2/6] Sanal ortam olusturuluyor...
echo ==== VENV ==== >> "%LOG%"
if not exist .venv\Scripts\python.exe %PY% -m venv .venv >> "%LOG%" 2>&1
if not exist .venv\Scripts\python.exe (
  echo HATA: sanal ortam olusturulamadi >> "%LOG%"
  echo HATA: sanal ortam olusturulamadi. Log: %LOG%
  pause & exit /b 1
)
set VPY=.venv\Scripts\python.exe

echo [3/6] Kutuphaneler kuruluyor (birkac dakika surebilir)...
echo ==== PIP ==== >> "%LOG%"
%VPY% -m pip install --upgrade pip >> "%LOG%" 2>&1
%VPY% -m pip install -e ".[dev]" >> "%LOG%" 2>&1
echo PIP_EXIT=%errorlevel% >> "%LOG%"

echo [4/6] Testler calistiriliyor...
echo ==== PYTEST ==== >> "%LOG%"
%VPY% -m pytest -q >> "%LOG%" 2>&1
echo PYTEST_EXIT=%errorlevel% >> "%LOG%"

echo [5/6] Veriler toplaniyor (1-3 dakika)...
echo ==== COLLECT ==== >> "%LOG%"
set GIDA_AGENT_HOME=%cd%
%VPY% -m gida_agent collect >> "%LOG%" 2>&1
echo COLLECT_EXIT=%errorlevel% >> "%LOG%"

echo [6/6] Raporlar uretiliyor...
echo ==== REPORT ==== >> "%LOG%"
for /f %%d in ('%VPY% -c "import datetime;print(datetime.date.today().isoformat())"') do set TODAY=%%d
%VPY% -m gida_agent report monthly --date %TODAY% --no-llm >> "%LOG%" 2>&1
%VPY% -m gida_agent report weekly --date %TODAY% --no-llm >> "%LOG%" 2>&1
%VPY% -m gida_agent report daily --no-llm >> "%LOG%" 2>&1
echo ==== STATUS ==== >> "%LOG%"
%VPY% -m gida_agent status >> "%LOG%" 2>&1
echo ==== BITTI %date% %time% ==== >> "%LOG%"

echo.
echo Kurulum bitti. Ayrintilar: %LOG%
for /f "delims=" %%f in ('dir /b /o-d reports\monthly\*.html 2^>nul') do (start "" "reports\monthly\%%f" & goto :done)
:done
pause
