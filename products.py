"""Riconoscere un prodotto in un testo e calcolare il prezzo al kg / litro / rotolo / pezzo."""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

STOP = {"di", "del", "della", "dello", "dei", "delle", "la", "il", "lo", "le", "i", "gli",
        "in", "per", "da", "con", "e", "al", "alla", "a", "un", "una"}
# Parole "di categoria": non bastano da sole a riconoscere un prodotto
GENERIC = {"carta", "igienica", "cucina", "rotoli", "rotolo", "rotoloni", "bottiglia", "bottiglie",
           "lattina", "acqua", "latte", "pasta", "biscotti", "crema", "spalmabile",
           "olio", "caffe", "pannolini", "detersivo", "succo", "birra", "vino", "uova",
           "confezione", "conf", "pacco", "barattolo", "vasetto", "formato", "maxi",
           "classico", "classica", "originale", "original", "gusto", "busta"}

UNIT_WORDS = {
    "kg": "kg", "chilo": "kg", "chili": "kg", "al kg": "kg", "g": "kg", "grammi": "kg",
    "l": "l", "lt": "l", "litro": "l", "litri": "l", "al litro": "l", "ml": "l",
    "rotolo": "rotolo", "rotoli": "rotolo", "al rotolo": "rotolo",
    "pezzo": "pezzo", "pezzi": "pezzo", "pz": "pezzo", "al pezzo": "pezzo",
}
UNIT_LABEL = {"kg": "€/kg", "l": "€/l", "rotolo": "€/rotolo", "pezzo": "€/pz"}
UNIT_HINTS = [  # se nel foglio l'unità è vuota
    (r"carta igienica|carta cucina|asciugatutto|rotoli", "rotolo"),
    (r"pannolin|capsul|ciald|uova|salviett|assorbent|bustin", "pezzo"),
    (r"coca|pepsi|fanta|sprite|acqua|latte|olio|birra|vino|succo|bibita|aranciata|"
     r"detersivo liquido|ammorbident", "l"),
]

NUM = r"(\d+(?:[.,]\d+)?)"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("€", " € ")
    return re.sub(r"[^a-z0-9€]+", " ", s).strip()


def _split(cell: str) -> list[str]:
    return [x.strip() for x in re.split(r"[;,\n]", cell or "") if x.strip()]


@dataclass
class Product:
    name: str
    alternatives: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    unit: Optional[str] = None

    @classmethod
    def from_row(cls, row: list[str]) -> "Product | None":
        row = (row + ["", "", "", ""])[:4]
        if not row[0].strip():
            return None
        u = UNIT_WORDS.get(norm(row[3])) if row[3].strip() else None
        return cls(row[0].strip(), _split(row[1]), _split(row[2]), u)

    @property
    def patterns(self) -> list[list[str]]:
        out = []
        for phrase in [self.name] + self.alternatives:
            toks = [t for t in norm(phrase).split() if t not in STOP]
            if toks:
                out.append(toks)
        return out

    @staticmethod
    def distinctive(tokens: list[str]) -> list[str]:
        d = [t for t in tokens if t not in GENERIC]
        return d or tokens

    @property
    def key_tokens(self) -> set[str]:
        return {t for p in self.patterns for t in self.distinctive(p)}

    @property
    def default_unit(self) -> Optional[str]:
        if self.unit:
            return self.unit
        n = norm(" ".join([self.name] + self.alternatives))
        for rx, u in UNIT_HINTS:
            if re.search(rx, n):
                return u
        return None


_OCR_FIX = str.maketrans("10558", "lossb")


def token_match(tok: str, words: list[str]) -> bool:
    if tok in words:
        return True
    if len(tok) < 4:
        return False
    for w in words:
        if len(w) < 3:
            continue
        if re.search(r"[a-z]", w) and re.search(r"\d", w):
            w = w.translate(_OCR_FIX)       # errori tipici dell'OCR: nute11a -> nutella
            if w == tok:
                return True
        # parole corte: niente somiglianze ("lego" non deve diventare "legno")
        if len(tok) >= 6 and abs(len(tok) - len(w)) <= 1 and \
                difflib.SequenceMatcher(None, tok, w).ratio() >= 0.88:
            return True
    return False


# parole escluse: valgono anche i modi diversi in cui i supermercati scrivono la stessa cosa
SINONIMI = {"lattina": ["lattine", "can", "sleek"], "lattine": ["lattina", "can", "sleek"],
            "zero": ["zero zuccheri"], "light": ["lite"]}


def matches(p: Product, text: str) -> bool:
    n = norm(text)
    words = n.split()
    for ex in p.exclude:
        for e in [norm(ex)] + SINONIMI.get(norm(ex), []):
            if e and re.search(rf"\b{re.escape(e)}\b", n):
                return False
    # servono TUTTE le parole scritte nel foglio (o in uno degli "altri nomi"),
    # così "Carta igienica Regina" non viene confusa con "Asciugoni Regina"
    return any(all(token_match(t, words) for t in pat) for pat in p.patterns)


# ---------------------------------------------------------------- quantità
def _f(s: str) -> float:
    return float(s.replace(",", "."))


def parse_quantity(text: str) -> dict:
    """Ritorna le quantità trovate: {'kg': .., 'l': .., 'rotolo': .., 'pezzo': ..}"""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower().replace("×", "x")
    t = re.sub(r"[^a-z0-9,.+]+", " ", t)              # tiene virgole e punti decimali
    t = re.sub(r"(\d) (?=[.,]\d)", r"\1", t)
    t = re.sub(r"(\d)\s*x\s*(\d)", r"\1x\2", t)
    t = re.sub(r"(\d)\s*(it|1t)\b", r"\1 lt", t)     # l'OCR legge spesso "lt" come "It"
    q: dict = {}
    w = r"(g|gr|kg|ml|cl|l|lt|litri|litro)\b"
    m = re.search(rf"(\d+)\s*x\s*{NUM}\s*{w}", t)
    if m:
        n, v, u = int(m.group(1)), _f(m.group(2)), m.group(3)
    else:
        m = re.search(rf"{NUM}\s*{w}\s*x\s*(\d{{1,2}})\b", t)     # "33 cl x6"
        if m:
            n, v, u = int(m.group(3)), _f(m.group(1)), m.group(2)
        else:
            m = re.search(rf"{NUM}\s*{w}", t)
            n, v, u = (1, _f(m.group(1)), m.group(2)) if m else (0, 0, "")
        c = re.search(r"(?:conf(?:ezione)?|pack|cassa)\s*(?:da\s*)?(\d+)\b", t)
        if m and c:
            n = int(c.group(1))
    if m:
        if u in ("g", "gr"):
            q["kg"] = round(n * v / 1000, 4)
        elif u == "kg":
            q["kg"] = round(n * v, 4)
        else:
            lit = v / 1000 if u == "ml" else v / 100 if u == "cl" else v
            while lit > 10:          # OCR che perde la virgola: "15 l" invece di "1,5 l"
                lit /= 10
            q["l"] = round(n * lit, 4)
    r = re.search(r"(\d+)\s*x\s*(\d+)\s*(?:maxi |mega |super |doppi |giga )?rotol", t) \
        or re.search(r"(\d+)\s*\+\s*(\d+)\s*(?:maxi |mega |super |doppi |giga )?rotol", t)
    if r:
        a, b = int(r.group(1)), int(r.group(2))
        q["rotolo"] = a * b if "x" in r.group(0) else a + b
    else:
        r = re.search(r"(\d+)\s*(?:maxi |mega |super |doppi |giga )?rotol", t)
        if r:
            q["rotolo"] = int(r.group(1))
    pz = re.search(r"(\d+)\s*(pz|pezzi|pannolini|capsule|cialde|uova|bustine|salviette)\b", t) \
        or re.search(r"\bx\s*(\d+)\b", t)
    if pz and int(pz.group(1)) > 0:
        q["pezzo"] = int(pz.group(1))
    return q


_PER_UNIT_RE = re.compile(
    rf"(?:€\s*{NUM}\s*(?:/|al)\s*(kg|l|i|1|lt|litro|rotolo|pz|pezzo)\b"
    rf"|{NUM}\s*€?\s*(?:/|al)\s*(kg|l|i|1|lt|litro|rotolo|pz|pezzo)\b"
    rf"|€\s*/\s*(kg|l|lt|rotolo|pz)\s*{NUM})", re.I)
_PRICE_RE = re.compile(rf"(?:€\s*{NUM}|{NUM}\s*€|{NUM}\s*euro\b)", re.I)


_AL_RE = re.compile(rf"\bal{{1,2}}\s*(kg|l|lt|litro)?\s*€\s*{NUM}", re.I)   # "al kg € 9,90", "all € 5,32"


def parse_per_unit(text: str) -> dict:
    """Prezzi al kg/litro già scritti sul volantino o sul sito (es. '8,87 €/kg').
    Se ce ne sono due (prezzo pieno e scontato) tiene il più basso."""
    out: dict = {}

    def put(u, v):
        out[u] = min(out.get(u, v), v)

    for m in _AL_RE.finditer(text):
        u = (m.group(1) or "l").lower()
        put("kg" if u == "kg" else "l", _f(m.group(2)))
    text = _AL_RE.sub(" ", text)
    for m in _PER_UNIT_RE.finditer(text):
        g = m.groups()
        if g[0]:
            v, u = g[0], g[1]
        elif g[2]:
            v, u = g[2], g[3]
        else:
            u, v = g[4], g[5]
        u = u.lower()
        u = "l" if u in ("l", "i", "1", "lt", "litro") else "pezzo" if u in ("pz", "pezzo") else u
        put(u, _f(v))
    return out


def parse_price(text: str) -> float | None:
    """Prezzo di vendita: toglie i prezzi al kg/litro e le percentuali, prende il minimo
    (prezzo pieno barrato + prezzo scontato -> lo scontato)."""
    t = _PER_UNIT_RE.sub(" ", _AL_RE.sub(" ", text))
    t = re.sub(r"-?\d+\s*%", " ", t)
    prices = []
    for m in _PRICE_RE.finditer(t):
        p = _f(next(g for g in m.groups() if g))
        if 0.1 <= p <= 300:
            prices.append(p)
    return min(prices) if prices else None


# ---------------------------------------------------------------- candidato
@dataclass
class Candidate:
    product: str
    chain: str
    source: str              # "volantino" o "sito"
    text: str
    price: float
    unit: Optional[str]
    unit_price: Optional[float]
    qty: str = ""
    valid_to: Optional[date] = None
    url: str = ""
    uncertain: bool = False
    flyer: str = ""          # nome del volantino (o "sito spesa online")
    immagine: str = ""       # ritaglio del volantino confermato da Gemini (nome del file)

    @property
    def label(self) -> str:
        if self.unit_price is None:
            return f"{self.price:.2f}".replace(".", ",") + " € conf."   # formato non indicato
        from decimal import ROUND_HALF_UP, Decimal     # 0,845 → 0,85 come sui volantini
        v = Decimal(str(self.unit_price)).quantize(Decimal("0.01"), ROUND_HALF_UP)
        return f"{v} {UNIT_LABEL[self.unit]}".replace(".", ",")


PLAUSIBLE = {"kg": (0.2, 150), "l": (0.1, 60), "rotolo": (0.05, 3), "pezzo": (0.02, 5)}


def build_candidate(p: Product, chain: str, source: str, text: str, price: float,
                    url: str = "", valid_to=None, uncertain=False,
                    allow_no_unit=False, known: dict | None = None,
                    flyer: str = "") -> Candidate | None:
    """known = prezzi unitari già forniti dal supermercato, es. {"kg": 9.9}."""
    q = parse_quantity(text)
    per = parse_per_unit(text)
    for k, v in (known or {}).items():
        if v:
            per[k] = v
    unit = p.default_unit
    if unit is None:  # decide dal formato trovato
        unit = next((u for u in ("kg", "l", "rotolo", "pezzo") if u in q or u in per), None)
    up = None
    if unit and unit in q and q[unit]:
        up = round(price / q[unit], 3)
        # controllo incrociato: se il volantino stampa un prezzo al litro/kg che non torna
        # con quello calcolato, la lettura va controllata (segnata con "?")
        if unit in per and per[unit] and abs(up - per[unit]) > 0.1 * per[unit]:
            uncertain = True
            lo, hi = PLAUSIBLE[unit]
            # vale il prezzo al kg/litro stampato, se è credibile e dà una confezione sensata
            if lo <= per[unit] <= hi and 0.05 <= price / per[unit] <= 10:
                up = per[unit]
    elif unit and unit in per:
        up = per[unit]
    if unit and up is None and p.unit:   # l'utente vuole un'unità che qui manca
        if not allow_no_unit:
            return None
        unit = None                      # si mostra il prezzo della confezione
    if up is not None:
        lo, hi = PLAUSIBLE[unit]
        if not lo <= up <= hi:
            return None  # quasi certamente un errore di lettura
    names = {"kg": "kg", "l": "l", "rotolo": "rotoli", "pezzo": "pezzi"}
    qty = ", ".join(f"{v:g} {names[k]}".replace(".", ",") for k, v in q.items())
    return Candidate(p.name, chain, source, " ".join(text.split())[:300], price, unit, up,
                     qty, valid_to, url, uncertain, flyer)
