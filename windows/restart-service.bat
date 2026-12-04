@echo off
net session >nul 2>&1
if errorlevel 1 ( echo Bitte als Administrator ausfuehren. & pause & exit /b 1 )
schtasks /End /TN "Kivra" >nul 2>&1
timeout /t 3 >nul
schtasks /Run /TN "Kivra"
echo Kivra wurde neu gestartet.
pause
