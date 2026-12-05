"""Date di validità dei volantini: 'dal 01/12 al 14/12', 'fino al 12/12/26'."""
from __future__ import annotations

import re
from datetime import date

D = r"(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{2,4}))?"


def _mk(g, today, ref=None):
    day, mon, yr = int(g[0]), int(g[1]), g[2]
    y = (int(yr) + 2000 if len(yr) == 2 else int(yr)) if yr else today.year
    try:
        dt = date(y, mon, day)
    except ValueError:
        return None
    if not yr and ref and dt < ref:                      # dal 28/12 al 06/01
        dt = date(y + 1, mon, day)
    if not yr and not ref and (today - dt).days > 180:   # a cavallo d'anno
        dt = date(y + 1, mon, day)
    return dt


def parse_dates(text: str, today: date | None = None):
    today = today or date.today()
    m = re.search(rf"dal\s+{D}\s+al\s+{D}", text, re.I)
    if m:
        g = m.groups()
        start = _mk(g[0:3], today)
        return start, _mk(g[3:6], today, start)
    m = re.search(rf"(?:fino\s+al|entro\s+il|scade\s+il|valid[oa]\s+fino\s+al)\s+{D}", text, re.I)
    if m:
        return None, _mk(m.groups(), today)
    m = re.search(rf"{D}\s*[-–]\s*{D}", text)
    if m:
        g = m.groups()
        start = _mk(g[0:3], today)
        return start, _mk(g[3:6], today, start)
    return None, None
