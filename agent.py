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
DEBUT = time.time()
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")

session = requests.Session()
session.headers.update(UA)


def get(url, timeout=15, **kw):
    # 2 essais de 15 s au plus : une page qui ne répond pas coûte ~35 s, et non plus ~2 min
    for essai in range(2):
        try:
            r = session.get(url, timeout=timeout, **kw)
            r.encoding = r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else "utf-8"
            return r
        except requests.RequestException:
            time.sleep(5)
    return None


def heure():
    return dt.datetime.now().strftime("%H:%M:%S")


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


def teletravail(offre):
    return offre.get("langue") == "en" or offre.get("source") == "linkedin télétravail"


def a_abidjan(offre):
    """Offre en Côte d'Ivoire située à Abidjan, ou sans ville précisée. Le télétravail est toujours accepté."""
    if teletravail(offre):
        return True
    lieu = sans_accents(offre.get("lieu") or "").strip(" .,-")
    if not lieu or re.fullmatch(r"(en )?(cote d.ivoire|ci|rci|ivory coast)", lieu):
        return True
    return bool(re.search(config.QUARTIERS_ABIDJAN, lieu))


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


def date_limite_iso(offre):
    """Date limite de l'offre au format AAAA-MM-JJ (accepte aussi JJ/MM/AAAA et les dates avec heure), sinon None."""
    dl = str(offre.get("date_limite") or "").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", dl)
    if m:
        return m.group(0)
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", dl)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return None


def date_limite_ok(offre, date_obligatoire=False):
    """Vrai si la date limite n'est pas dépassée. Sans date connue : accepté, sauf si date_obligatoire."""
    dl = date_limite_iso(offre)
    if not dl:
        return not date_obligatoire and not offre.get("date_limite")
    return dl >= AUJOURDHUI.isoformat()


def il_y_a(jours):
    return (AUJOURDHUI - dt.timedelta(days=jours)).isoformat()


def trop_ancienne(offre):
    """Offre publiée il y a plus de AGE_MAX_OFFRE_JOURS (sites sans date limite, ex. télétravail)."""
    publiee = date_limite_iso({"date_limite": offre.get("publiee")})
    return bool(publiee) and publiee < il_y_a(config.AGE_MAX_OFFRE_JOURS)


def encore_valable(offre):
    """Date limite non dépassée, offre pas trop ancienne, et pas restée trop longtemps en file d'attente."""
    ajoutee = offre.get("ajoutee")
    return (date_limite_ok(offre) and not trop_ancienne(offre)
            and not (ajoutee and not offre.get("date_limite") and ajoutee < il_y_a(config.AGE_MAX_OFFRE_JOURS)))


# ---------------------------------------------------------------- Educarriere

EDU = "https://emploi.educarriere.ci"


def edu_dernier_id():
    # au réveil du PC le réseau met parfois quelques minutes à revenir : on réessaie pendant ~8 min
    for essai in range(8):
        r = get(EDU + "/page/all", timeout=60)  # grosse page (~300 Ko), parfois lente à venir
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
    print(f"[{heure()}] Educarriere : lecture des offres {ids[0]} à {ids[-1]}")
    with ThreadPoolExecutor(max_workers=6) as pool:
        resultats = list(pool.map(edu_offre, ids))
    trouvees = [o for o in resultats if o]
    if trouvees:
        etat["dernier_id_educarriere"] = max(int(o["id"]) for o in trouvees)
    offres = [o for o in trouvees if pertinente(o["titre"])]
    print(f"  {len(trouvees)} offres lues, {len(offres)} correspondent au profil")
    return offres


def spontanees_educarriere(etat, deja_emails):
    """Remonte le temps sur Educarriere (quelques centaines d'offres par passage, ~6 mois au total) et garde
    les offres du domaine ENCORE OUVERTES (date limite non dépassée) avec une adresse e-mail : réserve d'offres
    antérieures, utilisée quand les offres du jour ne suffisent pas. Candidature normale au poste, pas spontanée."""
    haut = etat.get("dernier_id_educarriere")
    if not haut:
        return
    curseur = etat.get("spontane_curseur") or haut
    limite = haut - config.SPONTANEES_PROFONDEUR
    if curseur <= limite:
        return
    ids = list(range(curseur, max(limite, curseur - config.SPONTANEES_PAR_PASSAGE), -1))
    print(f"[{heure()}] Offres antérieures encore ouvertes : lecture des offres {ids[-1]} à {ids[0]}")
    # par paquets, avec un temps maximal : si Educarriere est lent, on s'arrête et on reprend au prochain passage
    anciennes, debut, lus = [], time.time(), 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for i in range(0, len(ids), 12):
            if time.time() - debut > config.TEMPS_MAX_ANTERIEURES:
                print(f"  Educarriere trop lent : arrêt après {lus} offres, reprise au prochain passage")
                break
            paquet = ids[i:i + 12]
            anciennes += [o for o in pool.map(edu_offre, paquet) if o]
            lus += len(paquet)
    if not lus:
        return
    etat["spontane_curseur"] = ids[lus - 1] - 1
    reserve = etat.setdefault("spontanees", [])
    connus = {o["email"].lower() for o in reserve} | deja_emails
    for o in anciennes:
        # seulement les offres encore ouvertes : pas de candidature pour une offre dont la date limite est dépassée
        if (o.get("email") and pertinente(o["titre"]) and a_abidjan(o) and o["email"].lower() not in connus
                and date_limite_ok(o, date_obligatoire=True)
                and experience_exigee(o["description"]) <= config.EXPERIENCE_MAX_ANS):
            o["score"] = score(o)
            o["anterieure"] = True
            for cle in ("description", "lien_candidature"):
                o.pop(cle, None)
            reserve.append(o)
            connus.add(o["email"].lower())
    print(f"  {len(anciennes)} anciennes offres lues ; réserve de recruteurs : {len(reserve)}")


# ---------------------------------------------------------------- e-mail sur les autres plateformes

PLATEFORMES_RE = re.compile(config.EMAILS_PLATEFORMES, re.I)
NON_RECRUTEMENT_RE = re.compile(r"accommodation|accessib|disabilit|handicap|privacy|gdpr|dpo|legal|security|"
                                r"press|media|abuse|support@|help@|billing|invoice|sales@|info@|contact@", re.I)
CANDIDATURE_RE = re.compile(r"\bcv\b|curriculum|resume|résumé|candidature|postuler|dossier|lettre de motivation|"
                            r"apply|application|send (us )?your|envoy|adress(er|ez)|recrutement|recruit|hiring", re.I)
NOMS_SOURCES = {"agepe": "Agence Emploi Jeunes", "emploi.ci": "Emploi.ci", "rmo": "RMO Jobcenter",
                "novojob": "Novojob"}


def trouver_email(o):
    """Cherche une adresse de candidature dans la description de l'offre, sinon dans sa page."""
    o.setdefault("source_nom", NOMS_SOURCES.get(o["source"], o["source"]))
    desc = o.get("description") or ""
    if not desc and o.get("url"):
        r = get(o["url"])
        if r is not None and r.ok:
            desc = r.text
    desc = texte(desc) if "<" in desc else desc
    o["description"] = desc[:8000]
    # on ne garde qu'une adresse citée pour POSTULER (« envoyez votre CV à… », « apply at… ») :
    # jamais les contacts accessibilité, confidentialité, presse ou support des grandes entreprises
    for m in EMAIL_RE.finditer(desc):
        e = m.group(0).rstrip(".")
        if PLATEFORMES_RE.search(e) or NON_RECRUTEMENT_RE.search(e) or e.lower() in config.EMAILS_EXCLUS:
            continue
        contexte = desc[max(0, m.start() - 160):m.start()].lower()
        if NON_RECRUTEMENT_RE.search(contexte[-80:]):
            continue
        if CANDIDATURE_RE.search(contexte):
            o["email"] = e
            break
    return o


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

def envoyer(dest, sujet, corps, piece=None, nom_piece=None):
    msg = EmailMessage()
    msg["From"] = f"{config.CANDIDAT['nom']} <{os.environ['GMAIL_USER']}>"
    msg["To"] = dest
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
        genre = ("[offre antérieure] " if o.get("anterieure") else "[spontanée] " if o.get("spontanee")
                 else "[télétravail] " if o.get("langue") == "en" else "")
        if o.get("date_limite"):
            genre += f"(limite {date_limite_iso(o) or o['date_limite']}) "
        l.append(f"  - {genre}{o['titre']} | {o.get('entreprise') or '?'} | {o['email']} | {o['url']}")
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
    # garde-fou si l'agent est relancé dans la journée (tâche rattrapée, lancement manuel) : un seul passage par jour
    if not test and "--force" not in sys.argv and etat.get("derniere_execution") == AUJOURDHUI.isoformat():
        print("Passage du jour déjà effectué.")
        return
    deja_emails = {e["email"].lower() for e in etat["envoyees"]}
    vues = dict.fromkeys(etat["vues"])  # dict : garde l'ordre, pour ne conserver que les plus récentes

    nouvelles = educarriere(etat)
    if not nouvelles and etat["dernier_id_educarriere"] is None:
        print("ATTENTION : Educarriere inaccessible, principale source d'adresses e-mail.")
    manuelles = []

    def collecter(nom, fn):
        try:
            res = [o for o in fn(get) if pertinente(o["titre"]) and a_abidjan(o) and not trop_ancienne(o)]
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
        vues[cle] = None
        if not encore_valable(o) or not a_abidjan(o):
            continue
        exp = experience_exigee(o["description"])
        if exp > config.EXPERIENCE_MAX_ANS:
            print(f"  ignorée ({exp} ans d'exp.) : {o['titre']}")
            continue
        if o.get("email"):
            o["score"] = score(o)
            o["ajoutee"] = AUJOURDHUI.isoformat()
            o.pop("description", None)
            etat["file_attente"].append(o)
        elif o.get("lien_candidature"):
            manuelles.append({**o, "url": o["lien_candidature"]})

    for o in emploi_ci() + rmo():
        if a_abidjan(o):
            manuelles.append(o)
    uniques = {}
    for o in manuelles:
        uniques.setdefault(f"{o['source']}:{o['id']}", o)
    manuelles = list(uniques.values())
    deja_manuelles = set(etat.get("manuelles_vues", []))
    manuelles_nouvelles = [o for o in manuelles if f"{o['source']}:{o['id']}" not in deja_manuelles]
    # liste ordonnée (plus anciennes d'abord) : la coupe [-3000:] garde bien les plus récentes
    etat["manuelles_vues"] = (etat.get("manuelles_vues", [])
                              + [f"{o['source']}:{o['id']}" for o in manuelles_nouvelles])[-3000:]

    # toutes plateformes (sauf LinkedIn, qui interdit l'automatisation) : on cherche une adresse e-mail
    # de candidature dans la description ou la page de chaque nouvelle offre
    a_lire = [o for o in manuelles_nouvelles if not o["source"].startswith("linkedin")][:120]
    print(f"[{heure()}] Recherche d'adresses e-mail dans {len(a_lire)} offres")
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(trouver_email, a_lire))
    restantes, trouvees = [], 0
    for o in manuelles_nouvelles:
        if (o.get("email") and encore_valable(o)
                and experience_exigee(o.get("description", "")) <= config.EXPERIENCE_MAX_ANS):
            o["score"] = score(o)
            o["ajoutee"] = AUJOURDHUI.isoformat()
            o.pop("description", None)
            etat["file_attente"].append(o)
            trouvees += 1
        else:
            o.pop("description", None)
            restantes.append(o)
    manuelles_nouvelles = restantes
    print(f"Autres plateformes : {trouvees} offre(s) avec une adresse e-mail de candidature")

    # file d'attente : offres encore ouvertes, une seule candidature par recruteur
    file = [o for o in etat["file_attente"] if encore_valable(o) and pertinente(o["titre"]) and a_abidjan(o)
            and o["email"].lower() not in deja_emails]
    file.sort(key=lambda o: (-o.get("score", 0), o.get("date_limite") or "9999"))

    envoyees, erreurs = [], []

    def postuler(o):
        if o["email"].lower() in deja_emails:
            return
        if not encore_valable(o):  # dernière vérification juste avant l'envoi
            print(f"  ignorée (date limite dépassée ou offre trop ancienne) : {o['titre']}")
            return
        sujet, corps = rediger(o)
        if test:
            print(f"\n=== À : {o['email']}\nObjet : {sujet}\n{corps}")
        else:
            try:
                envoyer(o["email"], sujet, corps, ICI / config.CV_PDF, config.CV_NOM_FICHIER)
            except Exception as e:  # on continue avec les autres offres
                erreurs.append(f"{o['titre']} ({o['email']}) : {e}")
                return
            # enregistré tout de suite : si le PC s'éteint en plein envoi, on ne réécrit pas au même recruteur
            etat["envoyees"].append({"date": AUJOURDHUI.isoformat(), "source": o["source"], "id": o["id"],
                                     "titre": o["titre"], "entreprise": o.get("entreprise"),
                                     "email": o["email"], "url": o["url"],
                                     "date_limite": date_limite_iso(o),
                                     "anterieure": bool(o.get("anterieure")),
                                     "spontanee": bool(o.get("spontanee"))})
            sauver_etat(etat)
            time.sleep(config.PAUSE_ENTRE_ENVOIS)
        deja_emails.add(o["email"].lower())
        envoyees.append(o)

    for o in file:
        if len(envoyees) >= config.MAX_PAR_JOUR:
            break
        postuler(o)

    # pas assez d'offres du jour : offres Educarriere des derniers mois encore ouvertes
    if len(envoyees) < config.OBJECTIF_PAR_JOUR:
        spontanees_educarriere(etat, deja_emails)
        reserve = sorted((o for o in etat.get("spontanees", []) if o["email"].lower() not in deja_emails
                          and date_limite_ok(o, date_obligatoire=True)),
                         key=lambda o: -o.get("score", 0))
        for o in reserve:
            if len(envoyees) >= config.OBJECTIF_PAR_JOUR:
                break
            postuler(o)
        # on retire de la réserve les recruteurs déjà contactés et les offres expirées (ou sans date limite)
        etat["spontanees"] = [o for o in etat.get("spontanees", []) if o["email"].lower() not in deja_emails
                              and date_limite_ok(o, date_obligatoire=True)]

    ids_envoyes = {(o["source"], o["id"]) for o in envoyees}
    etat["file_attente"] = [o for o in file if (o["source"], o["id"]) not in ids_envoyes
                            and o["email"].lower() not in deja_emails][:200]
    rapport = recap(envoyees, etat["file_attente"], manuelles_nouvelles, erreurs)
    print("\n" + rapport)
    print(f"\n[{heure()}] Durée totale : {int(time.time() - DEBUT) // 60} min {int(time.time() - DEBUT) % 60} s")

    if test:
        print("\n(Mode test : rien n'a été envoyé ni enregistré.)")
        return
    etat["vues"] = list(vues)
    etat["derniere_execution"] = AUJOURDHUI.isoformat()
    sauver_etat(etat)
    try:
        envoyer(os.environ["GMAIL_USER"], f"[Agent candidatures] {len(envoyees)} envoyées le "
                f"{AUJOURDHUI.strftime('%d/%m')}", rapport)
    except Exception as e:
        print(f"Récapitulatif non envoyé : {e}")


if __name__ == "__main__":
    main()
