@echo off
rem Patchdesk - Installation (als Administrator ausfuehren)
net session >nul 2>&1
if errorlevel 1 (
  echo.
  echo Bitte diese Datei mit Rechtsklick - "Als Administrator ausfuehren" starten.
  echo.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
echo.
pause
