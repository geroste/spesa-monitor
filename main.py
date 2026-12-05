"""Un giro completo: legge il foglio, cerca volantini e siti, riempie la tabella prezzi.

Gira da solo ogni giorno su GitHub (vedi .github/workflows/aggiorna-prezzi.yml).
Per una prova sul computer senza foglio Google: python main.py --prova
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path

import config
import ocr
import web
from products import build_candidate, parse_price
from sheet import Chain, ensure_tabs, open_sheet, read_inputs, write_results

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(errors="replace")
    except Exception:
        pass


def from_flyers(ctx, chain: Chain, products) -> list:
    out = []
    flyers = web.find_flyers(ctx, chain.name, chain.flyer_page)
    if not flyers:
        print(f"   nessun volantino trovato per {chain.name}")
    for n, (url, valid_to) in enumerate(flyers):
        files = web.capture_flyer(ctx, url, Path(config.RAW_DIR, "volantini"),
                                  f"{web.slug(chain.name)}_{n}")
        print(f"   volantino {url} -> {len(files)} file")
        for f in files:
            try:
                out += ocr.candidates_from_file(f, products, chain.name, url, valid_to)
            except Exception as e:
                print(f"   OCR fallito su {f.name}: {e}")
        time.sleep(config.REQUEST_DELAY_S)
    today = date.today()
    return [c for c in out if c.valid_to is None or c.valid_to >= today]


def from_shop(ctx, chain: Chain, products) -> list:
    if not chain.site:
        print(f"   nessun sito di spesa online noto per {chain.name}")
        return []
    out = []
    for p in products:
        blocks, url = web.shop_search(ctx, chain.site, p)
        for b in blocks:
            price = parse_price(b)
            if price is None:
                continue
            c = build_candidate(p, chain.name, "sito", b, price, url)
            if c:
                out.append(c)
        time.sleep(config.REQUEST_DELAY_S)
    return out


def collect(products, chains) -> list:
    from playwright.sync_api import sync_playwright
    cands = []
    with sync_playwright() as pw:
        browser, ctx = web.new_context(pw)
        for ch in chains:
            print(f"== {ch.name}")
            for fn in (from_flyers, from_shop):
                try:
                    found = fn(ctx, ch, products)
                    print(f"   {fn.__name__}: {len(found)} prezzi")
                    cands += found
                except Exception as e:
                    print(f"   {fn.__name__} non riuscito: {e}")
        browser.close()
    return cands


def local_files(folder: str, products) -> list:
    """Modalità prova: legge i volantini messi a mano in una cartella."""
    out = []
    for f in sorted(Path(folder).glob("*")):
        if f.suffix.lower() in {".pdf", ".jpg", ".jpeg", ".png", ".webp"}:
            chain = f.stem.split("_")[0].replace("-", " ").title()
            out += ocr.candidates_from_file(f, products, chain, str(f))
    return out


def run_prova(folder: str):
    from products import Product
    products = [Product.from_row(r) for r in (
        ["Coca-Cola", "", "zero; light; lattina", "litro"],
        ["Nutella", "", "biscuits", "kg"],
        ["Carta igienica Regina", "Regina di Cuori", "", "rotolo"])]
    cands = local_files(folder, products)
    for c in cands:
        print(f"{c.chain:<12} {c.product:<24} {c.label:<16} {c.source:<10} "
              f"{c.qty:<14} fino {c.valid_to} {'(incerto)' if c.uncertain else ''}")
    return cands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prova", metavar="CARTELLA", nargs="?", const="prova_volantini")
    a = ap.parse_args()
    if a.prova:
        run_prova(a.prova)
        return
    for f in Path(config.CACHE_DIR).glob("*.json"):   # dimentica i volantini vecchi
        if time.time() - f.stat().st_mtime > 30 * 86400:
            f.unlink()
    sh = open_sheet()
    ensure_tabs(sh)
    products, chains = read_inputs(sh)
    print(f"Prodotti: {[p.name for p in products]}\nSupermercati: {[c.name for c in chains]}")
    if not products or not chains:
        print("Foglio vuoto: aggiungi almeno un prodotto e un supermercato.")
        return
    cands = collect(products, chains)
    write_results(sh, products, chains, cands)
    print(f"Fatto: {len(cands)} prezzi trovati.")


if __name__ == "__main__":
    main()
