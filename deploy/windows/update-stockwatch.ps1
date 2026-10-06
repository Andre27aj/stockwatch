# Mise a jour de StockWatch sur le PC : prend le dernier stockwatch-update*.zip des Telechargements,
# remplace le code (les donnees backend\data et le mot de passe backend\.env sont conserves)
# puis relance l'installation. A executer dans un PowerShell administrateur.
$ErrorActionPreference = 'Stop'
$zip = Get-ChildItem "$HOME\Downloads" -Filter 'stockwatch-update*.zip' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $zip) { throw "Aucun fichier stockwatch-update*.zip dans Telechargements." }
$root = (Get-ScheduledTask StockWatch).Actions[0].WorkingDirectory
Write-Host "Mise a jour depuis $($zip.Name) vers $root"
$tmp = Join-Path $env:TEMP "sw-update-$(Get-Random)"
Expand-Archive -Path $zip.FullName -DestinationPath $tmp -Force
Stop-ScheduledTask StockWatch -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'uvicorn' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 2
# Code et front remplaces ; backend\data et backend\.env ne sont pas dans le zip, donc intacts.
Remove-Item (Join-Path $root 'backend\app') -Recurse -Force -ErrorAction SilentlyContinue
# frontend\dist n'est pas vide avant copie : les anciens fichiers restent, pour qu'une page encore ouverte
# dans un navigateur continue de fonctionner jusqu'a son rechargement.
Copy-Item (Join-Path $tmp 'StockWatch\*') $root -Recurse -Force
Remove-Item $tmp -Recurse -Force
& (Join-Path $root 'install.ps1')
