@echo off
rem Backup zurueckspielen:  restore.bat C:\Kivra\backups\patchdesk-backup-XXXX.zip
net session >nul 2>&1
if errorlevel 1 ( echo Bitte als Administrator ausfuehren. & pause & exit /b 1 )
if "%~1"=="" ( echo Aufruf: restore.bat PFAD\ZUM\BACKUP.zip & pause & exit /b 1 )
set ROOT=%~dp0..\..
call "%ROOT%\config.bat"
echo Kivra wird gestoppt ...
schtasks /End /TN "Kivra" >nul 2>&1
timeout /t 4 >nul
cd /d "%ROOT%\app"
"%ROOT%\venv\Scripts\python.exe" restore.py "%~1" --data "%PATCHDESK_DATA%"
if errorlevel 1 ( echo Wiederherstellung fehlgeschlagen. Kivra wird mit dem alten Stand gestartet. & schtasks /Run /TN "Kivra" & pause & exit /b 1 )
schtasks /Run /TN "Kivra"
echo Fertig. Kivra laeuft wieder.
pause
