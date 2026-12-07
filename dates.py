"""Date di validità dei volantini, in tutti i modi in cui le scrivono i supermercati:
'dal 01/12 al 14/12', 'Dal 04/12/2026 al 13/12/2026', 'Dal 30 Novembre al 13 Dicembre',
'fino al 12/12/26', 'Fino al 31 Dicembre 2026', '2026-12-13'."""
from __future__ import annotations

import re
from datetime import date

D = r"(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{2,4}))?"
MESI = {"gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6,
        "luglio": 7, "agosto": 8, "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12}
M = r"(\d{1,2})\s+(" + "|".join(MESI) + r")(?:\s+(\d{4}))?"


def _mk(day, mon, yr, today, ref=None):
    y = (int(yr) + 2000 if len(yr) == 2 else int(yr)) if yr else today.year
    try:
        dt = date(y, int(mon), int(day))
    except ValueError:
        return None
    if not yr and ref and dt < ref:                      # dal 28/12 al 06/01
        dt = date(y + 1, int(mon), int(day))
    if not yr and not ref and (today - dt).days > 180:   # a cavallo d'anno
        dt = date(y + 1, int(mon), int(day))
    return dt


def _num(g):
    return g[0], g[1], g[2]


def _txt(g):
    return g[0], MESI[g[1].lower()], g[2]


def parse_dates(text: str, today: date | None = None):
    """Ritorna (inizio, fine); None dove la data manca."""
    today = today or date.today()
    t = text or ""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", t)
    iso = date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
    m = re.search(rf"dal\s+(\d{{1,2}})\s+al\s+{M}", t, re.I)       # "Dal 7 al 13 Dicembre"
    if m:
        g = m.groups()
        end = _mk(g[1], MESI[g[2].lower()], g[3], today)
        start = _mk(g[0], MESI[g[2].lower()], g[3] or (str(end.year) if end else None), today)
        return start, end
    for pat, conv in ((D, _num), (M, _txt)):
        m = re.search(rf"dal\s+{pat}\s+al\s+{pat}", t, re.I)
        if m:
            g = m.groups()
            sd, sm, sy = conv(g[0:3])
            ed, em, ey = conv(g[3:6])
            if not sy and ey:                       # anno scritto solo alla fine
                end = _mk(ed, em, ey, today)
                start = _mk(sd, sm, ey, today)
                if start and end and start > end:
                    start = start.replace(year=start.year - 1)
                return start, end
            start = _mk(sd, sm, sy, today)
            return start, _mk(ed, em, ey, today, start)
    for pat, conv in ((D, _num), (M, _txt)):
        m = re.search(rf"(?:fino\s+al|entro\s+il|scade\s+il|scade\s+\w+\s+|valid[oa]\s+fino\s+al)"
                      rf"\s*{pat}", t, re.I)
        if m:
            return None, _mk(*conv(m.groups()), today)
    m = re.search(rf"{D}\s*[-–→]\s*{D}", t)
    if m:
        g = m.groups()
        start = _mk(*g[0:3], today)
        return start, _mk(*g[3:6], today, start)
    return None, iso
