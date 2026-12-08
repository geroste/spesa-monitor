"""Lettura e scrittura del foglio Google: prodotti, supermercati, tabella prezzi,
elenco dei volantini controllati e dettagli di ogni prezzo trovato."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import config
from comune import slug
from products import Candidate, Product, norm

HEADERS = {
    config.TAB_PRODOTTI: ["Prodotto", "Altri nomi (facoltativo, separati da ;)",
                          "Escludi parole (facoltativo, separate da ;)",
                          "Confronta per (facoltativo: kg, litro, rotolo, pezzo)"],
    config.TAB_SUPERMERCATI: ["Supermercato", "Pagina volantini (facoltativo)",
                              "Sito spesa online (facoltativo)"],
    config.TAB_VOLANTINI: ["Supermercato", "Volantino", "Dal", "Al", "Letto?",
                           "Offerte o pagine lette", "Note", "Link", "Aggiornato"],
    config.TAB_DETTAGLI: ["Prodotto", "Supermercato", "Fonte", "Volantino", "Prezzo unitario",
                          "Prezzo", "Formato letto", "Valido fino al", "Da controllare",
                          "Testo trovato", "Link", "Aggiornato"],
    config.TAB_IMMAGINI: ["Supermercato", "Prodotto", "Prezzo unitario", "Prezzo", "Formato letto",
                          "Volantino", "Valido fino al", "Immagine", "Link"],
}
EXAMPLES = {
    config.TAB_PRODOTTI: [["Coca-Cola", "", "zero; light; lattina", "litro"],
                          ["Nutella", "", "biscuits; b-ready", "kg"],
                          ["Carta igienica Regina", "Regina di Cuori", "", "rotolo"]],
    config.TAB_SUPERMERCATI: [["Esselunga"], ["Iper"], ["Il Gigante"], ["Carrefour"]],
}


@dataclass
class Negozio:
    nome: str                 # come scritto nel foglio
    tipo: str = "generico"
    pagina: str = ""
    codice: str = ""
    sito: str = ""
    nome_negozio: str = ""

    @property
    def slug(self) -> str:
        return slug(self.nome)

    @classmethod
    def da_riga(cls, nome: str, pagina: str = "", sito: str = "") -> "Negozio":
        key = norm(nome)
        key = config.ALIAS.get(key, key)
        base = config.NEGOZI.get(key)
        if base is None:      # "Gigante Usmate" -> "il gigante"
            base = next((v for k, v in config.NEGOZI.items()
                         if key.startswith(k) or k.endswith(key)), None)
        n = cls(nome, **(base or {}))
        if pagina:            # la pagina scritta nel foglio vince
            n.pagina = pagina
            for t in ("esselunga", "iper.it", "ilgigante", "carrefour", "doveconviene"):
                if t in pagina.lower():
                    n.tipo = {"iper.it": "iper", "ilgigante": "gigante"}.get(t, t)
                    break
            else:
                n.tipo = "generico"
        if sito:
            n.sito = sito
        return n


def open_sheet():
    import gspread
    creds = json.loads(os.environ["GOOGLE_CREDENTIALS"])
    gc = gspread.service_account_from_dict(creds)
    return gc.open_by_key(os.environ["SHEET_ID"].strip())


def _ws(sh, title: str, rows=200, cols=20):
    try:
        return sh.worksheet(title), False
    except Exception as e:
        if "429" in str(e) or "Quota" in str(e):   # Google chiede di rallentare: non manca
            raise
        return sh.add_worksheet(title=title, rows=rows, cols=cols), True


def ensure_tabs(sh):
    """Crea le schede che mancano; la prima volta mette qualche esempio."""
    for title in (config.TAB_PRODOTTI, config.TAB_SUPERMERCATI, config.TAB_PREZZI,
                  config.TAB_VOLANTINI, config.TAB_DETTAGLI):
        ws, created = _ws(sh, title)
        if created and title in HEADERS:
            ws.update(values=[HEADERS[title]] + EXAMPLES.get(title, []), range_name="A1")
            _bold_first_row(sh, ws)
        elif title in HEADERS and not ws.get_all_values():
            ws.update(values=[HEADERS[title]], range_name="A1")


def _bold_first_row(sh, ws):
    sh.batch_update({"requests": [{"repeatCell": {
        "range": {"sheetId": ws.id, "startRowIndex": 0, "endRowIndex": 1},
        "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
        "fields": "userEnteredFormat.textFormat.bold"}}]})


def read_inputs(sh) -> tuple[list[Product], list[Negozio]]:
    prods = [Product.from_row(r) for r in sh.worksheet(config.TAB_PRODOTTI).get_all_values()[1:]]
    negozi = []
    for r in sh.worksheet(config.TAB_SUPERMERCATI).get_all_values()[1:]:
        r = (r + ["", "", ""])[:3]
        if r[0].strip():
            negozi.append(Negozio.da_riga(r[0].strip(), r[1].strip(), r[2].strip()))
    return [p for p in prods if p], negozi


def choose(cands: list[Candidate]) -> Candidate | None:
    """Per una casella: il volantino vince sul sito; le letture sicure prima di quelle
    incerte; tra pari, il prezzo unitario più basso."""
    if not cands:
        return None

    def key(c):
        return (c.source != "volantino", c.uncertain, c.unit_price is None,
                c.unit_price if c.unit_price is not None else c.price)
    return min(cands, key=key)


def _fmt_date(d):
    return d.strftime("%d/%m/%Y") if d else ""


def write_results(sh, products: list[Product], negozi: list[Negozio], risultati: dict):
    """risultati[nome] = {"volantini": [Volantino], "candidati": [Candidate], "errore": str}"""
    now = datetime.now(ZoneInfo("Europe/Rome")).strftime("%d/%m/%Y %H:%M")
    ws = sh.worksheet(config.TAB_PREZZI)
    n_rows, n_cols = len(products) + 6, len(negozi) + 1
    if ws.row_count < n_rows or ws.col_count < n_cols:
        ws.resize(rows=max(ws.row_count, n_rows), cols=max(ws.col_count, n_cols))

    grid = [["Prodotto"] + [n.nome for n in negozi]]
    conteggi = ["Volantini controllati"]
    for n in negozi:
        r = risultati.get(n.nome)
        if not r:
            conteggi.append("non letto")
        elif r.get("errore") and not r["volantini"]:
            conteggi.append("errore")
        else:
            letti = sum(v.letto for v in r["volantini"])
            conteggi.append(str(letti) if letti == len(r["volantini"])
                            else f"{letti} di {len(r['volantini'])}")
    grid.append(conteggi)
    colors = []  # (riga, colonna, colore)
    for i, p in enumerate(products, start=2):
        row = [p.name]
        for j, n in enumerate(negozi, start=1):
            cands = (risultati.get(n.nome) or {}).get("candidati") or []
            best = choose([c for c in cands if c.product == p.name])
            if best is None:
                row.append("—")
                continue
            row.append(best.label + (" ?" if best.uncertain else ""))
            colors.append((i, j, config.GREEN if best.source == "volantino" else config.ORANGE))
        grid.append(row)
    grid.append([""] * n_cols)
    grid.append([f"Aggiornato il {now}. Verde = prezzo letto dal volantino del negozio, "
                 f"arancione = dal sito della spesa online, — = non trovato, ? = lettura incerta. "
                 f"Quali volantini ha letto: scheda {config.TAB_VOLANTINI}. Da dove viene ogni "
                 f"prezzo: scheda {config.TAB_DETTAGLI}."] + [""] * (n_cols - 1))

    ws.clear()
    ws.update(values=grid, range_name="A1")
    reqs = [{"repeatCell": {  # tutto bianco, poi i colori
        "range": {"sheetId": ws.id, "startRowIndex": 0, "endRowIndex": ws.row_count,
                  "startColumnIndex": 0, "endColumnIndex": ws.col_count},
        "cell": {"userEnteredFormat": {"backgroundColor": config.WHITE,
                                       "textFormat": {"bold": False, "italic": False}}},
        "fields": "userEnteredFormat(backgroundColor,textFormat.bold,textFormat.italic)"}},
        {"repeatCell": {
            "range": {"sheetId": ws.id, "startRowIndex": 1, "endRowIndex": 2,
                      "startColumnIndex": 0, "endColumnIndex": n_cols},
            "cell": {"userEnteredFormat": {"backgroundColor": config.GREY,
                                           "textFormat": {"italic": True}}},
            "fields": "userEnteredFormat(backgroundColor,textFormat.italic)"}}]
    for r, c, col in colors:
        reqs.append({"repeatCell": {
            "range": {"sheetId": ws.id, "startRowIndex": r, "endRowIndex": r + 1,
                      "startColumnIndex": c, "endColumnIndex": c + 1},
            "cell": {"userEnteredFormat": {"backgroundColor": col}},
            "fields": "userEnteredFormat.backgroundColor"}})
    for rng in ({"startRowIndex": 0, "endRowIndex": 1},
                {"startRowIndex": 0, "endRowIndex": len(products) + 2,
                 "startColumnIndex": 0, "endColumnIndex": 1}):
        reqs.append({"repeatCell": {
            "range": {"sheetId": ws.id, **rng},
            "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
            "fields": "userEnteredFormat.textFormat.bold"}})
    reqs.append({"updateSheetProperties": {
        "properties": {"sheetId": ws.id, "gridProperties": {"frozenRowCount": 2,
                                                            "frozenColumnCount": 1}},
        "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount"}})
    sh.batch_update({"requests": reqs})

    # --- scheda Volantini
    vw = sh.worksheet(config.TAB_VOLANTINI)
    rows = [HEADERS[config.TAB_VOLANTINI]]
    for n in negozi:
        r = risultati.get(n.nome)
        if not r:
            rows.append([n.nome, "", "", "", "no", "", "non letto in questo giro", "", now])
            continue
        if r.get("errore"):
            rows.append([n.nome, "", "", "", "no", "", r["errore"][:300], n.pagina, now])
        for v in r["volantini"]:
            rows.append([n.nome, v.titolo, _fmt_date(v.dal), _fmt_date(v.al),
                         "sì" if v.letto else "no", v.offerte or "", v.esito, v.url, now])
    vw.clear()
    vw.update(values=rows, range_name="A1")
    _bold_first_row(sh, vw)

    # --- scheda Dettagli
    det = sh.worksheet(config.TAB_DETTAGLI)
    rows = [HEADERS[config.TAB_DETTAGLI]]
    tutti = [c for r in risultati.values() for c in r.get("candidati") or []]
    for c in sorted(tutti, key=lambda c: (c.product, c.chain, c.source,
                                          c.unit_price if c.unit_price is not None else c.price)):
        rows.append([c.product, c.chain, c.source, c.flyer, c.label,
                     f"{c.price:.2f} €".replace(".", ","), c.qty, _fmt_date(c.valid_to),
                     "sì" if c.uncertain else "", c.text, c.url, now])
    det.clear()
    det.update(values=rows, range_name="A1")
    _bold_first_row(sh, det)
    _immagini(sh, [c for c in tutti if getattr(c, "immagine", "")])


def _immagini(sh, cands):
    """Scheda IMMAGINI: i ritagli dei volantini confermati da Gemini, ordinati per supermercato."""
    ws, _ = _ws(sh, config.TAB_IMMAGINI)
    cands = sorted(cands, key=lambda c: (c.chain, c.product,
                                         c.unit_price if c.unit_price is not None else c.price))
    intest = HEADERS[config.TAB_IMMAGINI]
    col = intest.index("Immagine")
    rows = [intest] + [[c.chain, c.product, c.label, f"{c.price:.2f} €".replace(".", ","), c.qty,
                        c.flyer, _fmt_date(c.valid_to), "", c.url] for c in cands]
    if not cands:
        rows.append(["Nessuna immagine: le immagini compaiono quando Gemini conferma un prezzo."]
                    + [""] * (len(intest) - 1))
    ws.clear()
    ws.update(values=rows, range_name="A1")
    _bold_first_row(sh, ws)
    if cands:
        lettera = chr(ord("A") + col)
        ws.update(values=[[f'=IMAGE("{config.IMMAGINI_URL}{c.immagine}")'] for c in cands],
                  range_name=f"{lettera}2", value_input_option="USER_ENTERED")
    sh.batch_update({"requests": [
        {"updateDimensionProperties": {"range": {"sheetId": ws.id, "dimension": "ROWS",
                                                 "startIndex": 1, "endIndex": max(2, len(cands) + 1)},
                                       "properties": {"pixelSize": 160 if cands else 21},
                                       "fields": "pixelSize"}},
        {"updateDimensionProperties": {"range": {"sheetId": ws.id, "dimension": "COLUMNS",
                                                 "startIndex": col, "endIndex": col + 1},
                                       "properties": {"pixelSize": 200}, "fields": "pixelSize"}}]})
