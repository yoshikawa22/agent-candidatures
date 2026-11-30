"""Rédaction de la lettre de motivation adaptée à chaque offre."""
import re
import unicodedata

from config import CANDIDAT


def sans_accents(s):
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


# Paragraphe central choisi selon le type de poste.
PARAGRAPHES = {
    "data": (
        "Côté données et IA, je travaille avec Python (Pandas, NumPy), SQL et Power BI, et je "
        "construis des modèles de Machine Learning supervisé ainsi que des agents IA (LangChain, "
        "LangGraph, n8n). J'ai notamment développé BilanVisionPro, qui extrait les liasses fiscales "
        "en PDF, calcule les ratios financiers et les commente grâce à un agent IA 100 % hors ligne."
    ),
    "mobile": (
        "En développement mobile, je maîtrise Flutter, React Native et Firebase. J'ai conçu IVOCHAT, "
        "une application Android qui met en relation, par chat ou par la voix, avec plus de 18 000 "
        "prestataires répartis en 50 catégories, avec authentification Google et Apple."
    ),
    "web": (
        "En développement web, je travaille avec HTML, CSS, JavaScript, Vue.js, PHP et les API REST. "
        "J'ai conçu JURIS-CI (juris-ci.onrender.com), un assistant juridique : l'utilisateur décrit sa "
        "situation et l'application cite les articles de loi ivoiriens applicables, avec comptes "
        "utilisateurs, back-office et version installable (PWA)."
    ),
    "formation": (
        "Formé puis formateur chez Simplon Côte d'Ivoire, j'anime des sessions en développement web, "
        "mobile et Data & IA : exercices pratiques, suivi de projets et accompagnement des apprenants. "
        "Je sais expliquer simplement des notions techniques et faire progresser un groupe."
    ),
    "general": (
        "Titulaire d'une Licence en Génie Logiciel et de certifications IBM en Data Science, j'ai été "
        "formé puis formateur chez Simplon Côte d'Ivoire. Je conçois des applications web et mobiles "
        "qui intègrent l'IA : JURIS-CI (assistant juridique), IVOCHAT (mise en relation avec 18 000 "
        "prestataires) et BilanVisionPro (analyse financière hors ligne)."
    ),
}


def categorie(offre):
    t = sans_accents(offre["titre"])
    if re.search(r"formateur|formation|enseign", t):
        return "formation"
    if re.search(r"\bdata\b|donnees|\bbi\b|power ?bi|\bia\b|\bai\b|intelligence|machine|analyste", t):
        return "data"
    if re.search(r"mobile|flutter|android|ios|react native", t):
        return "mobile"
    if re.search(r"web|front|back|full|php|javascript|vue|react|developpeur|developer", t):
        return "web"
    return "general"


def objet(offre):
    if offre.get("objet_demande"):
        return offre["objet_demande"]
    return f"Candidature au poste de {offre['titre']}"


def rediger(offre):
    c = CANDIDAT
    poste = offre["titre"]
    entreprise = (offre.get("entreprise") or "").strip()
    if not entreprise or re.fullmatch(r"(une |l.)?(entreprise|societe|cabinet|structure|confidentiel|"
                                      r"anonyme|client|recruteur)s?( .{0,20})?", sans_accents(entreprise)):
        entreprise = "votre entreprise"
    elif entreprise.isupper() and len(entreprise) > 4:
        entreprise = entreprise.title()
    tel = re.sub(r"\D", "", c["telephone"])
    if len(tel) == 13 and tel.startswith("225"):  # +225 01 52 72 43 62
        tel = "+225 " + " ".join(tel[i:i + 2] for i in range(3, 13, 2))
    else:
        tel = c["telephone"]
    cat = categorie(offre)
    para = PARAGRAPHES[cat]
    if cat != "general":
        para = PARAGRAPHES["general"].split(". ")[0] + ". " + para

    corps = f"""Madame, Monsieur,

Je vous adresse ma candidature au poste de {poste} au sein de {entreprise}, publié sur {offre['source_nom']}.

{para}

Rigoureux et autonome, j'aime transformer un besoin concret en une application utile et fiable. Je serais heureux de mettre ces compétences au service de {entreprise} et je suis disponible {c['disponibilite']}.

Vous trouverez mon CV en pièce jointe. Mes projets sont visibles sur mon portfolio : {c['portfolio']}

Je me tiens à votre disposition pour un entretien et vous remercie de l'attention portée à ma candidature.

Veuillez agréer, Madame, Monsieur, l'expression de mes salutations distinguées.

{c['nom_complet']}
{c['titre']}
{tel}
Portfolio : {c['portfolio']}
LinkedIn : {c['linkedin']}
GitHub : {c['github']}
"""
    return objet(offre), corps
