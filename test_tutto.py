import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from products import Product, build_candidate, matches, parse_price, parse_quantity  # noqa
from dates import parse_dates  # noqa

COCA = Product.from_row(["Coca-Cola", "", "zero; light; lattina", "litro"])
NUTELLA = Product.from_row(["Nutella", "", "biscuits", ""])
REGINA = Product.from_row(["carta igienica Regina", "Regina di Cuori", "", ""])
PANNOLINI = Product.from_row(["Pannolini Pampers", "", "", ""])


# ------------------------------------------------------------ riconoscimento
def test_riconosce_nomi_diversi():
    assert matches(REGINA, "Regina di Cuori 8 rotoli")
    assert matches(REGINA, "REGINA Carta Igienica 4 maxi rotoli")
    assert matches(COCA, "COCA COLA Original 1,5 L")
    assert matches(NUTELLA, "Nute11a 450 g")               # errore OCR
    assert not matches(COCA, "Coca-Cola Zero 1,5 L")       # parola esclusa
    assert not matches(NUTELLA, "Nutella Biscuits 304 g")
    assert not matches(NUTELLA, "Crema spalmabile Novi 400 g")


def test_quantita():
    assert parse_quantity("Coca-Cola 6x1,5 L") == {"l": 9.0}
    assert parse_quantity("Nutella barattolo 750 g") == {"kg": 0.75}
    assert parse_quantity("Regina 4+4 rotoli")["rotolo"] == 8
    assert parse_quantity("Regina di Cuori 2 x 4 maxi rotoli")["rotolo"] == 8
    assert parse_quantity("Pampers Baby Dry 6 x 1 pacco 24 pz")["pezzo"] == 24
    assert parse_quantity("coca cola 15 l") == {"l": 1.5}  # virgola persa dall'OCR


def test_prezzo_e_unitario():
    c = build_candidate(NUTELLA, "Esselunga", "sito", "Nutella 750 g 7,49 € 9,99 € 9,99 €/kg",
                        parse_price("Nutella 750 g 7,49 € 9,99 € 9,99 €/kg"))
    assert c.price == 7.49 and c.unit == "kg" and c.unit_price == 9.987 and c.label == "9,99 €/kg"
    c = build_candidate(REGINA, "X", "volantino", "Regina di Cuori 8 rotoli 3,99 €", 3.99)
    assert c.unit == "rotolo" and c.label == "0,50 €/rotolo"
    c = build_candidate(PANNOLINI, "X", "sito", "Pampers Baby Dry taglia 4 x 44 pezzi 15,90 €", 15.9)
    assert c.unit == "pezzo" and c.unit_price == 0.361


def test_scarta_prezzi_assurdi():
    assert build_candidate(COCA, "X", "volantino", "Coca-Cola 1,5 L 119 €", 119) is None


def test_date():
    t = date(2026, 12, 5)
    assert parse_dates("dal 28/12 al 06/01", t) == (date(2026, 12, 28), date(2027, 1, 6))
    assert parse_dates("Offerte valide fino al 14/12", t)[1] == date(2026, 12, 14)
    assert parse_dates("30/07/26 - 12/08/26", t)[1] == date(2026, 8, 12)


# ------------------------------------------------------------ pagine web
def test_schede_prodotto_sito():
    import web
    html = """<ul>
      <li class=p><a>Nutella Crema Spalmabile 750 g</a><span>9,99 €/kg</span><b>7,49 €</b></li>
      <li class=p><a>Nutella Biscuits 304 g</a><b>2,99 €</b></li>
      <li class=p><a>Nutella 450 g</a><s>4,29 €</s><b>3,79 €</b></li>
    </ul><p>Nutella</p>"""
    blocks = web.product_blocks(html, NUTELLA)
    assert len(blocks) == 2 and "Biscuits" not in " ".join(blocks)


def test_trova_link_volantino():
    import web
    html = """<a href="/vimercate/esselunga">Esselunga</a>
      <div><a href="/volantino/esselunga/123">Speciale Casa</a> <span>dal 01/10/26 al 14/10/26</span></div>
      <div><a href="/volantino/esselunga/456">Offerte</a> <span>dal 03/12/26 al 16/12/26</span></div>
      <a href="/volantini">Tutti i volantini</a>"""
    links = web.flyer_links(html, "https://x.it/vimercate/esselunga", "Esselunga")
    assert links[0][0].endswith("/123") and links[1][0].endswith("/456")
    assert parse_dates(links[1][1])[1] == date(2026, 12, 16)


# ------------------------------------------------------------ foglio Google (finto)
class FakeWS:
    def __init__(self, title, rows=200, cols=20):
        self.title, self.id, self.row_count, self.col_count = title, hash(title) % 1000, rows, cols
        self.values = []

    def get_all_values(self):
        return [r for r in self.values]

    def update(self, values, range_name="A1"):
        assert range_name == "A1"
        self.values = [list(map(str, r)) for r in values]

    def clear(self):
        self.values = []

    def resize(self, rows, cols):
        self.row_count, self.col_count = rows, cols


class FakeSheet:
    def __init__(self):
        self.tabs, self.requests = {}, []

    def worksheet(self, t):
        if t not in self.tabs:
            raise KeyError(t)
        return self.tabs[t]

    def add_worksheet(self, title, rows, cols):
        self.tabs[title] = FakeWS(title, rows, cols)
        return self.tabs[title]

    def batch_update(self, body):
        self.requests += body["requests"]


def test_foglio_completo():
    import config
    from sheet import ensure_tabs, read_inputs, write_results
    sh = FakeSheet()
    ensure_tabs(sh)
    products, chains = read_inputs(sh)            # gli esempi della prima volta
    assert [p.name for p in products] == ["Coca-Cola", "Nutella", "Carta igienica Regina"]
    assert [c.name for c in chains] == ["Esselunga", "Carrefour", "Il Gigante"]
    assert chains[0].site.startswith("https://")
    cands = [
        build_candidate(products[1], "Esselunga", "sito", "Nutella 750 g", 7.49),
        build_candidate(products[1], "Esselunga", "volantino", "Nutella 450 g", 3.49),
        build_candidate(products[0], "Carrefour", "sito", "Coca-Cola 1,5 L", 1.59),
    ]
    write_results(sh, products, chains, cands)
    t = sh.tabs[config.TAB_PREZZI].values
    assert t[0] == ["Prodotto", "Esselunga", "Carrefour", "Il Gigante"]
    assert t[2][1] == "7,76 €/kg"                 # il volantino vince sul sito
    assert t[1][2] == "1,06 €/l" and t[1][3] == "—"
    colors = [r["repeatCell"] for r in sh.requests if "repeatCell" in r
              and "backgroundColor" in r["repeatCell"]["cell"]["userEnteredFormat"]
              and r["repeatCell"]["range"].get("endRowIndex") ==
              r["repeatCell"]["range"].get("startRowIndex", -9) + 1
              and "startColumnIndex" in r["repeatCell"]["range"]]
    got = {(c["range"]["startRowIndex"], c["range"]["startColumnIndex"]):
           c["cell"]["userEnteredFormat"]["backgroundColor"] for c in colors}
    assert got[(2, 1)] == config.GREEN and got[(1, 2)] == config.ORANGE
    assert len(sh.tabs[config.TAB_DETTAGLI].values) == 4


# ------------------------------------------------------------ OCR
def _tesseract_ok():
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _tesseract_ok(), reason="Tesseract non installato")
def test_ocr_volantino(tmp_path, monkeypatch):
    import config
    import ocr
    from volantino_finto import make
    monkeypatch.setattr(config, "CACHE_DIR", str(tmp_path / "c"))
    monkeypatch.setattr(config, "RAW_DIR", str(tmp_path / "r"))
    pdf = tmp_path / "esselunga_x.pdf"
    make(str(pdf))
    got = {c.product: c for c in ocr.candidates_from_file(pdf, [COCA, NUTELLA, REGINA],
                                                          "Esselunga", "u")}
    assert got["Coca-Cola"].price == 1.19          # non 1,79 (pieno) né 0,99 (Zero, escluso)
    assert got["Nutella"].price == 3.49            # non i Biscuits
    assert got["carta igienica Regina"].label == "0,50 €/rotolo"
    assert all((c.valid_to.month, c.valid_to.day) == (12, 16) for c in got.values())
