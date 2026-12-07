"""Lettura e scrittura del foglio Google (prodotti, supermercati, tabella prezzi)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import config
from products import Candidate, Product

HEADERS = {
    config.TAB_PRODOTTI: ["Prodotto", "Altri nomi (facoltativo, separati da ;)",
                          "Escludi parole (facoltativo, separate da ;)",
                          "Confronta per (facoltativo: kg, litro, rotolo, pezzo)"],
    config.TAB_SUPERMERCATI: ["Supermercato", "Pagina volantino (facoltativo)",
                              "Sito spesa online (facoltativo)"],
    config.TAB_DETTAGLI: ["Prodotto", "Supermercato", "Fonte", "Prezzo unitario", "Prezzo",
                          "Formato letto", "Valido fino al", "Da controllare",
                          "Testo trovato", "Link", "Aggiornato"],
}
EXAMPLES = {
    config.TAB_PRODOTTI: [["Coca-Cola", "", "zero; light; lattina", "litro"],
                          ["Nutella", "", "biscuits; b-ready", "kg"],
                          ["Carta igienica Regina", "Regina di Cuori", "", "rotolo"]],
    config.TAB_SUPERMERCATI: [["Esselunga"], ["Carrefour"], ["Il Gigante"]],
}


@dataclass
class Chain:
    name: str
    flyer_page: str = ""
    shop_site: str = ""

    def __post_init__(self):
        if not self.flyer_page:
            self.flyer_page = config.FLYER_PAGES.get(self.name.strip().lower(), "")

    @property
    def site(self) -> str:
        return self.shop_site or config.SHOP_SITES.get(self.name.strip().lower(), "")


def open_sheet():
    import gspread
    creds = json.loads(os.environ["GOOGLE_CREDENTIALS"])
    gc = gspread.service_account_from_dict(creds)
    return gc.open_by_key(os.environ["SHEET_ID"].strip())


def _ws(sh, title: str, rows=200, cols=20):
    try:
        return sh.worksheet(title), False
    except Exception:
        return sh.add_worksheet(title=title, rows=rows, cols=cols), True


def ensure_tabs(sh):
    """Crea le schede che mancano; la prima volta mette qualche esempio."""
    for title in (config.TAB_PRODOTTI, config.TAB_SUPERMERCATI, config.TAB_PREZZI,
                  config.TAB_DETTAGLI):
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


def read_inputs(sh) -> tuple[list[Product], list[Chain]]:
    prods = [Product.from_row(r) for r in sh.worksheet(config.TAB_PRODOTTI).get_all_values()[1:]]
    chains = []
    for r in sh.worksheet(config.TAB_SUPERMERCATI).get_all_values()[1:]:
        r = (r + ["", "", ""])[:3]
        if r[0].strip():
            chains.append(Chain(r[0].strip(), r[1].strip(), r[2].strip()))
    return [p for p in prods if p], chains


def choose(cands: list[Candidate]) -> Candidate | None:
    """Per una casella: il volantino vince sul sito; tra pari, il prezzo unitario più basso;
    le letture sicure prima di quelle incerte."""
    if not cands:
        return None

    def key(c):
        return (c.source != "volantino", c.uncertain,
                c.unit_price if c.unit_price is not None else c.price * 1000)
    return min(cands, key=key)


def write_results(sh, products, chains, all_cands: list[Candidate]):
    now = datetime.now(ZoneInfo("Europe/Rome")).strftime("%d/%m/%Y %H:%M")
    ws = sh.worksheet(config.TAB_PREZZI)
    n_rows, n_cols = len(products) + 4, len(chains) + 1
    if ws.row_count < n_rows or ws.col_count < n_cols:
        ws.resize(rows=max(ws.row_count, n_rows), cols=max(ws.col_count, n_cols))

    grid = [["Prodotto"] + [c.name for c in chains]]
    colors = []  # (riga, colonna, colore)
    for i, p in enumerate(products, start=1):
        row = [p.name]
        for j, ch in enumerate(chains, start=1):
            best = choose([c for c in all_cands if c.product == p.name and c.chain == ch.name])
            if best is None:
                row.append("—")
                continue
            row.append(best.label + (" ?" if best.uncertain else ""))
            colors.append((i, j, config.GREEN if best.source == "volantino" else config.ORANGE))
        grid.append(row)
    grid.append([""] * n_cols)
    grid.append([f"Aggiornato il {now}. Verde = prezzo letto dal volantino, arancione = da altre "
                 f"fonti (offerte del portale DoveConviene o sito della spesa), — = non trovato, ? = lettura incerta: controlla nella "
                 f"scheda {config.TAB_DETTAGLI}."] + [""] * (n_cols - 1))

    ws.clear()
    ws.update(values=grid, range_name="A1")
    reqs = [{"repeatCell": {  # tutto bianco, poi i colori
        "range": {"sheetId": ws.id, "startRowIndex": 0, "endRowIndex": ws.row_count,
                  "startColumnIndex": 0, "endColumnIndex": ws.col_count},
        "cell": {"userEnteredFormat": {"backgroundColor": config.WHITE,
                                       "textFormat": {"bold": False}}},
        "fields": "userEnteredFormat(backgroundColor,textFormat.bold)"}}]
    for r, c, col in colors:
        reqs.append({"repeatCell": {
            "range": {"sheetId": ws.id, "startRowIndex": r, "endRowIndex": r + 1,
                      "startColumnIndex": c, "endColumnIndex": c + 1},
            "cell": {"userEnteredFormat": {"backgroundColor": col}},
            "fields": "userEnteredFormat.backgroundColor"}})
    for rng in ({"startRowIndex": 0, "endRowIndex": 1},
                {"startRowIndex": 0, "endRowIndex": len(products) + 1,
                 "startColumnIndex": 0, "endColumnIndex": 1}):
        reqs.append({"repeatCell": {
            "range": {"sheetId": ws.id, **rng},
            "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
            "fields": "userEnteredFormat.textFormat.bold"}})
    reqs.append({"updateSheetProperties": {
        "properties": {"sheetId": ws.id, "gridProperties": {"frozenRowCount": 1,
                                                            "frozenColumnCount": 1}},
        "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount"}})
    sh.batch_update({"requests": reqs})

    det = sh.worksheet(config.TAB_DETTAGLI)
    rows = [HEADERS[config.TAB_DETTAGLI]]
    for c in sorted(all_cands, key=lambda c: (c.product, c.chain, c.source,
                                               c.unit_price or 0)):
        rows.append([c.product, c.chain, c.source, c.label, f"{c.price:.2f} €".replace(".", ","),
                     c.qty, c.valid_to.strftime("%d/%m/%Y") if c.valid_to else "",
                     "sì" if c.uncertain else "", c.text, c.url, now])
    det.clear()
    det.update(values=rows, range_name="A1")
    _bold_first_row(sh, det)
