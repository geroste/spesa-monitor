"""Lettura dei volantini di una catena. Ogni file fonte_*.py ha due funzioni:
    volantini(ctx, negozio) -> elenco dei volantini del punto vendita
    prezzi(ctx, negozio, volantino, prodotti) -> prezzi dei prodotti del foglio

Esselunga: la pagina del negozio elenca le promozioni in corso; ogni promozione ha la
pagina "Scopri tutte le offerte" con una ricerca che restituisce le offerte del negozio
già in forma di dati (nome, prezzo, prezzo al kg/litro, fine validità).

Molti volantini esistono anche "da sfogliare" a pagine: lì ci sono offerte che l'elenco digitale
non riporta (per esempio i "Prezzi Corti"). Le pagine hanno quasi sempre il testo vero
(uno strato SVG): lo si legge direttamente, senza OCR. Le pagine che non l'hanno hanno uno
strato con le sole scritte, che si legge con l'OCR (molto più pulito della pagina intera)."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup

import config
import ocr
from comune import (Offerta, Volantino, apri, fuori_tempo, prezzi_da_offerte, riquadro,
                    ricerche)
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
            digitali = [re.search(LINK, x["href"]) for x in el.find_all("a", href=True)]
            digitali = [m for m in digitali if m]
            if digitali:          # ha anche l'elenco delle offerte: si legge anche a pagine
                for v in out:
                    if v.codice == digitali[0].group(3) and "sfoglia" not in v.extra:
                        v.extra["sfoglia"] = urljoin(base, a["href"])
                continue
            seen.add(a["href"])
            dal, al = parse_dates(txt)
            if not (dal or al):
                continue          # cataloghi permanenti senza date (es. "Occasioni speciali")
            out.append(Volantino(negozio, titolo(txt), urljoin(base, a["href"]), "", dal, al,
                                 extra={"solo_sfoglia": True,
                                        "sfoglia": urljoin(base, a["href"])}))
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


# ---------------------------------------------------------------- versione a pagine
_NS = "{http://www.w3.org/2000/svg}"
_STRETTI = set(",.;:'!|il1()")


def parole_svg(svg: str) -> tuple[list, float, float]:
    """Parole con la loro posizione dallo strato di testo SVG di una pagina.
    Ogni <text> ha transform="matrix(s 0 0 s e f) scale(1,-1)" dentro un gruppo che capovolge
    l'asse verticale; i <tspan> danno la posizione di ogni lettera (in unità di s)."""
    root = ET.fromstring(svg)
    vb = (root.get("viewBox") or "").split()
    W = float(vb[2]) if len(vb) == 4 else float(re.sub(r"[^\d.]", "", root.get("width", "0")))
    H = float(vb[3]) if len(vb) == 4 else float(re.sub(r"[^\d.]", "", root.get("height", "0")))
    parole = []
    for el in root.iter(f"{_NS}text"):
        m = re.search(r"matrix\(([^)]+)\)", el.get("transform") or "")
        if not m:
            continue
        a, _, _, d, e, f = (float(v) for v in m.group(1).replace(",", " ").split())
        s = abs(d) or abs(a)
        spans = list(el.iter(f"{_NS}tspan")) or [el]
        for sp in spans:
            testo = sp.text or ""
            if not testo.strip():
                continue
            xs = [float(v) for v in (sp.get("x") or "0").split()]
            if len(xs) < len(testo):        # posizioni mancanti: lettere da 0,55
                xs += [xs[-1] + 0.55 * (k + 1) for k in range(len(testo) - len(xs))]
            dy = float((sp.get("y") or "0").split()[0])
            base = H - (f - s * dy)         # linea di base, dall'alto della pagina
            corrente = []

            def chiudi():
                if corrente:
                    t = "".join(c for c, _ in corrente)
                    x0 = e + s * corrente[0][1]
                    ultimo, xu = corrente[-1]
                    x1 = e + s * (xu + (0.3 if ultimo in _STRETTI else 0.6))
                    parole.append(ocr.Word(t, x0, base - 0.75 * s, x1, base + 0.2 * s, 99.0))
                    corrente.clear()

            for k, c in enumerate(testo):
                if c.isspace():
                    chiudi()
                    continue
                if corrente and xs[k] - corrente[-1][1] > 1.2:   # grande salto: altra parola
                    chiudi()
                corrente.append((c, xs[k]))
            chiudi()
    return parole, W, H


def _iframe(html: str) -> str:
    m = re.search(r"https://www\.esselunga\.it/cdn/volantini/[^\"'#]+?/index\.html", html)
    return m.group(0) if m else ""


def leggi_sfoglia(ctx, url: str, prodotti, negozio: str, vol: Volantino):
    """Legge il volantino a pagine. Ritorna (prezzi trovati, pagine lette, pagine col testo vero)."""
    from PIL import Image
    page = apri(ctx, url, 3_000)
    try:
        src = _iframe(page.content())
        if not src:
            for fr in page.frames:
                if "/cdn/volantini/" in fr.url:
                    src = fr.url.split("#")[0]
    finally:
        page.close()
    if not src:
        raise RuntimeError("visualizzatore del volantino non trovato")
    base = src.rsplit("/", 1)[0] + "/files/assets/"
    pager = json.loads(ctx.request.get(base + "pager.js", timeout=60_000).text())
    pagine = pager.get("pages") or {}
    cache = Path(config.CACHE_DIR, "esselunga", re.sub(r"\W+", "_", src.split("/volantini/")[-1]))
    cache.mkdir(parents=True, exist_ok=True)
    out, lette, vere = [], 0, 0
    for k in sorted((x for x in pagine if str(x).isdigit()), key=int):   # salta "defaults" ecc.
        if fuori_tempo():
            break
        info, n = pagine[k], f"{int(k):04d}"
        try:
            if info.get("vectorText"):
                r = ctx.request.get(base + f"common/page-vectorlayers/{n}.svg", timeout=60_000)
                if r.ok:
                    words, W, H = parole_svg(r.text())
                    out += ocr.candidates_from_page(words, W, H, prodotti, negozio, vol.url, vol.al)
                    lette += 1
                    vere += 1
                    continue
            # niente testo vero: OCR dello strato con le sole scritte (alla risoluzione massima)
            sizes = info.get("textSizes") or []
            cartella, nome = (("page-textlayers", f"page{n}_{len(sizes)}.png") if sizes and info.get("textLayer")
                              else ("page-html5-substrates", f"page{n}_5.jpg"))
            f = cache / nome
            if not f.exists():
                r = ctx.request.get(base + f"common/{cartella}/{nome}", timeout=60_000)
                if not r.ok:
                    continue
                f.write_bytes(r.body())
                if f.suffix == ".png":       # scritte su sfondo trasparente: sfondo bianco
                    im = Image.open(f).convert("RGBA")
                    bianco = Image.new("RGBA", im.size, "white")
                    Image.alpha_composite(bianco, im).convert("RGB").save(f)
            out += ocr.candidates_from_file(f, prodotti, negozio, vol.url, vol.al)
            lette += 1
        except Exception as e:                # una pagina difettosa non ferma le altre
            print(f"      pagina {k}: {e}")
    for c in out:
        c.flyer = vol.titolo
    return out, lette, vere


def prezzi(ctx, neg, vol: Volantino, prodotti):
    out = [] if vol.extra.get("solo_sfoglia") else prezzi_digitali(ctx, neg, vol, prodotti)
    sf = vol.extra.get("sfoglia")
    if sf and not fuori_tempo():
        try:
            cs, lette, vere = leggi_sfoglia(ctx, sf, prodotti, neg.nome, vol)
            nuove = 0
            for c in cs:      # la stessa offerta già trovata nell'elenco digitale non si ripete
                if not any(o.product == c.product and abs(o.price - c.price) < 0.01 for o in out):
                    out.append(c)
                    nuove += 1
            nota = f"a pagine: {lette} pagine lette ({vere} col testo vero), {nuove} prezzi in più"
        except Exception as e:
            lette = 0
            nota = f"versione a pagine non leggibile: {str(e)[:100]}"
        vol.esito = f"{vol.esito}; {nota}" if vol.esito else f"letto {nota}"
        if vol.extra.get("solo_sfoglia"):
            vol.letto = "non leggibile" not in nota
            vol.offerte = lette if vol.letto else 0
    return out


def prezzi_digitali(ctx, neg, vol: Volantino, prodotti):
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
