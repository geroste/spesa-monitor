"""Siti della spesa online: servono solo per i prodotti che nei volantini non ci sono
(prezzo arancione). Si rispetta il file robots.txt di ogni sito."""
from __future__ import annotations

from pathlib import Path

from bs4 import BeautifulSoup

import config
from comune import chiudi_cookie as accept_cookies, slug
from products import Product, build_candidate, matches, norm, parse_price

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


_ROBOTS: dict = {}


def robots_allows(ctx, url: str) -> bool:
    """Rispetta il file robots.txt del sito: se vieta ai programmi la ricerca, non la usiamo."""
    from urllib.parse import urlparse
    from urllib.robotparser import RobotFileParser
    u = urlparse(url)
    root = f"{u.scheme}://{u.netloc}"
    if root not in _ROBOTS:
        rp = RobotFileParser()
        try:
            r = ctx.request.get(root + "/robots.txt", timeout=15_000)
            rp.parse(r.text().splitlines() if r.ok else [])
        except Exception:
            rp.parse([])
        _ROBOTS[root] = rp
    return _ROBOTS[root].can_fetch("*", url)


def _snapshot(page, name: str):
    try:
        d = Path(config.RAW_DIR, "siti")
        d.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(d / f"{slug(name)}.png"), full_page=False)
    except Exception:
        pass


def shop_search(ctx, site: str, p: Product, chain: str = "") -> tuple[list[str], str]:
    page = ctx.new_page()
    tag = f"{chain}_{p.name}"
    try:
        page.goto(site, wait_until="domcontentloaded")
        accept_cookies(page)
        page.wait_for_timeout(1_500)
        _fill_cap_if_asked(page)
        if not _search(page, p.name):
            print(f"   {chain}: casella di ricerca non trovata su {page.url}")
            _snapshot(page, tag + "_nessuna-ricerca")
            return [], page.url
        if not robots_allows(ctx, page.url):
            print(f"   {chain}: il sito chiede ai programmi di non usare la ricerca (robots.txt)")
            return [], page.url
        if _fill_cap_if_asked(page):      # alcuni siti chiedono il CAP solo ora
            _search(page, p.name)
        for _ in range(3):
            page.mouse.wheel(0, 2000)
            page.wait_for_timeout(800)
        blocks = product_blocks(page.content(), p)
        if not blocks:
            print(f"   {chain}: nessun '{p.name}' con prezzo in {page.url}")
            _snapshot(page, tag + "_risultati")
        return blocks, page.url
    except Exception as e:
        print(f"   ricerca '{p.name}' su {site} non riuscita: {e}")
        _snapshot(page, tag + "_errore")
        return [], site
    finally:
        page.close()


def prezzi_sito(ctx, neg, prodotti: list[Product]):
    """Prezzi arancioni: cerca sul sito della spesa online i prodotti indicati."""
    out = []
    site = neg.sito
    if not site:
        return out
    for p in prodotti:
        blocks, url = shop_search(ctx, site, p, neg.nome)
        for b in blocks:
            price = parse_price(b)
            if price is None:
                continue
            c = build_candidate(p, neg.nome, "sito", b, price, url, flyer="sito spesa online")
            if c:
                out.append(c)
    return out
