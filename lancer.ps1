# Lancé chaque matin par le Planificateur de tâches Windows (tâche « Agent candidatures »).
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
$python = 'C:\Users\simplon\AppData\Local\Python\pythoncore-3.14-64\python.exe'
$args_ = @('-u', 'agent.py'); if ($Test) { $args_ += '--test' }
& $python @args_ *>&1 | Tee-Object -FilePath $log -Append
