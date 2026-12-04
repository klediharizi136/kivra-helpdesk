@echo off
net session >nul 2>&1
if errorlevel 1 ( echo Bitte als Administrator ausfuehren. & pause & exit /b 1 )
echo Entfernt die geplanten Aufgaben und die Firewall-Regel.
echo Die Daten (data) und Backups bleiben erhalten und muessen bei Bedarf von Hand geloescht werden.
pause
schtasks /End /TN "Patchdesk" >nul 2>&1
schtasks /Delete /TN "Patchdesk" /F
schtasks /Delete /TN "Patchdesk Backup" /F
powershell -NoProfile -Command "Get-NetFirewallRule -DisplayName 'Patchdesk' -ErrorAction SilentlyContinue | Remove-NetFirewallRule"
echo Fertig.
pause
