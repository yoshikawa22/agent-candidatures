# Réglages de l'agent de candidatures. Modifie librement ce fichier.
import os

CANDIDAT = {
    "nom": "Brice Attobrat",
    "nom_complet": "ATTOBRAT Mockey Brice Elie",
    "titre": "Développeur Web, Mobile et Data / IA Junior",
    "telephone": os.environ.get("CANDIDAT_TELEPHONE", ""),  # secret GitHub, hors du code public
    "portfolio": "https://yoshikawa22.github.io/portfolio/",
    "linkedin": "https://www.linkedin.com/in/mockey-brice-elie-attobrat-8899ba311/",
    "github": "https://github.com/yoshikawa22",
    "disponibilite": "dès janvier 2027",
    "disponibilite_en": "from January 2027",
}

# empreinte SHA-256 de l'adresse Gmail du propriétaire : l'agent refuse de tourner avec un autre compte
PROPRIETAIRE_SHA256 = "9a23af1f4ef5c825642d3ef924aa1359bb31618e89a58527e7ff573d620c493f"

CV_PDF = "cv.pdf"                # pièce jointe envoyée avec chaque candidature
CV_NOM_FICHIER = "CV_Brice_Attobrat.pdf"

MAX_PAR_JOUR = 12                 # plafond d'envois par jour
OBJECTIF_PAR_JOUR = 10            # le récap signale si l'objectif n'est pas atteint
PAUSE_ENTRE_ENVOIS = 45           # secondes entre deux e-mails (évite le blocage Gmail)
EXPERIENCE_MAX_ANS = 3            # ignore les offres qui exigent plus d'années d'expérience
SCAN_INITIAL = 700                # 1er lancement : nombre d'offres Educarriere récentes à parcourir
AGE_MAX_OFFRE_JOURS = 30          # offres sans date limite (télétravail...) : ignorées si publiées depuis plus longtemps

# Mots du TITRE qui rendent une offre pertinente (sans accents, en minuscules).
TITRE_POSITIF = [
    r"developpeur", r"developer", r"developpement (web|mobile|logiciel|informatique|d.applications?)",
    r"full ?stack", r"front[ -]?end", r"back[ -]?end", r"\bweb\b", r"\bmobile\b", r"flutter",
    r"react", r"vue\.?js", r"\bphp\b", r"javascript", r"python", r"\bdata\b", r"donnees",
    r"\bia\b", r"\bai\b", r"intelligence artificielle", r"machine learning", r"informatique",
    r"informaticien", r"logiciel", r"software", r"programmeur", r"\bit\b", r"power ?bi",
    r"\bbi\b", r"devops", r"\bsi\b", r"systemes? d.information", r"\bodoo\b", r"\bsql\b",
    r"no[ -]?code", r"automatisation", r"\bn8n\b",
]

TITRE_POSITIF += [r"(software|data|web|ml|ai|machine learning|front[ -]?end|back[ -]?end|full ?stack|mobile|devops|"
                  r"cloud|qa|test|python|javascript|react|flutter|ios|android|platform|integration|automation) engineer",
                  r"\bdev\b", r"stagiaire informatique", r"\bstage\b.*(info|dev|data|web)"]

# Postes très proches du profil (web, design d'interface, formation au code)
TITRE_POSITIF += [
    r"webmaster", r"\bux\b", r"\bui\b", r"(web|ui|ux) ?designer",
    r"formateur.*(developpement (web|mobile|logiciel|d.applications?|informatique)|data|\bweb\b|code|programmation)",
]

# Offres en Côte d'Ivoire : seulement Abidjan (ville ou commune citée). Lieu non précisé (« Côte d'Ivoire ») accepté.
# Les offres de télétravail ne sont pas concernées.
QUARTIERS_ABIDJAN = (r"abidjan|cocody|angre|riviera|deux plateaux|2 plateaux|yopougon|marcory|zone ?4|bietry|"
                     r"koumassi|plateau|abobo|treichville|adjame|port[- ]?bouet|vridi|attecoube|bingerville|"
                     r"anyama|songon|palmeraie|faya|williamsville")

# Offres antérieures : offres Educarriere des derniers mois dont la date limite n'est pas encore dépassée
# (les offres de plus d'un mois ont presque toutes une date limite dépassée : inutile de remonter plus loin)
SPONTANEES_PAR_PASSAGE = 150      # anciennes offres Educarriere lues à chaque passage (en remontant le temps)
SPONTANEES_PROFONDEUR = 1500      # ~1 mois d'offres Educarriere
TEMPS_MAX_ANTERIEURES = 240       # secondes au plus pour cette étape (Educarriere est parfois très lent)

# Recherches LinkedIn (offres des dernières 24 h, lecture publique sans connexion)
LINKEDIN_MOTS_CI = ["développeur", "developer", "data analyst", "data scientist",
                    "intelligence artificielle", "informatique", "stage développeur"]
LINKEDIN_MOTS_REMOTE = ["junior developer", "junior web developer", "junior data analyst",
                        "développeur junior", "junior python developer", "junior flutter developer"]

# Recherches sur l'Agence Emploi Jeunes (agenceemploijeunes.ci)
AGEPE_MOTS = ["informatique", "développeur", "data", "web", "digital"]

# Mots du TITRE qui excluent une offre (trop senior ou hors profil).
TITRE_NEGATIF = [
    r"senior", r"\bsr\b", r"forage", r"dynamitage", r"\bdrill", r"\bblast", r"directeur", r"director", r"\bdsi\b", r"\bchef\b(?!.*junior)",
    r"manager(?!.*junior)", r"\blead\b", r"architecte", r"expert", r"principal", r"head of",
    r"responsable(?!.*junior)", r"commercial", r"vente", r"comptab", r"chauffeur",
    r"marketing", r"community", r"saisie", r"fibre optique", r"promoteur", r"merchandis", r"\bvendeu", r"juriste", r"\brh\b", r"enseignant",
    r"business", r"immobilier", r"secretaire", r"confirme", r"\bmf\b", r"\bstaff\b",
    r"\biii\b", r"\biv\b", r"sales", r"recruiter", r"account executive",
    r"entwickler", r"deutsch", r"m/w/d", r"m/f/d", r"interviewer", r"\bii\b", r"\(usa\)",
    r"leader", r"\bl[3-9]\b", r"engineer [2-9]\b",
]

# Compétences du CV : chaque présence dans l'offre augmente son score.
COMPETENCES = [
    "python", "javascript", "html", "css", "vue", "react", "react native", "flutter", "php",
    "firebase", "sql", "mysql", "sqlite", "power bi", "pandas", "numpy", "machine learning",
    "llm", "langchain", "n8n", "opencv", "api", "git", "figma", "ia", "data",
]

# Adresses à ne jamais utiliser comme destinataire.
EMAILS_EXCLUS = [
    "plainte@educarriere.net", "ci@educarriere.net", "votre@email.com", "info@educarriere.net",
]
# Adresses des plateformes elles-mêmes (pied de page, contact du site) : jamais des recruteurs
EMAILS_PLATEFORMES = (r"no-?reply|educarriere|novojob|emploi\.ci|rmo-|rmo\.|agenceemploijeunes|agepe|remotive|"
                      r"remoteok|jobicy|weworkremotely|arbeitnow|linkedin|example|sentry|wixpress|\.png$|\.jpe?g$")
