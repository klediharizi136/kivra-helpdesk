@echo off
rem Backup zurueckspielen:  restore.bat C:\Patchdesk\backups\patchdesk-backup-XXXX.zip
net session >nul 2>&1
if errorlevel 1 ( echo Bitte als Administrator ausfuehren. & pause & exit /b 1 )
if "%~1"=="" ( echo Aufruf: restore.bat PFAD\ZUM\BACKUP.zip & pause & exit /b 1 )
set ROOT=%~dp0..\..
call "%ROOT%\config.bat"
echo Patchdesk wird gestoppt ...
schtasks /End /TN "Patchdesk" >nul 2>&1
timeout /t 4 >nul
cd /d "%ROOT%\app"
"%ROOT%\venv\Scripts\python.exe" restore.py "%~1" --data "%PATCHDESK_DATA%"
if errorlevel 1 ( echo Wiederherstellung fehlgeschlagen. Patchdesk wird mit dem alten Stand gestartet. & schtasks /Run /TN "Patchdesk" & pause & exit /b 1 )
schtasks /Run /TN "Patchdesk"
echo Fertig. Patchdesk laeuft wieder.
pause
