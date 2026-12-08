"""Impostazioni del monitor prezzi. Di solito non serve toccarle:
prodotti e supermercati si scelgono dal foglio Google."""
import os

CITY = "vimercate"
CAP = "20871"
LAT, LON = 45.6127, 9.3696

# Nomi delle schede del foglio Google
TAB_PRODOTTI = "Prodotti"
TAB_SUPERMERCATI = "Supermercati"
TAB_PREZZI = "Prezzi"
TAB_VOLANTINI = "Volantini"
TAB_DETTAGLI = "Dettagli"
TAB_IMMAGINI = "IMMAGINI"

# Colori delle caselle (rosso, verde, blu da 0 a 1)
GREEN = {"red": 0.72, "green": 0.88, "blue": 0.72}    # prezzo dal volantino
ORANGE = {"red": 0.99, "green": 0.80, "blue": 0.55}   # prezzo dal sito della spesa online
GREY = {"red": 0.93, "green": 0.93, "blue": 0.93}     # riga "volantini controllati"
WHITE = {"red": 1, "green": 1, "blue": 1}

# --- I tuoi negozi ----------------------------------------------------------
# Il nome scritto nella scheda Supermercati viene cercato qui (anche solo l'inizio:
# "Gigante" trova "il gigante"). Per un supermercato che non è in elenco basta scrivere
# nel foglio, colonna B, l'indirizzo della pagina dei volantini del negozio.
#   tipo    = come si leggono i volantini (vedi i file fonte_*.py)
#   pagina  = pagina dei volantini del punto vendita
#   codice  = codice del punto vendita sul sito (dove serve)
#   sito    = sito della spesa online (prezzi arancioni, facoltativo)
NEGOZI = {
    "esselunga": {
        "tipo": "esselunga", "nome_negozio": "Esselunga di Vimercate",
        "pagina": "https://www.esselunga.it/it-it/promozioni/volantini.esselunga-di-vimercate.vim.html",
        "sito": "https://spesaonline.esselunga.it",
    },
    "iper": {
        "tipo": "iper", "nome_negozio": "Iper La grande i Busnago",
        "pagina": "https://volantini.iper.it/", "codice": "iper-busnago",
        "sito": "https://www.iper.it",
    },
    "il gigante": {
        "tipo": "gigante", "nome_negozio": "Il Gigante Usmate Velate",
        "pagina": "https://ilgigante.net/cerca-punto-vendita/risultato-ricerca-punti-vendita/"
                  "scheda-punto-vendita/?punto=21",
        "codice": "21",
        "sito": "https://www.ilgigante.net/spesaonline/",
    },
    "carrefour": {
        "tipo": "carrefour", "nome_negozio": "Carrefour Iper Carugate",
        "pagina": "https://www.carrefour.it/volantino/"
                  "ipermercato-carrefour-iper-carugate-strada-provinciale-208-km-2/0416",
        "sito": "https://www.carrefour.it",
    },
    # --- volantini letti da DoveConviene, riquadro per riquadro (fonte_doveconviene.py)
    "lidl": {"tipo": "doveconviene", "nome_negozio": "Lidl Concorezzo, via Milano 28", "codice": "lidl",
        "pagina": "https://www.doveconviene.it/vimercate/volantino/lidl"},
    "eurospin": {"tipo": "doveconviene", "nome_negozio": "Eurospin Carnate, via Gramsci 22/24", "codice": "eurospin",
        "pagina": "https://www.doveconviene.it/vimercate/volantino/eurospin"},
    "in s": {"tipo": "doveconviene", "nome_negozio": "In's Vimercate, via Martiri di Cefalonia 3", "codice": "in-s",
        "pagina": "https://www.doveconviene.it/vimercate/volantino/in-s"},
    "unes": {"tipo": "doveconviene", "nome_negozio": "Unes Vimercate, via del Molinetto 1/A", "codice": "unes",
        "pagina": "https://www.doveconviene.it/vimercate/volantino/unes"},
    "crai": {"tipo": "doveconviene", "nome_negozio": "Crai Vimercate, piazza Unità d'Italia 3", "codice": "crai",
        "pagina": "https://www.doveconviene.it/vimercate/volantino/crai"},
    "aldi": {"tipo": "doveconviene", "nome_negozio": "Aldi Arcore, via Ferruccio Gilera 192", "codice": "aldi",
        "pagina": "https://www.doveconviene.it/vimercate/volantino/aldi"},
    "coop": {"tipo": "doveconviene", "nome_negozio": "Coop Arcore, via Gilera 8", "codice": "coop",
        "pagina": "https://www.doveconviene.it/vimercate/volantino/coop"},
    "md": {"tipo": "doveconviene", "nome_negozio": "MD Bernareggio, via della Madonnina", "codice": "md",
        "pagina": "https://www.doveconviene.it/vimercate/volantino/md"},
    "famila": {"tipo": "doveconviene", "nome_negozio": "Famila Usmate Velate, via Medaglie d'Oro", "codice": "famila",
        "pagina": "https://www.doveconviene.it/vimercate/volantino/famila"},
    "conad": {"tipo": "doveconviene", "nome_negozio": "Conad Agrate Brianza, via Verdi 17", "codice": "conad",
        "pagina": "https://www.doveconviene.it/vimercate/volantino/conad"},
    "penny": {"tipo": "doveconviene", "nome_negozio": "Penny Cernusco sul Naviglio, via Verdi 67/69", "codice": "penny",
        "pagina": "https://www.doveconviene.it/vimercate/volantino/penny"},
    "bennet": {"tipo": "doveconviene", "nome_negozio": "Bennet Brugherio, viale Lombardia 264", "codice": "bennet",
        "pagina": "https://www.doveconviene.it/vimercate/volantino/bennet"},
}
ALIAS = {"gigante": "il gigante", "iper la grande i": "iper", "la grande i": "iper",
         "carrefour iper": "carrefour", "ipercarrefour": "carrefour",
         "ins": "in s", "in s mercato": "in s", "ins mercato": "in s", "eurospin carnate": "eurospin",
         "md discount": "md", "penny market": "penny", "coop lombardia": "coop"}

# --- Lettura dei volantini ---------------------------------------------------
OCR_MAX_PAGES = 120           # pagine sfogliate al massimo per volantino (solo OCR)
OCR_MIN_IMAGE_BYTES = 60_000  # scarta loghi e miniature
OCR_LANG = "ita+eng"
OCR_MIN_CONF = 70
# zona attorno al nome del prodotto in cui cercare formato e prezzo,
# in frazione della pagina: (lati, sopra, sotto)
OCR_REGION = (0.15, 0.08, 0.22)

# Sito della spesa online: cercato solo per i prodotti che nei volantini non ci sono
USA_SITI_SPESA = True

CACHE_DIR = os.getenv("SPESA_CACHE", "cache")       # memoria: volantini già letti
RAW_DIR = os.getenv("SPESA_RAW", "raw")
# i ritagli confermati da Gemini sono pubblicati nel ramo "immagini" del progetto GitHub
IMMAGINI_URL = os.getenv("SPESA_IMMAGINI_URL") or (
    f"https://raw.githubusercontent.com/{os.getenv('GITHUB_REPOSITORY', 'geroste/spesa-monitor')}/immagini/")             # ritagli e schermate, per controllo
RESULTS_DIR = os.getenv("SPESA_RISULTATI", "risultati")

# Minuti di lavoro massimi per OGNI supermercato (GitHub lo ferma a 180):
# poi salva quello che ha trovato e il giorno dopo riparte da dove era rimasto.
TIME_BUDGET_MIN = float(os.getenv("SPESA_MINUTI", "150"))
PAGE_TIMEOUT_MS = 45_000
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
