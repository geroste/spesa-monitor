"""Lettura dei volantini di una catena. Ogni file fonte_*.py ha due funzioni:
    volantini(ctx, negozio) -> elenco dei volantini del punto vendita
    prezzi(ctx, negozio, volantino, prodotti) -> prezzi dei prodotti del foglio

Esselunga: la pagina del negozio elenca le promozioni in corso; ogni promozione ha la
pagina "Scopri tutte le offerte" con una ricerca che restituisce le offerte del negozio
già in forma di dati (nome, prezzo, prezzo al kg/litro, fine validità)."""
from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup

from comune import Offerta, Volantino, apri, prezzi_da_offerte, riquadro, ricerche
from dates import parse_dates

LINK = r"volantino-digitale\.([^./]+)\.([a-z0-9]+)\.(\d+)\.html"
SFOGLIA = r"/volantini/volantino\.[^\"']+\.html"
API = "/services/istituzionale35/digital-grid.condition:basic.abbrev:{abb}.codPromo:{cod}.q:{q}.page:0.rows:60.json"


def titolo(txt: str) -> str:
    t = re.split(r"\b(?:dal|fino al)\b", txt, flags=re.I)[0]
    t = re.sub(r"(Sfoglia il volantino|Scopri tutte le offerte|\(apri in un nuovo tab\)|Altri \d+ gg)", "", t)
    return " ".join(t.split())[:60] or "Promozione"


def elenco(html: str, base: str, negozio: str) -> list[Volantino]:
    soup = BeautifulSoup(html, "html.parser")
    # le "altre promozioni" in fondo valgono per tutti i negozi: le escludiamo
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        m = re.search(LINK, a["href"])
        if not m or m.group(3) in seen:
            continue
        seen.add(m.group(3))
        txt = riquadro(a, LINK)
        dal, al = parse_dates(txt)
        out.append(Volantino(negozio, titolo(txt), urljoin(base, a["href"]), m.group(3), dal, al,
                             extra={"abbrev": m.group(2).upper()}))
    # promozioni solo "da sfogliare" (senza elenco delle offerte): le segnaliamo comunque
    for a in soup.find_all("a", href=True):
        if re.search(SFOGLIA, a["href"]) and a["href"] not in seen:
            txt, el = riquadro(a, SFOGLIA, con_elemento=True)
            if any(re.search(LINK, x["href"]) for x in el.find_all("a", href=True)):
                continue          # ha anche l'elenco delle offerte: già contato sopra
            seen.add(a["href"])
            dal, al = parse_dates(txt)
            if not (dal or al):
                continue          # cataloghi permanenti senza date (es. "Occasioni speciali")
            out.append(Volantino(negozio, titolo(txt), urljoin(base, a["href"]), "", dal, al,
                                 esito="solo da sfogliare: non contiene offerte con prezzo",
                                 extra={"solo_sfoglia": True}))
    return out


def volantini(ctx, neg) -> list[Volantino]:
    page = apri(ctx, neg.pagina, 3_000)
    try:
        return elenco(page.content(), page.url, neg.nome)
    finally:
        page.close()


def offerte_da_json(d: dict) -> list[Offerta]:
    out = []
    items = []
    for it in d.get("items") or []:
        items += it.get("related_items") or [it]       # le "famiglie" contengono più varianti
    for it in items:
        title = it.get("title") or ""
        promo = (it.get("promozioni_prezzoPromo") or [None])[0] or it.get("prezzo")
        if not title or title.startswith("Parent_") or not promo:
            continue
        noti = {}
        al_prezzo = (it.get("promozioni_prezzoPromoAl") or [0])[0]
        mis = ((it.get("promozioni_misuraPrezzoPromoAl") or [""])[0] or it.get("misuraPrezzoAl") or "").upper()
        if al_prezzo and mis in ("KG", "LT", "L"):
            noti["kg" if mis == "KG" else "l"] = float(al_prezzo)
        fine = (it.get("promozioni_dataFinePromoArticolo") or [None])[0]
        al = date.fromisoformat(fine[:10]) if fine else None
        mecc = (it.get("promozioni_desMeccanica") or [""])[0]
        # "Punti Fragola": il prezzo vale solo usando i punti della carta, va controllato
        fragola = "fragola" in (mecc or "").lower()
        out.append(Offerta(f"{title} ({mecc})" if mecc else title, float(promo), noti, al,
                           incerta=fragola))
    return out


def prezzi(ctx, neg, vol: Volantino, prodotti):
    if vol.extra.get("solo_sfoglia"):
        return []
    page = apri(ctx, vol.url, 2_000)
    tutte, ids = [], set()
    try:
        for p in prodotti:
            for q in ricerche(p):
                url = API.format(abb=vol.extra["abbrev"], cod=vol.codice, q=quote(q.lower()))
                txt = page.evaluate("u => fetch(u, {credentials: 'include'}).then(r => r.text())", url)
                try:
                    d = json.loads(txt)
                except ValueError:
                    raise RuntimeError(f"risposta non valida dalla ricerca Esselunga: {txt[:120]}")
                for o in offerte_da_json(d):
                    if o.testo not in ids:
                        ids.add(o.testo)
                        tutte.append(o)
        vol.letto = True
        vol.offerte = len(tutte)
        vol.esito = f"letto: {len(tutte)} offerte simili ai tuoi prodotti"
        return prezzi_da_offerte(tutte, prodotti, neg.nome, vol)
    finally:
        page.close()
