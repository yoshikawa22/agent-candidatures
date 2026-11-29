# Agent de candidatures (Côte d'Ivoire)

Chaque matin à 7 h, GitHub Actions lance `agent.py`, qui :

1. lit toutes les nouvelles offres publiées sur **Educarriere.ci** depuis la veille ;
2. garde celles qui correspondent au profil (dev web, mobile, data / IA, informatique, niveau junior,
   3 ans d'expérience exigés au maximum, date limite non dépassée) ;
3. rédige une lettre de motivation adaptée au type de poste ;
4. envoie la candidature par Gmail avec le CV en pièce jointe (12 par jour au maximum, une seule fois
   par recruteur) ;
5. envoie un récapitulatif à ta propre adresse, avec en plus les offres d'**Emploi.ci** et de **RMO**
   qui se postulent en ligne (à faire toi-même).

Le suivi (offres vues, candidatures envoyées, file d'attente) est dans `data/etat.json`.

## Réglages

Tout se règle dans `config.py` : mots-clés, plafond par jour, expérience maximale, coordonnées.
Le texte des lettres est dans `lettre.py`. Le CV envoyé est `cv.pdf`.

## Commandes

```
python agent.py --test     # affiche ce qui serait envoyé, sans rien envoyer
python agent.py            # postule pour de vrai
```

Sur GitHub : onglet **Actions** → *Candidatures quotidiennes* → **Run workflow** (case « Mode test »
pour un essai à blanc).

## Secrets GitHub nécessaires

- `GMAIL_USER` : ton adresse Gmail
- `GMAIL_APP_PASSWORD` : mot de passe d'application Gmail (https://myaccount.google.com/apppasswords)
