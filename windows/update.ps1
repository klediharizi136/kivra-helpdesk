# Patchdesk-Update: sichert zuerst, tauscht das Programm aus, laesst data\ unangetastet,
# prueft den Start und stellt bei Fehlern automatisch den alten Stand wieder her.
param([Parameter(Mandatory = $true)][string]$Zip)
$ErrorActionPreference = "Stop"
$Root = (Get-Item $PSScriptRoot).Parent.Parent.FullName
$App = Join-Path $Root "app"
$vpy = Join-Path $Root "venv\Scripts\python.exe"
function Fail($msg) { Write-Host ""; Write-Host "FEHLER: $msg" -ForegroundColor Red; exit 1 }
function Step($msg) { Write-Host ""; Write-Host "==> $msg" -ForegroundColor Cyan }

# Port aus config.bat lesen
$port = 8000
$m = Select-String -Path (Join-Path $Root "config.bat") -Pattern "^set PATCHDESK_PORT=(\d+)" | Select-Object -First 1
if ($m) { $port = [int]$m.Matches[0].Groups[1].Value }
function Test-Health {
  for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Seconds 1
    try { $r = Invoke-WebRequest -UseBasicParsing -Uri "http://localhost:$port/healthz" -TimeoutSec 3; if ($r.StatusCode -eq 200) { return $true } } catch { }
  }
  return $false
}
function Stop-Patchdesk {
  Stop-ScheduledTask -TaskName "Patchdesk" -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 3
  Get-Process python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$Root\venv\*" } | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 1
}

if (-not (Test-Path $Zip)) { Fail "Update-Datei nicht gefunden: $Zip" }

Step "Update-Paket entpacken"
$tmp = Join-Path $env:TEMP ("patchdesk-update-" + [guid]::NewGuid().ToString("N"))
Expand-Archive -Path $Zip -DestinationPath $tmp -Force
$init = Get-ChildItem -Path $tmp -Recurse -Filter "__init__.py" | Where-Object { $_.Directory.Name -eq "patchdesk" } | Select-Object -First 1
if (-not $init) { Remove-Item $tmp -Recurse -Force; Fail "Das ist kein Patchdesk-Paket (Ordner 'patchdesk' fehlt)." }
$newSrc = $init.Directory.Parent.FullName
$oldVer = if (Test-Path "$App\VERSION") { (Get-Content "$App\VERSION" -Raw).Trim() } else { "?" }
$newVer = if (Test-Path "$newSrc\VERSION") { (Get-Content "$newSrc\VERSION" -Raw).Trim() } else { "?" }
Write-Host "Version $oldVer  ->  $newVer"

Step "Sicherung vor dem Update"
Push-Location $App
& $vpy backup.py --data (Join-Path $Root "data") --out (Join-Path $Root "backups")
$rc = $LASTEXITCODE
Pop-Location
if ($rc -ne 0) { Remove-Item $tmp -Recurse -Force; Fail "Backup fehlgeschlagen - Update abgebrochen, nichts wurde veraendert." }

Step "Patchdesk stoppen und Programm austauschen"
Stop-Patchdesk
Get-ChildItem $Root -Directory -Filter "app.alt-*" | Remove-Item -Recurse -Force
$alt = Join-Path $Root ("app.alt-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
Rename-Item -Path $App -NewName (Split-Path $alt -Leaf)
New-Item -ItemType Directory -Force -Path $App | Out-Null
robocopy $newSrc $App /E /XD instance backups .git __pycache__ tests .pytest_cache /XF *.pyc /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) {
  Remove-Item $App -Recurse -Force; Rename-Item $alt "app"; Start-ScheduledTask -TaskName "Patchdesk"
  Fail "Kopieren fehlgeschlagen - alter Stand wurde wiederhergestellt."
}
Remove-Item $tmp -Recurse -Force

Step "Pakete aktualisieren"
& $vpy -m pip install -r (Join-Path $App "requirements-prod.txt") --quiet
$pipOk = ($LASTEXITCODE -eq 0)

$started = $false
if ($pipOk) {
  Step "Patchdesk starten (Datenbank wird bei Bedarf automatisch migriert)"
  Start-ScheduledTask -TaskName "Patchdesk"
  $started = Test-Health
}
if (-not $started) {
  Write-Host "Update fehlgeschlagen - alter Stand wird wiederhergestellt." -ForegroundColor Yellow
  Stop-Patchdesk
  Remove-Item $App -Recurse -Force
  Rename-Item $alt "app"
  & $vpy -m pip install -r (Join-Path $App "requirements-prod.txt") --quiet
  Start-ScheduledTask -TaskName "Patchdesk"
  if (Test-Health) { Fail "Update fehlgeschlagen. Der alte Stand $oldVer laeuft wieder. Details: $Root\logs\server.log" }
  Fail "Update UND Wiederherstellung fehlgeschlagen. Bitte Support kontaktieren; Backups liegen in $Root\backups."
}
Write-Host ""
Write-Host "Update auf Version $newVer erfolgreich. Daten blieben unveraendert." -ForegroundColor Green
Write-Host "Der vorherige Programmstand liegt zur Sicherheit unter $alt"
