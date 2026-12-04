@echo off
title Patchdesk - Test Ersteinrichtung
cd /d "%~dp0"
set PY=
python --version >nul 2>nul && set PY=python
if not defined PY py --version >nul 2>nul && set PY=py
if not defined PY goto nopython

echo Duke instaluar paketat...
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto fail

set PATCHDESK_DATA=%~dp0test-data
if not exist "%PATCHDESK_DATA%" mkdir "%PATCHDESK_DATA%"

echo.
echo Patchdesk po niset (faqja e konfigurimit). Mos e mbyll kete dritare.
echo Per ta filluar testin nga e para: mbylle dhe fshi folderin test-data.
echo.
%PY% -c "import time; from patchdesk import create_app; create_app(); print('Kodi i konfigurimit:', open(r'%PATCHDESK_DATA%\setup-code.txt').read().strip() if __import__('os').path.exists(r'%PATCHDESK_DATA%\setup-code.txt') else '(konfigurimi u krye tashme)')"
start "" cmd /c "timeout /t 3 >nul & start http://localhost:5000"
%PY% run.py
pause
exit /b 0

:nopython
echo Python nuk u gjet. Instaloje nga python.org me "Add python.exe to PATH".
pause
exit /b 1

:fail
echo Instalimi i paketave deshtoi. Kopjo gabimin lart dhe ma dergo.
pause
exit /b 1
