@echo off
rem Update:  update.bat C:\Pfad\patchdesk-update.zip   (als Administrator)
net session >nul 2>&1
if errorlevel 1 ( echo Bitte als Administrator ausfuehren. & pause & exit /b 1 )
if "%~1"=="" ( echo Aufruf: update.bat PFAD\ZUM\UPDATE.zip & pause & exit /b 1 )
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0update.ps1" -Zip "%~1"
pause
