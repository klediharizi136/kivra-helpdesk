@echo off
rem Taegliches Backup (geplante Aufgabe "Patchdesk Backup") - kann auch von Hand gestartet werden.
set ROOT=%~dp0..\..
call "%ROOT%\config.bat"
cd /d "%ROOT%\app"
"%ROOT%\venv\Scripts\python.exe" backup.py >> "%ROOT%\logs\backup.log" 2>&1
set RC=%ERRORLEVEL%
if not "%RC%"=="0" echo Backup FEHLGESCHLAGEN - siehe %ROOT%\logs\backup.log
if "%RC%"=="0" echo Backup erfolgreich - siehe %ROOT%\backups
exit /b %RC%
