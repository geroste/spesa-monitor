"""Iper La grande i: volantini.iper.it elenca i volantini di ogni punto vendita; la pagina
di ogni volantino ha la casella "Cerca prodotti" (indirizzo ...?query=nutella) e riceve le
offerte del negozio in forma di dati: descrizione, prezzo finale, prezzo al kg/litro."""
from __future__ import annotations

import json
import re
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup

from comune import Offerta, Volantino, apri, chiudi_cookie, prezzi_da_offerte, riquadro, ricerche
from dates import parse_dates
from products import parse_quantity

HOME = "https://volantini.iper.it/"


def titolo(txt: str) -> str:
    t = re.split(r"\bdal\b", txt, flags=re.I)[0]
    return " ".join(t.split()).title()[:60] or "Volantino"


def elenco(html: str, base: str, alias: str, negozio: str) -> list[Volantino]:
    soup = BeautifulSoup(html, "html.parser")
    rx = rf"/punti-vendita/{re.escape(alias)}/"
    out, seen = [], {}
    for a in soup.find_all("a", href=True):
        if not re.search(rx, a["href"]):
            continue
        href = urljoin(base, a["href"]).rstrip("/")
        txt = riquadro(a, rx)
        if href in seen:                       # stesso volantino: immagine + titolo
            if len(txt) > len(seen[href].extra["txt"]):
                seen[href].extra["txt"] = txt
            continue
        v = Volantino(negozio, "", href, href.rsplit("/", 1)[-1], extra={"txt": txt})
        seen[href] = v
        out.append(v)
    for v in out:
        v.dal, v.al = parse_dates(v.extra["txt"])
        v.titolo = titolo(v.extra.pop("txt"))
    return out


def volantini(ctx, neg) -> list[Volantino]:
    """La pagina si costruisce piano piano: si aspetta che compaiano i volantini del negozio
    (fino a 30 secondi) e, se non arrivano, si ricarica e si prova la pagina del punto vendita."""
    sel = f'a[href*="/punti-vendita/{neg.codice}/"]'
    for url in (neg.pagina or HOME, neg.pagina or HOME,
                f"{HOME}punti-vendita/{neg.codice}/"):
        page = apri(ctx, url, 1_000)
        try:
            try:
                page.wait_for_selector(sel, timeout=30_000, state="attached")
                page.wait_for_timeout(2_000)
            except Exception:
                print(f"   Iper: i volantini non sono comparsi su {url}, riprovo")
                continue
            out = elenco(page.content(), page.url, neg.codice, neg.nome)
            if out:
                return out
        finally:
            page.close()
    return []


def _props(el: dict) -> dict:
    return {p.get("code"): p.get("values") or [] for p in el.get("properties") or []}


def offerte_da_json(d: dict) -> list[Offerta]:
    out = []
    for el in d.get("elements") or []:
        pr = _props(el)
        prezzo = (pr.get("END-PRICE") or [None])[0]
        if not prezzo:
            continue
        desc = " ".join([el.get("description") or ""] + [str(x) for x in pr.get("DESCRIPTION", [])])
        testo = " ".join(desc.split())
        mu = ((pr.get("MEASURE-UNIT") or [""])[0] or "").upper()
        unita = {"KG": "kg", "L": "l", "LT": "l"}.get(mu)
        noti = {}
        al_kg = (pr.get("END-KG-LT-PRICE") or [0])[0]
        if unita and al_kg:
            noti[unita] = float(al_kg)
        elif unita and not parse_quantity(testo).get(unita):
            noti[unita] = float(prezzo)        # venduto a peso: il prezzo è già al kg
        out.append(Offerta(testo, float(prezzo), noti))
    return out


def prezzi(ctx, neg, vol: Volantino, prodotti):
    page = ctx.new_page()
    risposte: list[dict] = []

    def on_response(resp):
        u = resp.url
        if "/products" in u and "query=" in u and "json" in resp.headers.get("content-type", ""):
            try:
                risposte.append(json.loads(resp.text()))
            except Exception:
                pass

    page.on("response", on_response)
    tutte, ids, cercate = [], set(), 0
    try:
        for p in prodotti:
            for q in ricerche(p):
                prima = len(risposte)
                page.goto(f"{vol.url}/?query={quote(q.lower())}", wait_until="domcontentloaded")
                if cercate == 0 and len(risposte) == prima:
                    chiudi_cookie(page)
                for _ in range(20):                 # aspetta la risposta della ricerca
                    if len(risposte) > prima:
                        break
                    page.wait_for_timeout(500)
                cercate += len(risposte) > prima
                if cercate == 0:
                    break                         # nessuna ricerca: è un catalogo da sfogliare
                for d in risposte[prima:]:
                    for o in offerte_da_json(d):
                        if o.testo not in ids:
                            ids.add(o.testo)
                            tutte.append(o)
            if cercate == 0:
                break
        if cercate == 0:
            page.close()
            # catalogo senza elenco delle offerte: si sfogliano le pagine e si leggono con l'OCR
            import fonte_generico
            return fonte_generico.prezzi(ctx, neg, vol, prodotti)
        vol.letto = True
        vol.offerte = len(tutte)
        vol.esito = f"letto: {len(tutte)} offerte simili ai tuoi prodotti"
        return prezzi_da_offerte(tutte, prodotti, neg.nome, vol)
    finally:
        page.close()
