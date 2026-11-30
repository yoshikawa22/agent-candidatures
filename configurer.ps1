# À lancer UNE fois, par toi, dans une fenêtre PowerShell :
#   cd $HOME\Documents\agent-candidatures ; .\configurer.ps1
# Enregistre ton Gmail et ton mot de passe d'application dans tes variables Windows (compte utilisateur).
# Rien n'est écrit dans les fichiers du projet.

$user = Read-Host "Adresse Gmail d'envoi"
$sec = Read-Host "Mot de passe d'application Gmail (16 lettres, sans espaces)" -AsSecureString
$pwd_ = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
$tel = Read-Host "Téléphone à mettre dans la signature (ex. +225 01 52 72 43 62)"

[Environment]::SetEnvironmentVariable('GMAIL_USER', $user.Trim(), 'User')
[Environment]::SetEnvironmentVariable('GMAIL_APP_PASSWORD', ($pwd_ -replace '\s', ''), 'User')
[Environment]::SetEnvironmentVariable('CANDIDAT_TELEPHONE', $tel.Trim(), 'User')

# Vérifie la connexion à Gmail sans rien envoyer
$env:GMAIL_USER = $user.Trim(); $env:GMAIL_APP_PASSWORD = ($pwd_ -replace '\s', '')
& 'C:\Users\simplon\AppData\Local\Python\pythoncore-3.14-64\python.exe' -c "import os,smtplib; s=smtplib.SMTP_SSL('smtp.gmail.com',465); s.login(os.environ['GMAIL_USER'],os.environ['GMAIL_APP_PASSWORD']); print('Connexion Gmail OK')"
