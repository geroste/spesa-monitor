"""Carrefour: la pagina volantini del punto vendita elenca i volantini con le date; ogni
volantino si può scaricare in PDF (pulsante "Scarica il pdf"). Il PDF contiene il testo,
quindi nomi e prezzi si leggono esattamente; l'OCR serve solo per le pagine senza testo."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

import config
from comune import Volantino, apri, riquadro
from dates import parse_dates
import fonte_generico as generico

PDF = "https://gdodig-car.youroperator.it/api/v1/geteditions/dwnpdfedition.php?id_edizione={id}"


def titolo(txt: str) -> str:
    t = re.split(r"\b(?:dal|fino al)\b", txt, flags=re.I)[0]
    t = re.sub(r"(?i)\b(sfoglia|scopri|vai al volantino|volantino)\b", " ", t)
    return " ".join(t.split())[:60] or "Volantino"


def titolo_da_url(url: str) -> str:
    """.../-volantino-...-0416-piu-prendi-meno-spendi-carrefour-iper-57158-carrefour-iper/57158"""
    m = re.search(r"-\d{4}-(.+?)-carrefour(?:-[a-z]+)*-\d+-[^/]*/\d+/?$", url)
    return m.group(1).replace("-", " ").capitalize() if m else ""


def elenco(html: str, base: str, negozio: str) -> list[Volantino]:
    soup = BeautifulSoup(html, "html.parser")
    store_path = re.sub(r"https?://[^/]+", "", base).rstrip("/")
    rx = re.escape(store_path) + r"/[^\"'#?]*/(\d{4,7})/?$"
    out, seen = [], {}
    for a in soup.find_all("a", href=True):
        href = urljoin(base, a["href"])
        m = re.search(rx, re.sub(r"https?://[^/]+", "", href))
        if not m:
            continue
        txt = riquadro(a, rx)
        if m.group(1) in seen:
            if len(txt) > len(seen[m.group(1)].extra["txt"]):
                seen[m.group(1)].extra["txt"] = txt
            continue
        v = Volantino(negozio, "", href, m.group(1), extra={"txt": txt})
        seen[m.group(1)] = v
        out.append(v)
    for v in out:
        txt = v.extra.pop("txt")
        v.dal, v.al = parse_dates(txt)
        v.titolo = titolo_da_url(v.url) or titolo(txt)
    return out


def volantini(ctx, neg) -> list[Volantino]:
    page = apri(ctx, neg.pagina, 3_000)
    try:
        return elenco(page.content(), page.url, neg.nome)
    finally:
        page.close()


def prezzi(ctx, neg, vol: Volantino, prodotti):
    pdf = generico.scarica_pdf(ctx, PDF.format(id=vol.codice),
                               Path(config.CACHE_DIR, "carrefour", f"{vol.codice}.pdf"))
    if pdf:
        return generico.leggi_files([pdf], prodotti, neg.nome, vol, "PDF")
    print(f"   {vol.titolo}: PDF non disponibile, sfoglio le pagine")
    return generico.prezzi(ctx, neg, vol, prodotti)
