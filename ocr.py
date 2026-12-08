"""Lettura dei volantini con OCR e ricerca dei prodotti nelle pagine.

Per ogni pagina:
  1. se è un PDF con testo vero, usa quello (niente OCR, niente errori);
  2. altrimenti OCR con Tesseract in italiano, tenendo le coordinate di ogni parola;
  3. i bollini colorati dei prezzi vengono letti a parte: cifre grandi = euro,
     cifre piccole in alto = centesimi (1 + 19 = 1,19 €);
  4. per ogni prodotto del foglio: trova il nome nella pagina, prende la zona attorno,
     sceglie il prezzo più grande e più vicino, ricava il formato e il prezzo unitario.
Il risultato dell'OCR di ogni immagine viene salvato in cache/ per non rifarlo.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import config
import gemini
from dates import parse_dates
from products import Candidate, Product, build_candidate, matches, norm, token_match


@dataclass
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    conf: float = 100.0

    @property
    def h(self):
        return self.y1 - self.y0

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2


def _find_poppler():
    """Su Windows cerca Poppler in C:\\poppler (sul server online non serve)."""
    import glob
    import os
    import shutil
    if shutil.which("pdftoppm"):
        return None
    hits = glob.glob(r"C:\poppler\**\pdftoppm.exe", recursive=True)
    return os.path.dirname(hits[0]) if hits else None


POPPLER = _find_poppler()


# ---------------------------------------------------------------- OCR
def _overlap(a: Word, b: Word) -> float:
    ix = max(0, min(a.x1, b.x1) - max(a.x0, b.x0))
    iy = max(0, min(a.y1, b.y1) - max(a.y0, b.y0))
    area = min((a.x1 - a.x0) * a.h, (b.x1 - b.x0) * b.h) or 1
    return ix * iy / area


def _tess_words(im, cfg="--psm 11", dx=0.0, dy=0.0, k=1.0) -> list[Word]:
    import pytesseract
    try:
        d = pytesseract.image_to_data(im, lang=config.OCR_LANG, config=cfg, timeout=60,
                                      output_type=pytesseract.Output.DICT)
    except RuntimeError:   # Tesseract bloccato su un'immagine: la saltiamo
        return []
    out = []
    for i, t in enumerate(d["text"]):
        t, c = t.strip(), float(d["conf"][i])
        if t and c >= 0:
            out.append(Word(t, dx + d["left"][i] * k, dy + d["top"][i] * k,
                            dx + (d["left"][i] + d["width"][i]) * k,
                            dy + (d["top"][i] + d["height"][i]) * k, c))
    return out


def _digits(mask) -> tuple[str, float]:
    import numpy as np
    import pytesseract
    from PIL import Image
    ys, xs = np.where(mask)
    m = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    f = 60 / m.shape[0]
    im = Image.fromarray(np.where(m, 0, 255).astype("uint8")).resize(
        (max(1, int(m.shape[1] * f)), 60))
    im = Image.fromarray(np.pad(np.array(im), 25, constant_values=255))
    try:
        d = pytesseract.image_to_data(
            im, lang="eng", config="--psm 7 -c tessedit_char_whitelist=0123456789,.",
            output_type=pytesseract.Output.DICT, timeout=20)
    except RuntimeError:
        return "", 0.0
    toks = [(t.strip(), float(c)) for t, c in zip(d["text"], d["conf"]) if t.strip()]
    if not toks:
        return "", 0.0
    return "".join(t for t, _ in toks), min(c for _, c in toks)


def colored_box_words(img, scale: float = 1.0) -> list[Word]:
    """Testo nelle zone colorate (bollini prezzo, fasce del titolo con le date)."""
    import numpy as np
    import scipy.ndimage as nd
    from PIL import Image

    hsv = np.array(img.convert("HSV"))
    sat, val = hsv[..., 1], hsv[..., 2]
    colored = nd.binary_closing((sat > 90) & (val > 60), iterations=8)
    lab, _ = nd.label(colored)
    page_area = img.width * img.height
    out: list[Word] = []
    for sl in nd.find_objects(lab):
        bh, bw = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if bh * bw < page_area * 0.002 or bh * bw > page_area * 0.4:
            continue
        x0, y0 = sl[1].start, sl[0].start
        text = sat[sl] < 60
        if text.sum() < 50:
            continue
        f = min(1.0, 160 / bh)
        im = Image.fromarray(np.where(text, 0, 255).astype("uint8")).resize(
            (max(1, int(bw * f)), max(1, int(bh * f))))
        im = Image.fromarray(np.pad(np.array(im), 20, constant_values=255))
        out += _tess_words(im, dx=(x0 - 20 / f) * scale, dy=(y0 - 20 / f) * scale, k=scale / f)
        clab, _ = nd.label(text)
        comps = [(i + 1, o) for i, o in enumerate(nd.find_objects(clab))
                 if o is not None and (o[0].stop - o[0].start) > 8]
        if not comps:
            continue
        H = max(o[0].stop - o[0].start for _, o in comps)
        big = np.isin(clab, [i for i, o in comps if (o[0].stop - o[0].start) > 0.6 * H])
        bys, bxs = np.where(big)
        mid = (bys.min() + bys.max()) / 2
        small = np.isin(clab, [i for i, o in comps
                               if (o[0].stop - o[0].start) <= 0.6 * H
                               and (o[0].start + o[0].stop) / 2 < mid
                               and o[1].start > bxs.min()])
        euro, c1 = _digits(big)
        if not euro:
            continue
        if small.any():
            cents, c2 = _digits(small)
            if re.fullmatch(r"\d{1,2}", euro) and re.fullmatch(r"\d{2}", cents):
                euro, c1 = f"{euro},{cents}", min(c1, c2)
        if re.fullmatch(r"\d{1,3}[,.]\d{2}", euro):
            out.append(Word(euro, (x0 + bxs.min()) * scale, (y0 + bys.min()) * scale,
                            (x0 + bxs.max()) * scale, (y0 + bys.max()) * scale, c1))
    return out


def big_price_words(g) -> list[Word]:
    """Prezzi stampati in cifre GIGANTI (es. un "7" alto mezza pagina con ",99 €" accanto):
    Tesseract li scambia per disegni. Qui si cercano i caratteri scuri molto più alti del
    testo normale, si leggono uno per uno e si uniscono ai centesimi più piccoli a destra."""
    import numpy as np
    import scipy.ndimage as nd

    a = np.array(g)
    dark = a < 110
    lab, _ = nd.label(dark)
    objs = [(i + 1, o) for i, o in enumerate(nd.find_objects(lab)) if o is not None]
    hs = [o[0].stop - o[0].start for _, o in objs if (o[0].stop - o[0].start) >= 8]
    if not hs:
        return []
    med = float(np.median(hs))
    big = [(i, o) for i, o in objs
           if (o[0].stop - o[0].start) > max(4 * med, 0.04 * a.shape[0])
           and (o[1].stop - o[1].start) < 1.2 * (o[0].stop - o[0].start)]   # forma da cifra
    out = []
    for i, o in big:
        y0, y1, x0, x1 = o[0].start, o[0].stop, o[1].start, o[1].stop
        h = y1 - y0
        euro, c1 = _digits(lab[o] == i)
        if not re.fullmatch(r"\d{1,3}", euro):
            continue
        # centesimi: cifre più piccole subito a destra, dentro l'altezza del numero grande
        cents = [(j, p) for j, p in objs
                 if 0.2 * h < (p[0].stop - p[0].start) < 0.75 * h
                 and x1 - 2 <= p[1].start < x1 + 1.2 * h
                 and y0 - 0.1 * h <= p[0].start and p[0].stop <= y1 + 0.2 * h]
        if not cents:
            continue
        ids = [j for j, _ in cents]
        cy0 = min(p[0].start for _, p in cents); cy1 = max(p[0].stop for _, p in cents)
        cx0 = min(p[1].start for _, p in cents); cx1 = max(p[1].stop for _, p in cents)
        m = np.isin(lab[cy0:cy1, cx0:cx1], ids)
        txt, c2 = _digits(m)
        d = re.search(r"(\d{2})", txt)
        if not d:
            continue
        out.append(Word(f"{euro},{d.group(1)}", x0, y0, max(x1, cx1), y1, min(c1, c2)))
    return out


def words_from_image(img) -> tuple[list[Word], float, float]:
    """Ritorna (parole, larghezza, altezza) nel sistema di coordinate dell'OCR."""
    from PIL import ImageOps
    g = ImageOps.autocontrast(ImageOps.grayscale(img))
    if g.width < 2000:
        s = 2000 / g.width
        g = g.resize((int(g.width * s), int(g.height * s)))
    scale = g.width / img.width
    words = _tess_words(g)
    for w in colored_box_words(img, scale) + big_price_words(g):
        if not any(_overlap(w, o) > 0.6 and w.text == o.text for o in words):
            words.append(w)
    return words, g.width, g.height


def _cached(key: str, fn):
    p = Path(config.CACHE_DIR, key + ".json")
    if p.exists():
        d = json.loads(p.read_text())
        return [Word(**w) for w in d["words"]], d["w"], d["h"]
    words, w, h = fn()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"words": [asdict(x) for x in words], "w": w, "h": h}))
    return words, w, h


class _PaginaPdf:
    """Immagine di una pagina di PDF creata solo se serve (per mandare un ritaglio a Gemini)."""

    def __init__(self, path, n):
        self.path, self.n, self._img = path, n, None

    def _im(self):
        if self._img is None:
            from pdf2image import convert_from_path
            self._img = convert_from_path(str(self.path), dpi=200, first_page=self.n,
                                          last_page=self.n, poppler_path=POPPLER)[0]
        return self._img

    @property
    def width(self):
        return self._im().width

    def crop(self, box):
        return self._im().crop(box)


def pages_of(path: Path):
    """Per ogni pagina: (parole, larghezza, altezza, immagine o None)."""
    from PIL import Image
    data = path.read_bytes()
    digest = hashlib.sha1(data).hexdigest()[:16]
    if path.suffix.lower() == ".pdf":
        import pdfplumber
        from pdf2image import convert_from_path
        with pdfplumber.open(path) as pdf:
            for i, page in enumerate(pdf.pages, 1):
                ws = [Word(w["text"], w["x0"], w["top"], w["x1"], w["bottom"])
                      for w in page.extract_words()]
                if len(ws) >= 30:          # PDF con testo vero: l'immagine serve solo a Gemini
                    yield ws, page.width, page.height, _PaginaPdf(path, i), i
                    continue
                img = convert_from_path(str(path), dpi=250, first_page=i, last_page=i,
                                        poppler_path=POPPLER)[0]
                ws, w, h = _cached(f"{digest}_p{i}", lambda: words_from_image(img))
                yield ws, w, h, img, i
    else:
        img = Image.open(path).convert("RGB")
        ws, w, h = _cached(digest, lambda: words_from_image(img))
        yield ws, w, h, img, 1


# ---------------------------------------------------------------- prezzi e zone
def _next_on_line(w: Word, ws: list[Word]):
    best = None
    for o in ws:
        if o is w or o.x0 < w.x1 - 2:
            continue
        if abs(o.cy - w.cy) > 0.6 * max(w.h, o.h) and not (o.y0 >= w.y0 - 2 and o.y1 <= w.y1 + 2):
            continue
        if o.x0 - w.x1 > 2.5 * w.h:
            continue
        if best is None or o.x0 < best.x0:
            best = o
    return best


PER_UNIT = re.compile(r"^(€?/|al$|litro|lt\.?$|/l|/kg|%|kg$)", re.I)


def _per_unit_after(w: Word, ws: list[Word]) -> bool:
    """True se subito dopo il numero c'è un'unità ("€/kg", "€ al lt"): è un prezzo al kg/litro."""
    n = _next_on_line(w, ws)
    for _ in range(2):
        if n is None:
            return False
        if PER_UNIT.match(n.text):
            return True
        if n.text.strip().lower() not in ("€", "euro", "eur"):
            return False
        n = _next_on_line(n, ws)
    return False


def _centesimi(w: Word, ws: list[Word]):
    """I centesimi scritti piccoli subito a destra degli euro grandi ("5," "99"): si cerca la
    parola di due cifre più vicina dentro l'altezza degli euro, anche se in mezzo c'è altro."""
    best = None
    for o in ws:
        if o is w or o.x0 < w.x1 - 0.15 * w.h or o.x0 - w.x1 > 0.6 * w.h:
            continue
        if not re.fullmatch(r"([,.])?\d{2}\s*€?", o.text.strip()):
            continue
        if not (w.y0 - 0.3 * w.h <= o.cy <= w.y1 + 0.3 * w.h):
            continue
        if best is None or o.x0 < best.x0:
            best = o
    return best or _next_on_line(w, ws)


def price_candidates(words: list[Word]):
    """Prezzi di vendita della zona. Riconosce anche i prezzi scritti in due pezzi:
    euro grandi + centesimi piccoli ("7" ",99 €"), in alto o allineati in basso."""
    out = []
    ws = sorted(words, key=lambda w: (w.y0, w.x0))
    for w in ws:
        if _per_unit_after(w, ws):
            continue
        t = w.text.replace("€", "").strip()
        m = re.fullmatch(r"(\d{1,3})[,.](\d{2})", t)
        if m:
            out.append((float(f"{m.group(1)}.{m.group(2)}"), w, w.conf))
            continue
        nxt = _centesimi(w, ws) if re.fullmatch(r"\d{1,3}[,.]?", t) else None
        if nxt is not None:
            c = re.fullmatch(r"([,.])?(\d{2})\s*€?", nxt.text.strip())
            if (c and (nxt.h < 0.8 * w.h or c.group(1) or t[-1] in ",.")
                    and nxt.x0 - w.x1 < 0.6 * w.h
                    and w.y0 - 0.3 * w.h <= nxt.cy <= w.y1 + 0.3 * w.h):
                if _per_unit_after(nxt, ws):
                    continue
                out.append((float(f"{t.rstrip(',.')}.{c.group(2)}"), w, min(w.conf, nxt.conf)))
    return [c for c in out if 0.1 <= c[0] <= 300]


def text_of(words: list[Word]) -> str:
    lines: list[list[Word]] = []
    for w in sorted(words, key=lambda w: w.cy):
        for ln in lines:
            simili = max(ln[0].h, w.h) < 1.8 * min(ln[0].h, w.h)   # scritte di grandezza simile
            if simili and abs(ln[0].cy - w.cy) < 0.5 * min(ln[0].h, w.h):
                ln.append(w)
                break
        else:
            lines.append([w])
    return " ".join(" ".join(x.text for x in sorted(ln, key=lambda x: x.x0)) for ln in lines)


def _anchors(words: list[Word], p: Product) -> list[Word]:
    keys = p.key_tokens
    found = []
    for w in words:
        toks = norm(w.text).split()
        if any(token_match(k, toks) for k in keys):
            found.append(w)
    merged: list[Word] = []
    for a in sorted(found, key=lambda w: (w.y0, w.x0)):
        if not any(abs(a.cy - m.cy) < 3 * a.h and abs(a.cx - m.cx) < 10 * a.h for m in merged):
            merged.append(a)
    return merged


def candidates_from_page(words, page_w, page_h, products: list[Product], chain: str,
                         url: str, flyer_valid_to=None, img=None, tag="") -> list[Candidate]:
    rx, up, down = config.OCR_REGION
    _, page_valid_to = parse_dates(text_of(words))
    valid_to = page_valid_to or flyer_valid_to
    diag = (page_w ** 2 + page_h ** 2) ** 0.5
    tutti_prezzi = price_candidates(words)       # sull'intera pagina: i centesimi possono
    out = []                                     # stare appena fuori dalla zona
    for p in products:
        for k, a in enumerate(_anchors(words, p)):
            box = (a.x0 - rx * page_w, a.y0 - up * page_h, a.x1 + rx * page_w, a.y1 + down * page_h)
            region = [w for w in words if box[0] <= w.cx <= box[2] and box[1] <= w.cy <= box[3]]
            text = text_of(region)
            if not matches(p, text):
                continue
            cands = [c for c in tutti_prezzi
                     if box[0] <= c[1].cx <= box[2] and box[1] <= c[1].cy <= box[3]]
            if not cands:
                continue

            def score(c):
                _, w, _ = c
                dist = ((w.cx - a.cx) ** 2 + (w.cy - a.cy) ** 2) ** 0.5 / diag
                return w.h * (1 - min(dist / 0.3, 0.9))

            price, pw, pconf = max(cands, key=score)
            c = build_candidate(p, chain, "volantino", text, price, url, valid_to,
                                uncertain=min(a.conf, pconf) < config.OCR_MIN_CONF)
            if c is None:
                continue
            if img is not None:
                s = img.width / page_w
                ritaglio = img.crop(tuple(max(0, int(v * s)) for v in box))
                c = gemini.correggi(ritaglio, p, c)      # se attivo: rilettura con Gemini
                if c is None:
                    continue
                if tag:
                    d = Path(config.RAW_DIR, "ritagli")
                    d.mkdir(parents=True, exist_ok=True)
                    ritaglio.save(d / f"{tag}_{norm(p.name).replace(' ', '-')}_{k}.png")
            out.append(c)
    return out


def candidates_from_file(path: Path, products, chain, url, flyer_valid_to=None):
    out = []
    for words, w, h, img, i in pages_of(path):
        out += candidates_from_page(words, w, h, products, chain, f"{url}", flyer_valid_to,
                                    img, tag=f"{norm(chain).replace(' ', '-')}_{path.stem}_p{i}")
    return out
