"""Plateformes supplémentaires : sites ivoiriens, LinkedIn (lecture publique) et télétravail.

Chaque fonction renvoie une liste d'offres {source, id, titre, url, entreprise?, lieu?, email?}.
Les offres avec un e-mail de candidature sont envoyées automatiquement ; les autres vont dans le
récapitulatif « à postuler toi-même ».
"""
import datetime as dt
import html
import json
import re
import time
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import config


def _date_rss(s):
    """« Mon, 01 Dec 2026 10:00:00 +0000 » -> « 2026-12-01 » (None si illisible)."""
    try:
        return parsedate_to_datetime(s.strip()).date().isoformat()
    except (TypeError, ValueError, AttributeError):
        return None


def _date_unix(n):
    try:
        return dt.datetime.fromtimestamp(int(n), dt.timezone.utc).date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None

# Télétravail : on écarte seulement les offres réservées à des pays précis (USA, Inde...).
REMOTE_OK = re.compile(r"worldwide|anywhere|global|emea|francophone|france|international", re.I)
REMOTE_EXCLU = re.compile(r"\b(usa?|united states|canada|uk|united kingdom|latam|latin america|"
                          r"north america|americas|india|brazil|philippines|australia|germany|"
                          r"poland|spain|mexico|argentina|pakistan|asia|apac|israel|china)\b", re.I)


AFRIQUE = re.compile(r"africa|afrique|c[oô]te d.ivoire|ivory|senegal|s[ée]n[ée]gal|ghana|nigeria|"
                     r"kenya|cameroon|cameroun|benin|b[ée]nin|togo|mali|burkina|morocco|maroc|"
                     r"tunisia|tunisie|rwanda|ethiopia|egypt|south africa", re.I)


def _remote_accepte(lieu):
    """Accepte seulement les postes ouverts depuis la Côte d'Ivoire : monde entier, Afrique,
    EMEA, francophonie, ou lieu non précisé. Les postes réservés à un autre pays sont écartés."""
    lieu = (lieu or "").strip()
    if not lieu or re.fullmatch(r"remote|télétravail|teletravail", lieu, re.I):
        return True
    if REMOTE_EXCLU.search(lieu) or re.search(r"\bonly\b", lieu, re.I):
        return False
    return bool(REMOTE_OK.search(lieu) or AFRIQUE.search(lieu))


def _inertia(r):
    m = re.search(r'data-page="([^"]*)"', r.text)
    return json.loads(html.unescape(m.group(1)))["props"] if m else {}


def _json(r):
    try:
        return r.json() if r is not None and r.status_code == 200 else None
    except ValueError:
        return None


# ------------------------------------------------------------------ Côte d'Ivoire

def novojob(get):
    res, vus = [], set()
    for start in (0, 50, 100):
        r = get("https://www.novojob.com/cote-d-ivoire/offres-d-emploi",
                params={"tmpl": "dynamic", "layout": "default_results", "start": start})
        if not r:
            break
        for url, oid, slug in re.findall(
                r'href="(https://www\.novojob\.com/cote-d-ivoire/offres-d-emploi/offre-d-emploi/'
                r'cote-d-ivoire/(\d+)-([a-z0-9-]+))"', r.text):
            if oid not in vus:
                vus.add(oid)
                res.append({"source": "novojob", "source_nom": "Novojob", "id": oid,
                            "titre": slug.replace("-", " ").capitalize(), "url": url})
        time.sleep(1)
    return res


def novojob_details(o, get, texte, email_re):
    """Lit l'offre : vrai titre, description et éventuelle adresse de candidature."""
    r = get(o["url"])
    if not r:
        return o
    m = re.search(r"<h1[^>]*>(.*?)</h1>", r.text, re.S)
    if m:
        o["titre"] = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() or o["titre"]
    t = texte(r.text)
    o["description"] = t[:6000]
    emails = [e for e in email_re.findall(t) if "novojob" not in e.lower()
              and e.lower() not in config.EMAILS_EXCLUS]
    if emails:
        o["email"] = emails[0].rstrip(".")
    return o


def agepe(get):
    res, vus = [], set()
    for mot in config.AGEPE_MOTS:
        r = get("https://agenceemploijeunes.ci/offres-emploi", params={"search": mot})
        if not r:
            continue
        offres = _inertia(r).get("offres", {})
        for o in offres.get("data", []) if isinstance(offres, dict) else []:
            if o["id"] in vus:
                continue
            vus.add(o["id"])
            res.append({"source": "agepe", "source_nom": "Agence Emploi Jeunes", "id": o["id"],
                        "titre": o["titre"].strip(), "entreprise": o.get("entreprise"),
                        "lieu": o.get("localisation"), "date_limite": o.get("date_fin"),
                        "url": f"https://agenceemploijeunes.ci/offres-emploi/{o['slug']}"})
        time.sleep(1)
    return res


# ------------------------------------------------------------------ LinkedIn (offres publiques, sans connexion)

def linkedin(get):
    """Offres publiées ces dernières 24 h, en Côte d'Ivoire et en télétravail international.
    LinkedIn interdit les candidatures automatiques : elles sont seulement listées dans le récap."""
    recherches = [(k, "Côte d'Ivoire", "") for k in config.LINKEDIN_MOTS_CI]
    recherches += [(k, "Worldwide", "2") for k in config.LINKEDIN_MOTS_REMOTE]
    res, vus = [], set()
    for mots, lieu, remote in recherches:
        url = ("https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?"
               f"keywords={quote(mots)}&location={quote(lieu)}&start=0"
               # Côte d'Ivoire : 7 derniers jours (peu d'offres) ; télétravail : 24 h
               + ("&f_TPR=r86400" if remote else "&f_TPR=r604800")
               + (f"&f_WT={remote}" if remote else ""))
        r = get(url)
        if not r or r.status_code != 200:
            continue
        for carte in r.text.split("<li")[1:]:
            lien = re.search(r'href="(https://[a-z]+\.linkedin\.com/jobs/view/[^"?]+)', carte)
            titre = re.search(r'base-search-card__title">\s*(.*?)\s*<', carte, re.S)
            if not lien or not titre:
                continue
            jid = re.search(r"-(\d+)$", lien.group(1))
            jid = jid.group(1) if jid else lien.group(1)
            if jid in vus:
                continue
            vus.add(jid)
            ent = re.search(r'base-search-card__subtitle">.*?>\s*(.*?)\s*<', carte, re.S)
            loc = re.search(r'job-search-card__location">\s*(.*?)\s*<', carte, re.S)
            if remote and not _remote_accepte(html.unescape(loc.group(1)) if loc else ""):
                continue  # poste sur site dans un autre pays
            res.append({"source": "linkedin télétravail" if remote else "linkedin", "id": jid,
                        "titre": html.unescape(titre.group(1)),
                        "entreprise": html.unescape(ent.group(1)) if ent else None,
                        "lieu": html.unescape(loc.group(1)) if loc else None,
                        "url": lien.group(1)})
        time.sleep(2)
    return res


# ------------------------------------------------------------------ télétravail international

def remotive(get):
    res = []
    for cat in ("software-dev", "data", "ai-ml"):
        d = _json(get("https://remotive.com/api/remote-jobs", params={"category": cat, "limit": 100}))
        for j in (d or {}).get("jobs", []):
            if _remote_accepte(j.get("candidate_required_location")):
                res.append({"source": "remotive", "source_nom": "Remotive", "langue": "en", "id": str(j["id"]),
                            "titre": j["title"], "entreprise": j.get("company_name"), "url": j["url"],
                            "lieu": j.get("candidate_required_location"), "publiee": j.get("publication_date"),
                            "description": j.get("description", "")})
    return res


def remoteok(get):
    d = _json(get("https://remoteok.com/api")) or []
    return [{"source": "remoteok", "source_nom": "RemoteOK", "langue": "en", "id": str(j.get("id")),
             "titre": j.get("position", ""), "entreprise": j.get("company"), "url": j.get("url"),
             "lieu": j.get("location"), "publiee": j.get("date"), "description": j.get("description", "")}
            for j in d[1:] if isinstance(j, dict) and j.get("position")
            and _remote_accepte(j.get("location"))]


def jobicy(get):
    res = []
    for tag in ("developer", "python", "data", "javascript", "flutter"):
        d = _json(get("https://jobicy.com/api/v2/remote-jobs", params={"count": 50, "tag": tag}))
        for j in (d or {}).get("jobs", []):
            if _remote_accepte(j.get("jobGeo")):
                res.append({"source": "jobicy", "source_nom": "Jobicy", "langue": "en", "id": str(j["id"]),
                            "titre": html.unescape(j["jobTitle"]), "entreprise": j.get("companyName"),
                            "url": j["url"], "lieu": j.get("jobGeo"), "publiee": j.get("pubDate"),
                            "description": j.get("jobDescription", "")})
    return res


def weworkremotely(get):
    res = []
    for cat in ("remote-programming-jobs", "remote-full-stack-programming-jobs",
                "remote-front-end-programming-jobs", "remote-back-end-programming-jobs"):
        r = get(f"https://weworkremotely.com/categories/{cat}.rss")
        if not r:
            continue
        for item in re.findall(r"<item>(.*?)</item>", r.text, re.S):
            t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", item, re.S)
            l = re.search(r"<link>(.*?)</link>", item)
            reg = re.search(r"<region>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</region>", item, re.S)
            desc = re.search(r"<description>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</description>", item, re.S)
            pub = re.search(r"<pubDate>(.*?)</pubDate>", item, re.S)
            if not t or not l:
                continue
            ent, _, titre = html.unescape(t.group(1)).partition(": ")
            if _remote_accepte(reg.group(1) if reg else ""):
                res.append({"source": "weworkremotely", "source_nom": "We Work Remotely", "langue": "en",
                            "id": l.group(1), "titre": titre or ent, "entreprise": ent if titre else None,
                            "url": l.group(1), "lieu": reg.group(1) if reg else None,
                            "publiee": _date_rss(pub.group(1)) if pub else None,
                            "description": html.unescape(desc.group(1)) if desc else ""})
    return res


def arbeitnow(get):
    d = _json(get("https://www.arbeitnow.com/api/job-board-api")) or {}
    return [{"source": "arbeitnow", "source_nom": "Arbeitnow", "langue": "en", "id": j["slug"],
             "titre": j["title"], "entreprise": j.get("company_name"), "url": j["url"], "lieu": "Remote",
             "publiee": _date_unix(j.get("created_at")),
             "description": j.get("description", "")}
            for j in d.get("data", []) if j.get("remote")]


TELETRAVAIL = [remotive, remoteok, jobicy, weworkremotely, arbeitnow]
