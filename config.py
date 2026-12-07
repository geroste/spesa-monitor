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
TAB_DETTAGLI = "Dettagli"

# Colori delle caselle (rosso, verde, blu da 0 a 1)
GREEN = {"red": 0.72, "green": 0.88, "blue": 0.72}    # prezzo dal volantino
ORANGE = {"red": 0.99, "green": 0.80, "blue": 0.55}   # prezzo da altre fonti (sito)
WHITE = {"red": 1, "green": 1, "blue": 1}

# --- Ricerca automatica dei volantini --------------------------------------
# Pagine "elenco volantini" dei portali, usate solo per TROVARE il volantino
# aggiornato di ogni catena; poi il volantino viene letto con l'OCR.
FLYER_DIRECTORIES = [
    "https://www.doveconviene.it/{city}/volantino/{slug}",
    "https://www.promoqui.it/{city}/{slug}",
]
# Elenco di tutte le catene della zona: serve quando il nome non basta
# (es. "Carrefour" -> Carrefour Ipermercati, Carrefour Market, Carrefour Express)
DIRECTORY_INDEX = "https://www.doveconviene.it/{city}/iper-e-super"
DIRECTORY_CHAIN_URL = "https://www.doveconviene.it/{city}/volantino/{slug}"
# Pagine ufficiali dei volantini del punto vendita, usate al posto del portale
# (si possono anche scrivere nel foglio, colonna B della scheda Supermercati)
FLYER_PAGES = {
    "carrefour": "https://www.carrefour.it/volantino/"
                 "ipermercato-carrefour-iper-carugate-strada-provinciale-208-km-2/0416",
}
MAX_FLYERS_PER_CHAIN = 10      # tutti i volantini validi (settimanale, sottocosto, speciali...)
OCR_MAX_PAGES = 120           # pagine sfogliate per volantino
OCR_MIN_IMAGE_BYTES = 60_000  # scarta loghi e miniature

# --- Siti della spesa online (prezzi arancioni) ----------------------------
# Punto di partenza per ogni catena; si può cambiare dal foglio (colonna C di Supermercati).
SHOP_SITES = {
    "esselunga": "https://spesaonline.esselunga.it",
    "carrefour": "https://www.carrefour.it",
    "il gigante": "https://www.ilgigante.net/spesaonline/",
    "iper": "https://www.iper.it",
    "tigros": "https://www.tigros.it",
    "bennet": "https://www.bennet.com",
    "conad": "https://spesaonline.conad.it",
    "unes": "https://www.unes.it",
    "pam": "https://www.pampanorama.it",
}

# --- AI che legge i prezzi (facoltativa: serve il segreto ANTHROPIC_API_KEY su GitHub) ---
AI_MODEL = "claude-haiku-5-5"
AI_THREADS = 4               # pagine lette in contemporanea

# --- OCR -------------------------------------------------------------------
OCR_LANG = "ita+eng"
OCR_MIN_CONF = 70
# zona attorno al nome del prodotto in cui cercare formato e prezzo,
# in frazione della pagina: (lati, sopra, sotto)
OCR_REGION = (0.15, 0.08, 0.22)

CACHE_DIR = os.getenv("SPESA_CACHE", "cache")  # OCR già fatto, per non rifarlo ogni giorno
RAW_DIR = os.getenv("SPESA_RAW", "raw")        # volantini scaricati e ritagli, per controllo

REQUEST_DELAY_S = 4
# Minuti di lavoro massimi per giro: poi scrive quello che ha trovato e riprende domani
# (GitHub ferma tutto a 120 minuti e in quel caso non salva la memoria dell'OCR).
TIME_BUDGET_MIN = 85
PAGE_TIMEOUT_MS = 45_000
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
