"""Agent de candidatures : trouve les offres ivoiriennes adaptées au profil et postule par e-mail.

Usage :
    python agent.py            # cherche, postule (jusqu'à MAX_PAR_JOUR) et envoie le récap
    python agent.py --test     # cherche et affiche ce qui serait envoyé, sans rien envoyer

Variables d'environnement requises pour l'envoi : GMAIL_USER, GMAIL_APP_PASSWORD.
"""
import datetime as dt
import hashlib
import html
import json
import os
import re
import smtplib
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage
from pathlib import Path

import requests

import config
import sources
from lettre import rediger, sans_accents

ICI = Path(__file__).parent
ETAT = ICI / "data" / "etat.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130 Safari/537.36"}
AUJOURDHUI = dt.date.today()
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")

session = requests.Session()
session.headers.update(UA)


def get(url, **kw):
    for essai in range(3):
        try:
            r = session.get(url, timeout=30, **kw)
            r.encoding = r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else "utf-8"
            return r
        except requests.RequestException:
            time.sleep(5 * (essai + 1))
    return None


def texte(html_brut):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html_brut, flags=re.S | re.I)
    t = re.sub(r"<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", t, flags=re.I)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"[ \t\xa0]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


# ---------------------------------------------------------------- état

def charger_etat():
    if ETAT.exists():
        return json.loads(ETAT.read_text(encoding="utf-8"))
    return {"dernier_id_educarriere": None, "envoyees": [], "file_attente": [], "vues": []}


def sauver_etat(etat):
    ETAT.parent.mkdir(exist_ok=True)
    etat["vues"] = etat["vues"][-5000:]
    ETAT.write_text(json.dumps(etat, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- filtrage

def pertinente(titre):
    t = sans_accents(titre)
    if any(re.search(p, t) for p in config.TITRE_NEGATIF):
        return False
    return any(re.search(p, t) for p in config.TITRE_POSITIF)


def experience_exigee(desc):
    """Plus petit nombre d'années d'expérience exigé dans l'offre (0 si non précisé)."""
    d = sans_accents(desc)
    annees = []
    for m in re.finditer(r"(\d{1,2})\s*(?:a|-|à|/)?\s*(\d{1,2})?\s*\+?\s*ans?\s*(?:minimum\s*)?(?:d.|de\s)?(?:une\s)?experience", d):
        annees.append(int(m.group(1)))
    for m in re.finditer(r"experience[^.\n]{0,40}?(?:minimum|au moins|d.au moins|de)\s*(\d{1,2})\s*ans", d):
        annees.append(int(m.group(1)))
    return min(annees) if annees else 0


def score(offre):
    d = sans_accents(offre["titre"] + " " + offre.get("description", ""))
    s = sum(1 for c in config.COMPETENCES if re.search(r"\b" + re.escape(c) + r"\b", d))
    if re.search(r"junior|stagiaire|stage|debutant|jeune diplome", d):
        s += 3
    return s


def date_limite_ok(offre):
    dl = offre.get("date_limite")
    return not dl or dl >= AUJOURDHUI.isoformat()


# ---------------------------------------------------------------- Educarriere

EDU = "https://emploi.educarriere.ci"


def edu_dernier_id():
    # au réveil du PC le réseau met parfois quelques minutes à revenir : on réessaie pendant ~8 min
    for essai in range(8):
        r = get(EDU + "/page/all")
        ids = [int(x) for x in re.findall(r"offre-(\d+)-", r.text)] if r is not None and r.ok else []
        if ids:
            return max(ids)
        print(f"Educarriere : liste illisible (essai {essai + 1}/8), nouvel essai dans 60 s")
        time.sleep(60)
    return None


def edu_offre(oid):
    r = get(f"{EDU}/offre-{oid}-x.html")
    if not r or r.status_code != 200:
        return None
    m = re.search(r"<title>(.*?) - Offres d'emploi", r.text, re.S)
    if not m:
        return None  # identifiant inexistant : le site renvoie la page d'accueil
    titre = html.unescape(m.group(1)).strip()
    t = texte(r.text)
    offre = {"source": "educarriere", "source_nom": "Educarriere.ci", "id": str(oid),
             "titre": titre.title() if titre.isupper() else titre,
             "url": f"{EDU}/offre-{oid}-x.html"}
    m = re.search(r"Date limite\s*\n?\s*(\d{2})/(\d{2})/(\d{4})", t)
    if m:
        offre["date_limite"] = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    m = re.search(re.escape(titre) + r"\s*\n\s*(.+?)\s*\n\s*Emploi", t)
    if m:
        offre["entreprise"] = m.group(1).strip()
    m = re.search(r"Lieu\s*\n\s*(.+)", t)
    if m:
        offre["lieu"] = m.group(1).strip()
    i, j = t.find("Détails de l'offre"), t.find("Avis important")
    desc = t[i:j] if i >= 0 else t
    offre["description"] = desc[:6000]
    # adresse de candidature : bloc officiel du site, sinon adresses citées dans l'offre
    m = re.search(r"transmettre votre candidature (?:à l'adresse suivante|via le lien suivant)\s*:\s*(\S+)", desc)
    cible = m.group(1) if m else ""
    emails = [e for e in EMAIL_RE.findall(cible) or EMAIL_RE.findall(desc)
              if e.lower() not in config.EMAILS_EXCLUS]
    if emails:
        offre["email"] = emails[0].rstrip(".")
    elif cible.startswith("http"):
        offre["lien_candidature"] = cible
    m = re.search(r"Objet\s*(?:du mail|de l.e-?mail|du courriel)?\s*:\s*[«\"]?\s*([^\n»\"]{5,120})", desc, re.I)
    if m:
        offre["objet_demande"] = m.group(1).strip().rstrip(".")
    return offre


def educarriere(etat):
    dernier = edu_dernier_id()
    if not dernier:
        print("Educarriere : impossible de lire la liste des offres")
        return []
    debut = etat["dernier_id_educarriere"] or dernier - int(os.environ.get("SCAN_INITIAL", config.SCAN_INITIAL))
    ids = list(range(debut + 1, dernier + 31))
    print(f"Educarriere : lecture des offres {ids[0]} à {ids[-1]}")
    with ThreadPoolExecutor(max_workers=4) as pool:
        resultats = list(pool.map(edu_offre, ids))
    trouvees = [o for o in resultats if o]
    if trouvees:
        etat["dernier_id_educarriere"] = max(int(o["id"]) for o in trouvees)
    offres = [o for o in trouvees if pertinente(o["titre"])]
    print(f"  {len(trouvees)} offres lues, {len(offres)} correspondent au profil")
    return offres


# ---------------------------------------------------------------- sites sans e-mail (à faire soi-même)

def emploi_ci():
    res = []
    for page in range(3):
        r = get("https://www.emploi.ci/recherche-jobs-cote-ivoire",
                params={"f[0]": "im_field_offre_metiers:31", "page": page})
        if not r:
            break
        for slug, oid in re.findall(r'href="/offre-emploi-cote-ivoire/([a-z0-9-]+)-(\d+)"', r.text):
            titre = slug.replace("-", " ")
            if pertinente(titre):
                res.append({"source": "emploi.ci", "id": oid, "titre": titre.capitalize(),
                            "url": f"https://www.emploi.ci/offre-emploi-cote-ivoire/{slug}-{oid}"})
    return res


def rmo():
    r = get("https://www.rmo-jobcenter.com/flux-rss/filiales/cote-d-ivoire/offres.xml")
    if not r:
        return []
    r.encoding = "iso-8859-1"
    res = []
    for item in re.findall(r"<item>(.*?)</item>", r.text, re.S):
        titre = re.search(r"<title><!\[CDATA\[(.*?)\]\]>", item, re.S)
        lien = re.search(r"<link>(.*?)</link>", item)
        if titre and lien and pertinente(titre.group(1)):
            res.append({"source": "rmo", "id": lien.group(1), "titre": titre.group(1).strip(),
                        "url": lien.group(1)})
    return res


# ---------------------------------------------------------------- envoi

def copie_cachee():
    """Adresses en copie cachée de chaque candidature (fichier local, non publié sur GitHub)."""
    f = ICI / "copie_cachee.txt"
    if not f.exists():
        return []
    return [l.strip() for l in f.read_text(encoding="utf-8").splitlines() if "@" in l and not l.startswith("#")]


def envoyer(dest, sujet, corps, piece=None, nom_piece=None, bcc=()):
    msg = EmailMessage()
    msg["From"] = f"{config.CANDIDAT['nom']} <{os.environ['GMAIL_USER']}>"
    msg["To"] = dest
    if bcc:
        msg["Bcc"] = ", ".join(bcc)  # send_message retire cet en-tête : le recruteur ne voit pas ces adresses
    msg["Subject"] = sujet
    msg.set_content(corps)
    if piece:
        msg.add_attachment(Path(piece).read_bytes(), maintype="application", subtype="pdf",
                           filename=nom_piece)
    # coupure internet (adresse introuvable, délai dépassé) : on attend et on réessaie pendant ~5 min
    for essai in range(6):
        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
                s.login(os.environ["GMAIL_USER"], os.environ["GMAIL_APP_PASSWORD"])
                s.send_message(msg)
            return
        except (socket.gaierror, ConnectionError, TimeoutError, smtplib.SMTPServerDisconnected):
            if essai == 5:
                raise
            print(f"  connexion perdue, nouvel essai dans 60 s ({essai + 1}/5)")
            time.sleep(60)


def recap(envoyees, attente, manuelles, erreurs):
    l = [f"Récapitulatif du {AUJOURDHUI.strftime('%d/%m/%Y')}", ""]
    l.append(f"Candidatures envoyées aujourd'hui : {len(envoyees)}")
    if len(envoyees) < config.OBJECTIF_PAR_JOUR:
        l.append(f"(Objectif de {config.OBJECTIF_PAR_JOUR} non atteint : pas assez d'offres adaptées "
                 "avec une adresse e-mail. Postule aux offres ci-dessous.)")
    for o in envoyees:
        l.append(f"  - {o['titre']} | {o.get('entreprise', '?')} | {o['email']} | {o['url']}")
    if erreurs:
        l += ["", "Échecs d'envoi :"] + [f"  - {e}" for e in erreurs]
    l += ["", f"En attente pour demain : {len(attente)}"]
    l += ["", f"À postuler toi-même ({len(manuelles)} nouvelles offres, candidature en ligne) :"]
    par_source = {}
    for o in manuelles:
        par_source.setdefault(o["source"], []).append(o)
    for src, offres in par_source.items():
        l += ["", f"[{src}] {len(offres)} offre(s)"]
        for o in offres[:15]:
            details = " | ".join(x for x in (o.get("entreprise"), o.get("lieu")) if x)
            l.append(f"  - {o['titre']}" + (f" ({details})" if details else "") + f" : {o['url']}")
        if len(offres) > 15:
            l.append(f"  ... et {len(offres) - 15} autres")
    return "\n".join(l)


# ---------------------------------------------------------------- programme principal

def verifier_proprietaire():
    """Cet agent postule au nom de son propriétaire : il refuse de tourner avec un autre compte Gmail.
    Seule l'empreinte SHA-256 de l'adresse figure dans le code public, jamais l'adresse elle-même."""
    adresse = os.environ.get("GMAIL_USER", "").strip().lower()
    if hashlib.sha256(adresse.encode()).hexdigest() != config.PROPRIETAIRE_SHA256:
        sys.exit("Ce compte Gmail n'est pas celui du propriétaire de l'agent. Pour l'utiliser pour vous-même, "
                 "remplacez CANDIDAT et PROPRIETAIRE_SHA256 dans config.py par vos propres informations.")


def main():
    test = "--test" in sys.argv
    verifier_proprietaire()
    etat = charger_etat()
    deja_emails = {e["email"].lower() for e in etat["envoyees"]}
    vues = set(etat["vues"])

    nouvelles = educarriere(etat)
    if not nouvelles and etat["dernier_id_educarriere"] is None:
        print("ATTENTION : Educarriere inaccessible, principale source d'adresses e-mail.")
    manuelles = []

    def collecter(nom, fn):
        try:
            res = [o for o in fn(get) if pertinente(o["titre"])]
        except Exception as e:  # une plateforme en panne ne bloque pas les autres
            print(f"{nom} : erreur {e}")
            return []
        print(f"{nom} : {len(res)} offres correspondent au profil")
        return res

    # Novojob : on lit le détail des offres pertinentes pour trouver une adresse e-mail
    for o in collecter("Novojob", sources.novojob):
        if f"novojob:{o['id']}" not in vues:
            sources.novojob_details(o, get, texte, EMAIL_RE)
            if pertinente(o["titre"]):
                (nouvelles if o.get("email") else manuelles).append(o)
    manuelles += collecter("Agence Emploi Jeunes", sources.agepe)
    manuelles += collecter("LinkedIn", sources.linkedin)
    for fn in sources.TELETRAVAIL:
        manuelles += collecter(fn.__name__, fn)
    for o in nouvelles:
        cle = f"{o['source']}:{o['id']}"
        if cle in vues:
            continue
        vues.add(cle)
        if not date_limite_ok(o):
            continue
        exp = experience_exigee(o["description"])
        if exp > config.EXPERIENCE_MAX_ANS:
            print(f"  ignorée ({exp} ans d'exp.) : {o['titre']}")
            continue
        if o.get("email"):
            o["score"] = score(o)
            etat["file_attente"].append(o)
        elif o.get("lien_candidature"):
            manuelles.append({**o, "url": o["lien_candidature"]})

    for o in emploi_ci() + rmo():
        manuelles.append(o)
    uniques = {}
    for o in manuelles:
        uniques.setdefault(f"{o['source']}:{o['id']}", o)
    manuelles = list(uniques.values())
    deja_manuelles = set(etat.get("manuelles_vues", []))
    manuelles_nouvelles = [o for o in manuelles if f"{o['source']}:{o['id']}" not in deja_manuelles]
    etat["manuelles_vues"] = (list(deja_manuelles) + [f"{o['source']}:{o['id']}" for o in manuelles_nouvelles])[-3000:]

    # file d'attente : offres encore ouvertes, une seule candidature par recruteur
    file = [o for o in etat["file_attente"] if date_limite_ok(o) and pertinente(o["titre"])
            and o["email"].lower() not in deja_emails]
    file.sort(key=lambda o: (-o.get("score", 0), o.get("date_limite") or "9999"))

    envoyees, erreurs = [], []
    for o in file:
        if len(envoyees) >= config.MAX_PAR_JOUR:
            break
        if o["email"].lower() in deja_emails:
            continue
        sujet, corps = rediger(o)
        if test:
            print(f"\n=== À : {o['email']}\nObjet : {sujet}\n{corps}")
        else:
            try:
                envoyer(o["email"], sujet, corps, ICI / config.CV_PDF, config.CV_NOM_FICHIER, copie_cachee())
                time.sleep(config.PAUSE_ENTRE_ENVOIS)
            except Exception as e:  # on continue avec les autres offres
                erreurs.append(f"{o['titre']} ({o['email']}) : {e}")
                continue
        deja_emails.add(o["email"].lower())
        envoyees.append(o)

    ids_envoyes = {(o["source"], o["id"]) for o in envoyees}
    etat["file_attente"] = [o for o in file if (o["source"], o["id"]) not in ids_envoyes
                            and o["email"].lower() not in deja_emails][:200]
    rapport = recap(envoyees, etat["file_attente"], manuelles_nouvelles, erreurs)
    print("\n" + rapport)

    if test:
        print("\n(Mode test : rien n'a été envoyé ni enregistré.)")
        return
    for o in envoyees:
        etat["envoyees"].append({"date": AUJOURDHUI.isoformat(), "source": o["source"], "id": o["id"],
                                 "titre": o["titre"], "entreprise": o.get("entreprise"),
                                 "email": o["email"], "url": o["url"]})
    etat["vues"] = list(vues)
    sauver_etat(etat)
    try:
        envoyer(os.environ["GMAIL_USER"], f"[Agent candidatures] {len(envoyees)} envoyées le "
                f"{AUJOURDHUI.strftime('%d/%m')}", rapport)
    except Exception as e:
        print(f"Récapitulatif non envoyé : {e}")


if __name__ == "__main__":
    main()
