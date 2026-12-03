# Agent de candidatures (Côte d'Ivoire)

Du lundi au vendredi à 9 h heure d'Abidjan (UTC, quel que soit le fuseau du PC), la tâche planifiée Windows **« Agent candidatures »** lance `lancer.ps1` (sans fenêtre),
qui exécute `agent.py`. L'agent :

1. lit les nouvelles offres d'**Educarriere.ci**, **Novojob**, de l'**Agence Emploi Jeunes**, de **LinkedIn**
   (lecture seule) et des sites de télétravail (Remotive, RemoteOK, Jobicy, We Work Remotely, Arbeitnow) ;
2. garde celles qui correspondent au profil (dev web, mobile, data / IA, informatique, niveau junior,
   3 ans d'expérience exigés au maximum) et **encore ouvertes** :
   - date limite non dépassée (vérifiée encore une fois juste avant l'envoi) ;
   - offres sans date limite (télétravail) : publiées il y a moins de 30 jours (`AGE_MAX_OFFRE_JOURS`) ;
3. rédige une lettre de motivation adaptée au type de poste (en anglais pour le télétravail international) ;
4. envoie la candidature par Gmail avec le CV en pièce jointe (12 par jour au maximum, une seule fois
   par recruteur) ;
5. s'il manque des offres du jour, complète avec des offres Educarriere des derniers mois **dont la date
   limite n'est pas dépassée** (marquées « offre antérieure » dans le récap) ;
6. envoie un récapitulatif à ta propre adresse, avec les offres à postuler toi-même en ligne
   (Emploi.ci, RMO, LinkedIn…).

Si le PC est éteint à l'heure prévue, la tâche se lance dès qu'il est rallumé. Un seul passage par jour.

Le suivi (offres vues, candidatures envoyées, file d'attente) est dans `data/etat.json` ;
les journaux d'exécution dans `logs/` (conservés 60 jours).

## Réglages

Tout se règle dans `config.py` : mots-clés, plafond par jour, expérience maximale, âge maximal des offres.
Le texte des lettres est dans `lettre.py`. Le CV envoyé est `cv.pdf`.

## Commandes

```
.\configurer.ps1           # une seule fois : enregistre Gmail, mot de passe d'application et téléphone
.\lancer.ps1 -Test         # affiche ce qui serait envoyé, sans rien envoyer
.\lancer.ps1               # postule pour de vrai (une seule fois par jour)
python agent.py --force    # relance malgré un passage déjà fait aujourd'hui
```

## GitHub Actions (désactivé)

Le workflow `.github/workflows/quotidien.yml` est **désactivé** : l'agent tourne sur le PC. Ne pas le
réactiver en même temps que la tâche Windows, sinon les deux suivis sont séparés et des recruteurs
recevraient deux fois la même candidature.
