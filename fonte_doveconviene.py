"""Volantini pubblicati su DoveConviene (ShopFully), usati per le catene senza un elenco
di offerte sul proprio sito: Lidl, Eurospin, In's, Unes, Crai, Aldi, Coop, MD, Famila,
Conad, Penny, Bennet...

Per ogni volantino il visualizzatore riceve le immagini delle pagine e la posizione di ogni
riquadro con un'offerta. Il programma ritaglia ogni riquadro e lo legge con l'OCR, uno per
uno (molto più preciso dell'OCR della pagina intera). In più usa i nomi e i prezzi delle
offerte che la pagina del volantino riporta già in testo.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

import config
import gemini
import ocr
from comune import (Offerta, Volantino, apri, chiudi_cookie, fuori_tempo, prezzi_da_offerte,
                    riquadro)
from dates import parse_dates
from products import build_candidate, matches

PAGES = "https://shopfully-publication-api.global.ssl.fastly.net/publication_pages/it_it/{pid}/1?format=all"
ENR = "https://shopfully-publication-api.global.ssl.fastly.net/publication_pages/it_it/{pid}/enr/1"


# ---------------------------------------------------------------- elenco volantini
def elenco(html: str, base: str, slug: str, negozio: str) -> list[Volantino]:
    soup = BeautifulSoup(html, "html.parser")
    rx = rf"/{re.escape(slug)}/volantino/.*flyerId=(\d+)"
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = urljoin(base, a["href"])
        m = re.search(rx, href)
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        txt = riquadro(a, rx)
        dal, al = parse_dates(txt)
        url = re.sub(r"&utm.*$", "", href)
        out.append(Volantino(negozio, f"Volantino {m.group(1)}", url, m.group(1), dal, al))
    return out


def volantini(ctx, neg) -> list[Volantino]:
    page = apri(ctx, neg.pagina, 3_000)
    try:
        slug = neg.codice or neg.pagina.rstrip("/").rsplit("/", 1)[-1]
        return elenco(page.content(), page.url, slug, neg.nome)
    finally:
        page.close()


# ---------------------------------------------------------------- dati del volantino
def titolo_da_html(html: str) -> str:
    m = re.search(r"volantino [^,<\"]+, [^<\"-]+ - ([^<\"]{3,60})", html, re.I)
    if not m:
        return ""
    t = m.group(1)
    try:                                         # "1\u00b0" scritto nel codice della pagina
        t = json.loads(f'"{t}"')
    except ValueError:
        pass
    return " ".join(t.split())


def pid_da_html(html: str) -> str:
    m = re.search(r'"publicationId"\s*:\s*"it_it_(\d+)"', html)
    return m.group(1) if m else ""


def offerte_da_html(html: str) -> list[Offerta]:
    """Le offerte che la pagina del volantino riporta in testo (nome e prezzo)."""
    out = []
    soup = BeautifulSoup(html, "html.parser")
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(s.string or "")
        except ValueError:
            continue
        for it in d if isinstance(d, list) else [d]:
            if not isinstance(it, dict) or it.get("@type") != "Product":
                continue
            offers = it.get("offers") or {}
            try:
                prezzo = float(str(offers.get("price", "")).replace(",", "."))
            except ValueError:
                continue
            nome = " ".join(x for x in (it.get("name"), it.get("description")) if x)
            out.append(Offerta(" ".join(nome.split()), prezzo))
    return out


def immagini_pagine(pages: dict) -> list[tuple[int, str]]:
    """(numero pagina, indirizzo dell'immagine più grande) per ogni pagina."""
    out = []
    for k, p in pages.items():
        reps = [r for r in p.get("pageRepresentationDescriptors") or [] if r.get("type") == "image"]
        if not reps:
            continue
        best = max(reps, key=lambda r: (r.get("width", 0) * r.get("height", 0),
                                        ".jpeg" in r["pageRepresentation"]["resourcePath"]))
        out.append((int(p.get("pageNumber") or k), "https://" + best["pageRepresentation"]["resourcePath"]))
    return sorted(out)


def riquadri(enr: dict) -> dict[int, list[tuple[float, float, float, float]]]:
    """Per pagina: i riquadri delle offerte (x, y, larghezza, altezza in frazioni)."""
    out: dict = {}
    for k, items in (enr or {}).items():
        if not isinstance(items, list):          # es. {"status": 404}: nessun riquadro
            continue
        for it in items:
            s = (it.get("crop_shape") or {}) if isinstance(it, dict) else {}
            if not s.get("width"):
                continue
            pg = int(it.get("firstPageNumber") or k)
            out.setdefault(pg, []).append((s["x"], s["y"], s["width"], s["height"]))
    return out


# ---------------------------------------------------------------- lettura
def _scarica(ctx, url: str, dest: Path) -> Path | None:
    if dest.exists() and dest.stat().st_size > 1000:
        return dest
    try:
        r = ctx.request.get(url, timeout=60_000)
        if not r.ok:
            return None
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(r.body())
        return dest
    except Exception:
        return None


def leggi_riquadro(img, box, prodotti, negozio, vol, cache_dir: Path):
    """OCR di un solo riquadro: nome, formato e prezzo stanno tutti lì dentro."""
    from PIL import Image
    W, H = img.size
    x, y, w, h = box
    m = 0.01
    crop = img.crop((max(0, int((x - m) * W)), max(0, int((y - m) * H)),
                     min(W, int((x + w + m) * W)), min(H, int((y + h + m) * H))))
    if crop.width < 40 or crop.height < 40:
        return [], ""
    if crop.width < 900:                       # l'OCR legge meglio le scritte grandi
        f = 900 / crop.width
        crop = crop.resize((900, int(crop.height * f)), Image.LANCZOS)
    key = hashlib.sha1(crop.tobytes()).hexdigest()[:16]
    p = cache_dir / f"r_{key}.png"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        crop.save(p)
    out, testi = [], []
    for words, cw, ch, cimg, _ in ocr.pages_of(p):
        testo = ocr.text_of(words)
        testi.append(testo)
        prezzi = ocr.price_candidates(words)
        if not prezzi:
            continue
        diag = (cw ** 2 + ch ** 2) ** 0.5
        for prod in prodotti:
            if not matches(prod, testo):
                continue
            ancore = ocr._anchors(words, prod) or words

            def punti(c):        # prezzo grande e vicino al nome del prodotto
                _, w, _ = c
                d = min(((w.cx - a.cx) ** 2 + (w.cy - a.cy) ** 2) ** 0.5 for a in ancore) / diag
                return w.h * (1 - min(d / 0.6, 0.9))

            prezzo, w0, conf = max(prezzi, key=punti)
            c = build_candidate(prod, negozio, "volantino", testo, prezzo, vol.url, vol.al,
                                uncertain=conf < config.OCR_MIN_CONF, allow_no_unit=True,
                                flyer=vol.titolo)
            if c:
                c = gemini.correggi(crop, prod, c)    # se attivo: rilettura con Gemini
            if c:
                out.append(c)
    return out, " ".join(testi)


def _prezzo_txt(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def completa_offerte(testuali, ocr_cands, testi, prodotti, negozio, vol):
    """Le offerte scritte nella pagina hanno nome e prezzo ma non il formato: lo si prende dal
    riquadro del volantino che riporta lo stesso prezzo. Se l'OCR ha già trovato la stessa
    offerta (stesso prodotto e prezzo) con il formato, quella testuale non serve."""
    out = []
    for c in testuali:
        if c.unit_price is not None:
            out.append(c)
            continue
        if any(o.product == c.product and abs(o.price - c.price) < 0.01 and o.unit_price
               for o in ocr_cands):
            continue
        prod = next(p for p in prodotti if p.name == c.product)
        nuovo = None
        for t in testi:
            if _prezzo_txt(c.price) in t.replace(".", ","):
                nuovo = build_candidate(prod, negozio, "volantino", f"{c.text} | {t}", c.price,
                                        c.url, c.valid_to, uncertain=True, allow_no_unit=True,
                                        flyer=c.flyer)
                if nuovo and nuovo.unit_price is not None:
                    break
        out.append(nuovo if nuovo and nuovo.unit_price is not None else c)
    return out


def prezzi(ctx, neg, vol: Volantino, prodotti):
    from PIL import Image
    got: dict = {}

    def on_response(resp):
        m = re.search(r"publication/it_it_(\d+)", resp.url)
        if m and "pid" not in got:
            got["pid"] = m.group(1)

    ctx.on("response", on_response)
    page = ctx.new_page()
    try:
        page.goto(vol.url, wait_until="domcontentloaded")
        chiudi_cookie(page)
        for _ in range(30):
            if "pid" in got:
                break
            page.wait_for_timeout(500)
        html = page.content()
    finally:
        page.close()
        ctx.remove_listener("response", on_response)

    vol.titolo = titolo_da_html(html) or vol.titolo
    testuali = prezzi_da_offerte(offerte_da_html(html), prodotti, neg.nome, vol)
    out = list(testuali)
    pid = pid_da_html(html) or got.get("pid")
    if not pid:
        vol.esito = "pagine del volantino non trovate (solo le offerte scritte nella pagina)"
        vol.letto = bool(out)
        return out
    cache = Path(config.CACHE_DIR, "doveconviene", pid)
    try:
        pages = json.loads(ctx.request.get(PAGES.format(pid=pid), timeout=60_000).text())
        boxes = riquadri(json.loads(ctx.request.get(ENR.format(pid=pid), timeout=60_000).text()))
    except Exception as e:
        vol.esito = f"dati del volantino non leggibili: {e}"
        return out
    n_pag = n_riq = 0
    ocr_cands, testi = [], []
    for num, url in immagini_pagine(pages):
        if fuori_tempo():
            break
        f = _scarica(ctx, url, cache / f"pagina_{num:03d}{Path(url).suffix}")
        if not f:
            continue
        n_pag += 1
        if boxes.get(num):
            img = Image.open(f).convert("RGB")
            for b in boxes[num]:
                n_riq += 1
                cs, t = leggi_riquadro(img, b, prodotti, neg.nome, vol, cache)
                ocr_cands += cs
                testi.append(t)
        else:                                   # pagina senza riquadri: OCR della pagina
            for c in ocr.candidates_from_file(f, prodotti, neg.nome, vol.url, vol.al):
                c.flyer = vol.titolo
                ocr_cands.append(c)
            testi += [ocr.text_of(w) for w, *_ in ocr.pages_of(f)]
    out = completa_offerte(testuali, ocr_cands, testi, prodotti, neg.nome, vol) + ocr_cands
    vol.letto = n_pag > 0
    vol.offerte = n_riq or n_pag
    vol.esito = (f"letto: {n_pag} pagine, {n_riq} riquadri letti con l'OCR" if n_riq
                 else f"letto: {n_pag} pagine, OCR della pagina intera")
    return out
