# Lancé du lundi au vendredi à 9 h heure d'Abidjan (UTC) par le Planificateur de tâches Windows (tâche « Agent candidatures »).
# Usage manuel : .\lancer.ps1          -> postule pour de vrai
#                .\lancer.ps1 -Test    -> essai à blanc, n'envoie rien
param([switch]$Test)

$ici = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ici
New-Item -ItemType Directory -Force "$ici\logs" | Out-Null
$log = "$ici\logs\$(Get-Date -Format 'yyyy-MM-dd').txt"

foreach ($v in 'GMAIL_USER', 'GMAIL_APP_PASSWORD', 'CANDIDAT_TELEPHONE') {
    $val = [Environment]::GetEnvironmentVariable($v, 'User')
    if (-not $val) { "Variable $v manquante : lance d'abord .\configurer.ps1" | Tee-Object -FilePath $log -Append; exit 1 }
    Set-Item "env:$v" $val
}
$env:PYTHONIOENCODING = 'utf-8'
# Python écrit en UTF-8 : PowerShell doit lire sa sortie en UTF-8, sinon les accents deviennent « ├® » dans le journal
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

# journaux de plus de 60 jours supprimés
Get-ChildItem "$ici\logs\*.txt" | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-60) } | Remove-Item -Force

$python = 'C:\Users\simplon\AppData\Local\Python\pythoncore-3.14-64\python.exe'
$args_ = @('-u', 'agent.py'); if ($Test) { $args_ += '--test' }
# journal toujours en UTF-8 (Tee-Object de PowerShell 5 écrit en UTF-16 et mélange les encodages)
& $python @args_ 2>&1 | ForEach-Object { "$_" } | ForEach-Object { $_; Add-Content -Path $log -Value $_ -Encoding UTF8 }
exit $LASTEXITCODE  # code de retour visible dans le Planificateur de tâches
