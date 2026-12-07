"""Pezzi in comune a tutti i supermercati: il volantino, il browser automatico,
il passaggio da "offerta letta" a "prezzo di un prodotto del foglio"."""
from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Optional

import config
from dates import parse_dates
from products import Candidate, Product, build_candidate, matches, norm

# prima si prova a rifiutare i cookie non necessari, poi (se non c'è) ad accettare
COOKIE_RIFIUTA = re.compile(r"^\s*(rifiuta( tutti)?|continua senza accettare|accetta solo (i )?necessari"
                            r"|solo necessari|chiudi)\s*[→x×]?\s*$", re.I)
COOKIE_ACCETTA = re.compile(r"^\s*(accetta( tutti)?|accetto|acconsento|ok,? ho capito)\s*$", re.I)

INIZIO = time.time()


def minuti() -> float:
    return (time.time() - INIZIO) / 60


def fuori_tempo() -> bool:
    return minuti() > config.TIME_BUDGET_MIN


def slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


# ---------------------------------------------------------------- volantino
@dataclass
class Volantino:
    negozio: str
    titolo: str
    url: str
    codice: str = ""                 # id del volantino sul sito
    dal: Optional[date] = None
    al: Optional[date] = None
    letto: bool = False              # True se il programma ha potuto leggerne le offerte
    offerte: int = 0                 # quante offerte (o pagine) ha letto
    esito: str = ""                  # spiegazione breve per la scheda Volantini
    extra: dict = field(default_factory=dict)

    def valido(self, oggi: date | None = None) -> bool:
        oggi = oggi or date.today()
        return not (self.al and self.al < oggi) and not (self.dal and self.dal > oggi)

    def to_json(self):
        d = asdict(self)
        d["dal"] = self.dal.isoformat() if self.dal else None
        d["al"] = self.al.isoformat() if self.al else None
        return d

    @classmethod
    def from_json(cls, d):
        d = dict(d)
        for k in ("dal", "al"):
            d[k] = date.fromisoformat(d[k]) if d.get(k) else None
        return cls(**d)


def date_da_testo(txt: str):
    return parse_dates(txt or "")


# ---------------------------------------------------------------- offerte -> prezzi
@dataclass
class Offerta:
    """Un'offerta letta dal volantino così come la dà il supermercato."""
    testo: str
    prezzo: float
    noti: dict = field(default_factory=dict)   # prezzi unitari già calcolati dal supermercato
    al: Optional[date] = None
    incerta: bool = False
    dettagli: str = ""       # testo in più (formato, prezzo al kg) da NON usare per riconoscere


def prezzi_da_offerte(offerte: list[Offerta], prodotti: list[Product], negozio: str,
                      vol: Volantino) -> list[Candidate]:
    out = []
    for o in offerte:
        for p in prodotti:
            if not matches(p, o.testo):
                continue
            testo = f"{o.testo} | {o.dettagli}" if o.dettagli else o.testo
            c = build_candidate(p, negozio, "volantino", testo, o.prezzo, vol.url,
                                o.al or vol.al, uncertain=o.incerta, known=o.noti,
                                allow_no_unit=True, flyer=vol.titolo)
            if c:
                out.append(c)
    return out


def ricerche(p: Product) -> list[str]:
    """Cosa scrivere nella casella "cerca" del sito per trovare il prodotto:
    il nome, gli altri nomi e la parola più caratteristica (es. "regina")."""
    q = [p.name] + p.alternatives
    dist = sorted(p.key_tokens, key=len, reverse=True)
    if dist:
        q.append(dist[0])
    out, seen = [], set()
    for x in q:
        k = norm(x)
        if k and k not in seen:
            seen.add(k)
            out.append(x)
    return out


# ---------------------------------------------------------------- browser
def nuovo_browser(pw):
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(
        locale="it-IT", timezone_id="Europe/Rome", user_agent=config.USER_AGENT,
        viewport={"width": 1400, "height": 1000},
        geolocation={"latitude": config.LAT, "longitude": config.LON},
        permissions=["geolocation"], accept_downloads=True)
    ctx.set_default_timeout(config.PAGE_TIMEOUT_MS)
    return browser, ctx


def chiudi_cookie(page):
    for rx in (COOKIE_RIFIUTA, COOKIE_ACCETTA):
        try:
            page.locator("button, a, [role=button]").filter(has_text=rx).first.click(timeout=1_500)
            page.wait_for_timeout(400)
            return
        except Exception:
            continue


def apri(ctx, url: str, attesa_ms: int = 2_500):
    page = ctx.new_page()
    page.goto(url, wait_until="domcontentloaded")
    chiudi_cookie(page)
    page.wait_for_timeout(attesa_ms)
    return page


def riquadro(a, link_re: str, con_elemento: bool = False):
    """Testo del riquadro che contiene il link a (BeautifulSoup): titolo e date del
    volantino. Sale nella pagina finché trova una data, senza inglobare altri volantini."""
    txt, el = a.get_text(" ", strip=True), a
    par = a.find_parent()
    for _ in range(6):
        if par is None:
            break
        hrefs = {x["href"] for x in par.find_all("a", href=True) if re.search(link_re, x["href"])}
        if len(hrefs) > 1:
            break
        txt, el = par.get_text(" ", strip=True), par
        if any(parse_dates(txt)):
            break
        par = par.find_parent()
    txt = " ".join(txt.split())
    return (txt, el) if con_elemento else txt
