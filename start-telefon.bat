@echo off
title Patchdesk (telefon)
cd /d "%~dp0"
set PY=
python --version >nul 2>nul && set PY=python
if not defined PY py --version >nul 2>nul && set PY=py
if not defined PY for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%D\python.exe" set PY="%%D\python.exe"
if not defined PY goto nopython

%PY% -m pip install -r requirements.txt
if errorlevel 1 goto fail
%PY% seed.py

set PATCHDESK_HOST=0.0.0.0
echo.
echo Hape kete adrese ne telefon (telefoni duhet te jete ne te njejtin WiFi):
echo.
ipconfig | findstr /C:"IPv4"
echo.
echo Shkruaj ne telefon:  http://ADRESA-IPv4:5000     p.sh. http://192.168.1.25:5000
echo Nese Windows pyet per Firewall, zgjidh "Private networks" dhe "Allow access".
echo Mos e mbyll kete dritare. Per ta ndaluar shtyp Ctrl+C.
echo.
%PY% run.py
pause
exit /b 0

:nopython
echo Python nuk u gjet. Instaloje nga python.org me "Add python.exe to PATH".
pause
exit /b 1

:fail
echo Instalimi i paketave deshtoi. Kopjo mesazhin lart dhe ma dergo.
pause
exit /b 1
