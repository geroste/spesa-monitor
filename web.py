"""Tutto quello che usa il "browser automatico" (Playwright):
  - trovare da solo il volantino più aggiornato di una catena;
  - sfogliarlo e salvarne le pagine (PDF o immagini) per l'OCR;
  - cercare i prodotti sul sito della spesa online della catena.
"""
from __future__ import annotations

import re
import time
import unicodedata
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

import config
from dates import parse_dates
from products import Product, matches, norm, parse_price

COOKIE_BUTTONS = ("Accetta tutti", "Accetta", "Accetto", "Acconsento", "Ok, ho capito",
                  "Consenti tutti", "Accept all", "Accept")


def slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def new_context(pw):
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(
        locale="it-IT", timezone_id="Europe/Rome", user_agent=config.USER_AGENT,
        viewport={"width": 1400, "height": 1000},
        geolocation={"latitude": config.LAT, "longitude": config.LON},
        permissions=["geolocation"])
    ctx.set_default_timeout(config.PAGE_TIMEOUT_MS)
    return browser, ctx


def accept_cookies(page):
    for label in COOKIE_BUTTONS:
        try:
            page.get_by_role("button", name=label, exact=False).first.click(timeout=1_500)
            page.wait_for_timeout(500)
            return
        except Exception:
            continue


# ---------------------------------------------------------------- volantini
def flyer_links(html: str, base_url: str, chain: str) -> list[tuple[str, str]]:
    """Dalla pagina elenco della catena prende i link ai volantini, con il testo
    vicino (che di solito contiene le date di validità). Ordine: come in pagina."""
    soup = BeautifulSoup(html, "html.parser")
    chain_words = norm(chain).split()
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = urljoin(base_url, a["href"])
        h = href.lower()
        if href in seen or href.rstrip("/") == base_url.rstrip("/"):
            continue
        if not re.search(r"volantin|flyer|catalog|sfoglia|leaflet", h):
            continue
        ctx = a.get_text(" ", strip=True)
        par = a.find_parent()
        for _ in range(4):  # testo del riquadro del volantino (titolo, date)
            if par is None or parse_dates(ctx)[1] is not None:
                break
            links_inside = [x for x in par.find_all("a", href=True)
                            if re.search(r"volantin|flyer|catalog|sfoglia|leaflet", x["href"].lower())]
            if len(links_inside) > 1:   # siamo saliti troppo: c'è un altro volantino
                break
            ctx = par.get_text(" ", strip=True)
            par = par.find_parent()
        about_chain = any(w in norm(ctx + " " + h) for w in chain_words)
        has_dates = parse_dates(ctx)[1] is not None
        if not (about_chain or has_dates):
            continue
        seen.add(href)
        out.append((href, ctx[:300]))
    # prima quelli con le date (sono i volantini veri, non i menu)
    return sorted(out, key=lambda x: parse_dates(x[1])[1] is None)


def find_flyers(ctx, chain: str, override_url: str = "") -> list[tuple[str, object]]:
    """Ritorna [(url_visualizzatore, data_fine_validità)] per la catena."""
    from datetime import date
    pages = [override_url] if override_url else \
        [t.format(city=config.CITY, slug=slug(chain)) for t in config.FLYER_DIRECTORIES]
    for url in pages:
        page = ctx.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded")
            accept_cookies(page)
            page.wait_for_timeout(2_500)
            links = flyer_links(page.content(), page.url, chain)
        except Exception as e:
            print(f"   [{chain}] elenco volantini non raggiungibile ({url}): {e}")
            links = []
        finally:
            page.close()
        result = []
        for href, txt in links:
            vt = parse_dates(txt)[1]
            if vt and vt < date.today():
                continue  # scaduto
            result.append((href, vt))
            if len(result) >= config.MAX_FLYERS_PER_CHAIN:
                break
        if result:
            return result
        time.sleep(config.REQUEST_DELAY_S)
    return []


def capture_flyer(ctx, url: str, dest: Path, tag: str) -> list[Path]:
    """Apre il volantino, lo sfoglia e salva il PDF o le immagini delle pagine."""
    dest.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    seen: set[str] = set()

    def on_response(resp):
        ct = resp.headers.get("content-type", "")
        try:
            if "pdf" in ct or resp.url.lower().split("?")[0].endswith(".pdf"):
                body, ext = resp.body(), ".pdf"
            elif ct.startswith("image/") and "svg" not in ct and "gif" not in ct:
                body = resp.body()
                if len(body) < config.OCR_MIN_IMAGE_BYTES:
                    return
                ext = "." + ct.split("/")[1].split(";")[0].replace("jpeg", "jpg")
            else:
                return
        except Exception:
            return
        key = re.sub(r"[?#].*$", "", resp.url)
        if key in seen:
            return
        seen.add(key)
        p = dest / f"{tag}_{len(saved):03d}{ext}"
        p.write_bytes(body)
        saved.append(p)

    page = ctx.new_page()
    page.on("response", on_response)
    try:
        page.goto(url, wait_until="domcontentloaded")
        accept_cookies(page)
        page.wait_for_timeout(3_000)
        before, still = -1, 0
        for _ in range(config.OCR_MAX_PAGES):
            page.keyboard.press("ArrowRight")
            page.mouse.wheel(0, 1600)
            page.wait_for_timeout(1_300)
            if len(saved) == before:
                still += 1
                if still >= 4:      # niente di nuovo da un po': volantino finito
                    break
            else:
                still = 0
            before = len(saved)
        for a in page.locator("a[href$='.pdf'], a[href*='.pdf?']").all()[:2]:
            href = a.get_attribute("href")
            if href:
                r = ctx.request.get(urljoin(page.url, href))
                if r.ok and r.body()[:4] == b"%PDF":
                    p = dest / f"{tag}_link{len(saved):03d}.pdf"
                    p.write_bytes(r.body())
                    saved.append(p)
    except Exception as e:
        print(f"   volantino non sfogliabile ({url}): {e}")
    finally:
        page.close()
    pdfs = [p for p in saved if p.suffix == ".pdf"]
    return pdfs or saved


# ---------------------------------------------------------------- spesa online
SEARCH_INPUTS = ["input[type=search]", "input[name=q]", "input[name=search]",
                 "input[name=query]", "input[placeholder*='erca']", "input[aria-label*='erca']",
                 "input[id*='search' i]"]
SEARCH_OPENERS = ["[aria-label*='erca']", "button:has-text('Cerca')", "[class*='search' i] button"]


def _fill_cap_if_asked(page):
    for sel in ("input[placeholder*='CAP']", "input[name*='cap' i]", "input[name*='zip' i]",
                "input[placeholder*='indirizzo' i]"):
        try:
            box = page.locator(sel).first
            if box.is_visible(timeout=800):
                box.fill(config.CAP)
                box.press("Enter")
                page.wait_for_timeout(2_000)
                return True
        except Exception:
            continue
    return False


def _search(page, query: str) -> bool:
    for attempt in range(2):
        for sel in SEARCH_INPUTS:
            try:
                box = page.locator(sel).first
                if box.is_visible(timeout=800):
                    box.fill(query)
                    box.press("Enter")
                    page.wait_for_load_state("domcontentloaded")
                    page.wait_for_timeout(3_500)
                    return True
            except Exception:
                continue
        for sel in SEARCH_OPENERS:  # la casella compare solo dopo un clic sulla lente
            try:
                page.locator(sel).first.click(timeout=1_000)
                page.wait_for_timeout(800)
                break
            except Exception:
                continue
    return False


def product_blocks(html: str, p: Product) -> list[str]:
    """Le 'schede prodotto' della pagina dei risultati: blocchi che nominano il
    prodotto e contengono un prezzo."""
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript", "svg"]):
        t.decompose()
    keys = p.key_tokens
    out, chosen, seen = [], [], set()
    for node in soup.find_all(string=True):
        if not any(k in norm(node) for k in keys):
            continue
        el = node.parent
        for _ in range(7):
            if el is None:
                break
            txt = el.get_text(" ", strip=True)
            if "€" in txt and parse_price(txt) is not None:
                if (len(txt) < 500 and txt not in seen and matches(p, txt)
                        and not any(el is c or c in el.descendants for c in chosen)):
                    seen.add(txt)
                    chosen.append(el)
                    out.append(txt)
                break
            el = el.parent
    return out


def shop_search(ctx, site: str, p: Product) -> tuple[list[str], str]:
    page = ctx.new_page()
    try:
        page.goto(site, wait_until="domcontentloaded")
        accept_cookies(page)
        page.wait_for_timeout(1_500)
        _fill_cap_if_asked(page)
        if not _search(page, p.name):
            return [], page.url
        if _fill_cap_if_asked(page):      # alcuni siti chiedono il CAP solo ora
            _search(page, p.name)
        for _ in range(3):
            page.mouse.wheel(0, 2000)
            page.wait_for_timeout(800)
        return product_blocks(page.content(), p), page.url
    except Exception as e:
        print(f"   ricerca '{p.name}' su {site} non riuscita: {e}")
        return [], site
    finally:
        page.close()
