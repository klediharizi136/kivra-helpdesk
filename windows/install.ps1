# Patchdesk - Installation auf Windows Server / Windows 10/11
# Aufruf (als Administrator):  install.bat   oder   install.ps1 -Root D:\Patchdesk -Port 8000
param(
  [string]$Root = "C:\Patchdesk",
  [int]$Port = 8000
)
$ErrorActionPreference = "Stop"
$Package = (Get-Item $PSScriptRoot).Parent.FullName

function Fail($msg) { Write-Host ""; Write-Host "FEHLER: $msg" -ForegroundColor Red; exit 1 }
function Step($msg) { Write-Host ""; Write-Host "==> $msg" -ForegroundColor Cyan }

Write-Host "Patchdesk-Installation nach $Root (Port $Port)"

# 1. Python suchen (mindestens 3.10; der Windows-Store-Platzhalter zaehlt nicht)
Step "Python pruefen"
$py = $null
foreach ($cand in @("py -3", "python")) {
  try {
    $parts = $cand.Split(" ")
    $exe = $parts[0]; $args0 = @($parts | Select-Object -Skip 1)
    $out = & $exe @args0 -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
    if ($LASTEXITCODE -eq 0 -and $out -match "^3\.(\d+)$" -and [int]$Matches[1] -ge 10) {
      $py = @{ exe = $exe; args = $args0 }; Write-Host "Python $out gefunden ($cand)"; break
    }
  } catch { }
}
if (-not $py) { Fail "Python 3.10 oder neuer nicht gefunden. Bitte von python.org installieren (Haken 'Add python.exe to PATH' setzen) und erneut starten." }

# 2. Ordner anlegen
Step "Ordner anlegen"
foreach ($d in @("app", "data", "backups", "logs")) { New-Item -ItemType Directory -Force -Path (Join-Path $Root $d) | Out-Null }

# 3. Programmdateien kopieren
Step "Programmdateien kopieren"
robocopy $Package (Join-Path $Root "app") /E /XD instance backups .git __pycache__ tests .pytest_cache /XF *.pyc /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { Fail "Kopieren fehlgeschlagen (robocopy Code $LASTEXITCODE)." }

# 4. Virtuelle Umgebung + Pakete
Step "Python-Umgebung und Pakete installieren (Internet noetig)"
$venv = Join-Path $Root "venv"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) { & $py.exe @($py.args) -m venv $venv; if ($LASTEXITCODE -ne 0) { Fail "venv konnte nicht erstellt werden." } }
$vpy = Join-Path $venv "Scripts\python.exe"
& $vpy -m pip install --upgrade pip --quiet
& $vpy -m pip install -r (Join-Path $Root "app\requirements-prod.txt")
if ($LASTEXITCODE -ne 0) { Fail "Pakete konnten nicht installiert werden (Internetzugang/Proxy pruefen)." }

# 5. Konfiguration (wird bei erneuter Installation nicht ueberschrieben)
Step "Konfiguration schreiben"
$cfg = Join-Path $Root "config.bat"
if (-not (Test-Path $cfg)) {
@"
@echo off
rem Patchdesk-Konfiguration. Nach Aenderungen: Aufgabe 'Patchdesk' neu starten (restart-service.bat).
set PATCHDESK_DATA=$Root\data
set PATCHDESK_BACKUP_DIR=$Root\backups
set PATCHDESK_BACKUP_KEEP_DAYS=14
rem Optional: zweites Backup-Ziel, z. B. Netzlaufwerk oder USB-Platte
rem set PATCHDESK_BACKUP_COPY=\\NAS\Sicherungen\Patchdesk
set PATCHDESK_HOST=0.0.0.0
set PATCHDESK_PORT=$Port
rem Auf 1 setzen, sobald die Seite nur ueber https:// erreichbar ist (z. B. hinter IIS/nginx/Caddy):
set PATCHDESK_HTTPS=0
rem Auf 1 setzen, wenn ein Reverse-Proxy davor steht:
set PATCHDESK_TRUST_PROXY=0
"@ | Set-Content -Encoding ASCII $cfg
}

# 6. Firewall
Step "Firewall-Regel fuer Port $Port"
Get-NetFirewallRule -DisplayName "Patchdesk" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName "Patchdesk" -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Domain,Private | Out-Null
Write-Host "Eingehend erlaubt fuer Domaenen- und Privatnetz (nicht fuer oeffentliche Netze)."

# 7. Geplante Aufgaben: Dienst (Start mit Windows, automatischer Neustart) + taegliches Backup
Step "Dienst und taegliches Backup einrichten"
$winDir = Join-Path $Root "app\windows"
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$svcAction = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$winDir\run-server.bat`""
$svcSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 99 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "Patchdesk" -Action $svcAction -Trigger (New-ScheduledTaskTrigger -AtStartup) -Principal $principal -Settings $svcSettings -Force | Out-Null
$bkAction = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$winDir\backup.bat`""
$bkSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Register-ScheduledTask -TaskName "Patchdesk Backup" -Action $bkAction -Trigger (New-ScheduledTaskTrigger -Daily -At "02:00") -Principal $principal -Settings $bkSettings -Force | Out-Null

# 8. Starten und pruefen
Step "Patchdesk starten"
Start-ScheduledTask -TaskName "Patchdesk"
$ok = $false
for ($i = 0; $i -lt 40; $i++) {
  Start-Sleep -Seconds 1
  try { $r = Invoke-WebRequest -UseBasicParsing -Uri "http://localhost:$Port/healthz" -TimeoutSec 3; if ($r.StatusCode -eq 200) { $ok = $true; break } } catch { }
}
if (-not $ok) { Fail "Patchdesk antwortet nicht. Bitte $Root\logs\server.log ansehen." }

$codeFile = Join-Path $Root "data\setup-code.txt"
$code = if (Test-Path $codeFile) { (Get-Content $codeFile -Raw).Trim() } else { "(bereits eingerichtet)" }
$hostName = [System.Net.Dns]::GetHostName()
Write-Host ""
Write-Host "=====================================================" -ForegroundColor Green
Write-Host " Patchdesk laeuft." -ForegroundColor Green
Write-Host " Einrichtung im Browser oeffnen:  http://localhost:$Port"
Write-Host " Von anderen PCs:                 http://${hostName}:$Port"
Write-Host " Einrichtungscode:                $code"
Write-Host "=====================================================" -ForegroundColor Green
Write-Host " Taegliches Backup: 02:00 Uhr nach $Root\backups"
Start-Process "http://localhost:$Port"
