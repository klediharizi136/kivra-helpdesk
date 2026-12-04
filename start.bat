@echo off
title Patchdesk
cd /d "%~dp0"
set PY=
python --version >nul 2>nul && set PY=python
if not defined PY py --version >nul 2>nul && set PY=py
if not defined PY for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%D\python.exe" set PY="%%D\python.exe"
if not defined PY goto nopython

echo Duke instaluar paketat...
%PY% -m pip install -r requirements.txt
if errorlevel 1 goto fail

echo Duke ngarkuar te dhenat demo...
%PY% seed.py

echo.
echo Patchdesk po niset. Mos e mbyll kete dritare.
echo Adresa: http://localhost:5000
echo Hyrje: admin@patchdesk.local   Fjalekalimi: Patchdesk!2026
echo Per ta ndaluar shtyp Ctrl+C ose mbyll kete dritare.
echo.
start "" cmd /c "timeout /t 3 >nul & start http://localhost:5000"
%PY% run.py
pause
exit /b 0

:nopython
echo.
echo Python nuk u gjet. Instaloje nga python.org/downloads
echo dhe sheno kutine "Add python.exe to PATH". Pastaj hape start.bat perseri.
pause
exit /b 1

:fail
echo.
echo Instalimi i paketave deshtoi. Kopjo mesazhin e gabimit lart dhe ma dergo.
pause
exit /b 1
