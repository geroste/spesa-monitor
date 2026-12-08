"""Lettura "classica" di un volantino fatto di pagine: PDF con testo (lettura esatta)
oppure immagini lette con l'OCR. La usano Carrefour e qualsiasi supermercato nuovo
per cui nel foglio è indicata la pagina del volantino."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

import config
import ocr
from comune import Volantino, apri, chiudi_cookie, fuori_tempo, riquadro
from dates import parse_dates
from products import norm

IMAGE_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}
LINK_VOL = r"volantin|flyer|catalog|sfoglia|leaflet"


def leggi_file(path: Path, prodotti, negozio: str, vol: Volantino):
    """Legge un PDF o un'immagine: ritorna (prezzi, pagine lette, pagine con OCR)."""
    out, pagine, con_ocr = [], 0, 0
    tag = f"{norm(negozio).replace(' ', '-')}_{path.stem}"
    for words, w, h, img, i in ocr.pages_of(path):
        pagine += 1
        con_ocr += img is not None and not isinstance(img, ocr._PaginaPdf)
        for c in ocr.candidates_from_page(words, w, h, prodotti, negozio, vol.url, vol.al,
                                          img, tag=f"{tag}_p{i}"):
            c.flyer = vol.titolo
            out.append(c)
        if fuori_tempo():
            break
    return out, pagine, con_ocr


def leggi_files(files: list[Path], prodotti, negozio: str, vol: Volantino, origine: str):
    out, pagine, con_ocr = [], 0, 0
    for f in files:
        c, p, o = leggi_file(f, prodotti, negozio, vol)
        out += c
        pagine += p
        con_ocr += o
    vol.letto = pagine > 0
    vol.offerte = pagine
    if pagine:
        modo = "testo del PDF" if con_ocr == 0 else \
            "OCR" if con_ocr == pagine else f"testo del PDF + OCR su {con_ocr} pagine"
        vol.esito = f"letto ({origine}): {pagine} pagine, {modo}"
    return out


def cattura_pagine(ctx, url: str, dest: Path, tag: str) -> list[Path]:
    """Apre il visualizzatore, lo sfoglia e salva il PDF o le immagini delle pagine."""
    dest.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    seen: set[str] = set()

    def on_response(resp):
        ct = resp.headers.get("content-type", "")
        try:
            if "pdf" in ct or resp.url.lower().split("?")[0].endswith(".pdf"):
                body, ext = resp.body(), ".pdf"
            elif ct.startswith("image/") and "svg" not in ct and "gif" not in ct:
                body = resp.body()
                if len(body) < config.OCR_MIN_IMAGE_BYTES:
                    return
                ext = "." + ct.split("/")[1].split(";")[0].replace("jpeg", "jpg")
            else:
                return
        except Exception:
            return
        key = re.sub(r"[?#].*$", "", resp.url)
        if key in seen:
            return
        seen.add(key)
        p = dest / f"{tag}_{len(saved):03d}{ext}"
        p.write_bytes(body)
        saved.append(p)

    page = ctx.new_page()
    page.on("response", on_response)
    try:
        page.goto(url, wait_until="domcontentloaded")
        chiudi_cookie(page)
        page.wait_for_timeout(3_000)
        before, still = -1, 0
        for _ in range(config.OCR_MAX_PAGES):
            page.keyboard.press("ArrowRight")
            page.mouse.wheel(0, 1600)
            page.wait_for_timeout(900)
            still = still + 1 if len(saved) == before else 0
            if still >= 5:          # niente di nuovo da un po': volantino finito
                break
            before = len(saved)
    except Exception as e:
        print(f"   volantino non sfogliabile ({url}): {e}")
    finally:
        page.close()
    pdfs = [p for p in saved if p.suffix == ".pdf"]
    return pdfs or saved


def scarica_pdf(ctx, url: str, dest: Path) -> Path | None:
    if dest.exists() and dest.stat().st_size > 1000:
        return dest
    try:
        r = ctx.request.get(url, timeout=120_000)
        body = r.body() if r.ok else b""
    except Exception as e:
        print(f"   PDF non scaricato ({url}): {e}")
        return None
    if body[:4] != b"%PDF":
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(body)
    return dest


# ---------------------------------------------------------------- supermercato qualsiasi
def volantini(ctx, neg) -> list[Volantino]:
    """Pagina indicata nel foglio: i link a volantini con le date accanto."""
    page = apri(ctx, neg.pagina, 3_000)
    try:
        soup = BeautifulSoup(page.content(), "html.parser")
        base = page.url
    finally:
        page.close()
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = urljoin(base, a["href"])
        if href in seen or not re.search(LINK_VOL, href.lower()) or href.rstrip("/") == base.rstrip("/"):
            continue
        txt = riquadro(a, LINK_VOL)
        dal, al = parse_dates(txt)
        if not (dal or al):
            continue
        seen.add(href)
        out.append(Volantino(neg.nome, txt[:60], href, hashlib.sha1(href.encode()).hexdigest()[:12],
                             dal, al))
    if not out:   # la pagina È il volantino
        out.append(Volantino(neg.nome, "Volantino", neg.pagina,
                             hashlib.sha1(neg.pagina.encode()).hexdigest()[:12]))
    return out


def prezzi(ctx, neg, vol: Volantino, prodotti):
    dest = Path(config.CACHE_DIR, "volantini", vol.codice)
    files = sorted(p for p in dest.glob("*") if p.suffix.lower() in IMAGE_EXT) \
        if (dest / "fatto").exists() else []
    if not files:
        files = cattura_pagine(ctx, vol.url, dest, "pag")
        if files:
            (dest / "fatto").write_text(vol.url)
    if not files:
        vol.esito = "pagine del volantino non trovate"
        return []
    return leggi_files(files, prodotti, neg.nome, vol, "pagine")
