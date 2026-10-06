#Requires -RunAsAdministrator
# Installation / mise a jour de StockWatch sur un PC Windows toujours allume.
#  - Python + dependances via uv, dans ce dossier (aucune install globale)
#  - tache planifiee "StockWatch" : demarre avec Windows, meme sans session ouverte, relancee en cas de crash
#  - Tailscale Serve : adresse HTTPS fixe, accessible seulement depuis TES appareils Tailscale
#    (pour une adresse ouverte a tout Internet via Funnel, cree un fichier acces-public.txt dans ce dossier)
#  - Ollama (IA locale) demarre avec Windows, meme sans session ouverte
#  - sauvegardes copiees dans OneDrive si present
#  - mise en veille desactivee (sur secteur)
# Relancer ce script apres avoir copie une nouvelle version : les donnees (backend\data) sont conservees.

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root 'backend'
$Data = Join-Path $Backend 'data'
$Port = 8000

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Yellow }

if ($Root -match '\\Users\\[^\\]+\\(Downloads|Desktop|OneDrive)') {
  Write-Warning "Conseil : place plutot ce dossier dans C:\StockWatch (hors Telechargements/Bureau/OneDrive)."
}

Step "Arret de l'ancienne version (si presente)"
Stop-ScheduledTask -TaskName 'StockWatch' -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like '*uvicorn app.main:app*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

Step "Installation de uv"
$uv = Join-Path $env:USERPROFILE '.local\bin\uv.exe'
if (-not (Test-Path $uv)) {
  Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
}
if (-not (Test-Path $uv)) { throw "uv introuvable apres installation ($uv)." }

Step "Python et dependances (quelques minutes la premiere fois)"
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Root '.python'   # Python dans ce dossier : lisible par le compte SYSTEM
$env:UV_CACHE_DIR = Join-Path $Root '.uv-cache'
Push-Location $Backend
& $uv sync --frozen --no-dev --python 3.12
if ($LASTEXITCODE -ne 0) { throw "uv sync a echoue." }
Pop-Location

Step "Donnees et configuration"
New-Item -ItemType Directory -Force -Path $Data | Out-Null
$Initial = Join-Path $Root 'initial-data'
if ((Test-Path $Initial) -and -not (Test-Path (Join-Path $Data 'stockwatch.db'))) {
  Copy-Item (Join-Path $Initial '*') $Data -Exclude '.env' -Force
  Write-Host "Watchlist et alertes importees."
}
$EnvFile = Join-Path $Backend '.env'
if (-not (Test-Path $EnvFile)) {
  if (Test-Path (Join-Path $Initial '.env')) { Copy-Item (Join-Path $Initial '.env') $EnvFile }
  else {
    $pw = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 14 | ForEach-Object { [char]$_ })
    Set-Content -Path $EnvFile -Encoding ascii -Value "SW_PASSWORD=$pw"
  }
}

Step "Tache de demarrage automatique"
$action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$(Join-Path $Root 'run.cmd')`"" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
  -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName 'StockWatch' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName 'StockWatch'

$ok = $false
for ($i = 0; $i -lt 40; $i++) {
  try { Invoke-WebRequest "http://127.0.0.1:$Port/healthz" -UseBasicParsing -TimeoutSec 3 | Out-Null; $ok = $true; break } catch { Start-Sleep 2 }
}
if (-not $ok) { throw "Le serveur ne repond pas. Regarde $Root\logs\server.log" }
Write-Host "Serveur StockWatch demarre." -ForegroundColor Green

Step "Pas de mise en veille sur secteur"
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0

Step "Tailscale (adresse HTTPS publique)"
$ts = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
if (-not (Test-Path $ts)) {
  winget install --id Tailscale.Tailscale -e --silent --accept-source-agreements --accept-package-agreements
  Start-Sleep 5
}
if (-not (Test-Path $ts)) { throw "Tailscale introuvable : installe-le depuis https://tailscale.com/download/windows puis relance ce script." }
$state = (& $ts status --json | ConvertFrom-Json).BackendState
if ($state -ne 'Running') {
  Write-Host "Connecte-toi a Tailscale dans la fenetre du navigateur qui va s'ouvrir..."
  & $ts up --unattended
} else {
  # Mode « unattended » : Tailscale reste connecte apres un redemarrage, sans ouvrir de session.
  & $ts set --unattended
}
$public = Test-Path (Join-Path $Root 'acces-public.txt')
if ($public) {
  Write-Host "Mode PUBLIC (acces-public.txt present) : accessible depuis tout Internet, protege par le mot de passe."
  Write-Host "Si un lien s'affiche pour activer Funnel/HTTPS, ouvre-le, valide, puis attends la suite."
  & $ts funnel --bg $Port
  if ($LASTEXITCODE -ne 0) { throw "Activation de Funnel impossible. Active HTTPS et Funnel sur https://login.tailscale.com/admin puis relance ce script." }
} else {
  Write-Host "Mode PRIVE : seuls tes appareils connectes a Tailscale (telephone compris) peuvent ouvrir l'app."
  & $ts funnel --https=443 off 2>$null | Out-Null
  & $ts serve --bg $Port
  if ($LASTEXITCODE -ne 0) { throw "Activation de Tailscale Serve impossible. Active HTTPS sur https://login.tailscale.com/admin/dns puis relance ce script." }
}

$dns = (& $ts status --json | ConvertFrom-Json).Self.DNSName.TrimEnd('.')
$url = "https://$dns"
# @(...) : sans lui, un fichier d'une seule ligne donne une chaine, et += collerait le texte au mot de passe.
$lines = @(Get-Content $EnvFile | Where-Object { $_ -notmatch '^SW_(PUBLIC_URL|CORS_ORIGINS|BACKUP_DIR)=' })
$lines += "SW_PUBLIC_URL=$url"
$lines += "SW_CORS_ORIGINS=[`"$url`"]"
if ($env:OneDrive -and (Test-Path $env:OneDrive)) {
  # Copie des sauvegardes hors du PC : OneDrive les synchronise dans le cloud.
  $lines += "SW_BACKUP_DIR=$(Join-Path $env:OneDrive 'StockWatch-sauvegardes')"
}
Set-Content -Path $EnvFile -Encoding ascii -Value $lines
Stop-ScheduledTask -TaskName 'StockWatch' -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like '*uvicorn app.main:app*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-ScheduledTask -TaskName 'StockWatch'

Step "IA locale (Ollama) au demarrage de Windows"
$ollama = @("$env:LOCALAPPDATA\Programs\Ollama\ollama.exe", "$env:ProgramFiles\Ollama\ollama.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($ollama) {
  $models = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $env:USERPROFILE '.ollama\models' }
  $ollamaCmd = Join-Path $Root 'run-ollama.cmd'
  # Le serveur Ollama tourne sous le compte SYSTEM : on lui indique ou sont TES modeles.
  Set-Content -Path $ollamaCmd -Encoding ascii -Value @(
    '@echo off',
    "set OLLAMA_MODELS=$models",
    'set OLLAMA_HOST=127.0.0.1:11434',
    "`"$ollama`" serve >> `"$Root\logs\ollama.log`" 2>&1"
  )
  $oa = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$ollamaCmd`"" -WorkingDirectory $Root
  Register-ScheduledTask -TaskName 'StockWatch-Ollama' -Action $oa -Trigger (New-ScheduledTaskTrigger -AtStartup) -Settings $settings -Principal $principal -Force | Out-Null
  # L'appli Ollama de la barre des taches lancerait un 2e serveur sur le meme port : on la retire du demarrage.
  Remove-Item "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\Ollama.lnk" -ErrorAction SilentlyContinue
  Get-Process -Name 'ollama app', 'ollama' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep 2
  Start-ScheduledTask -TaskName 'StockWatch-Ollama'
  Write-Host "Ollama demarrera avec Windows (modeles : $models)."
} else {
  Write-Host "Ollama non installe : etape ignoree."
}

Step "Nettoyage"
# Anciens scripts de depannage : certains contiennent le mot de passe en clair.
foreach ($old in 'fix-stockwatch.ps1', 'stockwatch-check.ps1', 'repair-stockwatch.ps1') {
  Remove-Item (Join-Path "$HOME\Downloads" $old) -ErrorAction SilentlyContinue
}

Write-Host "`n============================================================" -ForegroundColor Green
Write-Host " StockWatch est en ligne : $url" -ForegroundColor Green
Write-Host (" Acces : " + $(if ($public) { 'PUBLIC (tout Internet)' } else { 'PRIVE (tes appareils Tailscale)' }))
Write-Host " Mot de passe : voir $EnvFile (ligne SW_PASSWORD)"
Write-Host " Logs : $Root\logs\server.log"
Write-Host "============================================================"
