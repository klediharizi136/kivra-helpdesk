@echo off
rem Wird von der geplanten Aufgabe "Patchdesk" gestartet.
set ROOT=%~dp0..\..
call "%ROOT%\config.bat"
cd /d "%ROOT%\app"
if not exist "%ROOT%\logs" mkdir "%ROOT%\logs"
"%ROOT%\venv\Scripts\python.exe" serve.py >> "%ROOT%\logs\server.log" 2>&1
