"""Un giro completo: legge il foglio, cerca volantini e siti, riempie la tabella prezzi.

Gira da solo ogni giorno su GitHub (vedi .github/workflows/aggiorna-prezzi.yml).
Per una prova sul computer senza foglio Google: python main.py --prova
"""
from __future__ import annotations

import argparse
import shutil
import sys
import time
from datetime import date
from pathlib import Path

import ai
import config
import ocr
import portale
import web
from products import build_candidate, parse_price
from sheet import Chain, ensure_tabs, open_sheet, read_inputs, write_results

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(errors="replace", line_buffering=True)  # righe visibili subito su GitHub
    except Exception:
        pass


def _ocr_job(args):
    f, products, chain, url, valid_to = args
    if ai.enabled():          # l'AI legge la pagina; se qualcosa va storto, si usa l'OCR
        try:
            return ai.candidates_from_file(Path(f), products, chain, url, valid_to)
        except Exception as e:
            print(f"   AI non disponibile per {Path(f).name} ({e}): uso l'OCR")
    try:
        return ocr.candidates_from_file(Path(f), products, chain, url, valid_to)
    except Exception as e:
        print(f"   OCR fallito su {Path(f).name}: {e}")
        return []


def from_flyers(ctx, chain: Chain, products) -> list:
    """Trova tutti i volantini validi, li scarica (o li riprende dalla memoria)
    e li legge con l'OCR usando tutti i processori del computer."""
    flyers = web.find_flyers(ctx, chain.name, chain.flyer_page)
    if not flyers:
        print(f"   nessun volantino trovato per {chain.name}")
    jobs, extra = [], []
    for n, (url, valid_to, title) in enumerate(flyers):
        if out_of_time():
            print(f"   tempo finito: salto gli altri volantini di {chain.name} (li leggo domani)")
            break
        t0 = time.time()
        files = web.capture_flyer(ctx, url, Path(config.RAW_DIR, "volantini"),
                                  f"{web.slug(chain.name)}_{n}")
        print(f"   volantino '{title}' (fino al {valid_to or '?'}) -> {len(files)} pagine "
              f"[{time.time() - t0:.0f} s]")
        copia = Path(config.RAW_DIR, "volantini")       # copia per il controllo (Artifacts)
        copia.mkdir(parents=True, exist_ok=True)
        for f in files:
            shutil.copy(f, copia / f"{web.slug(chain.name)}_{n}_{f.name}")
        jobs += [(str(f), products, chain.name, url, valid_to) for f in files]
        trovati = []
        dati = web.flyer_data(url)
        if dati:
            trovati += portale.candidates(dati, products, chain.name, url, valid_to)
        try:   # elenco delle offerte scritto nella pagina del volantino
            r = ctx.request.get(url, timeout=30_000)
            if r.ok:
                trovati += portale.candidates_from_html(r.text(), products, chain.name, url,
                                                        valid_to)
        except Exception as e:
            print(f"   pagina del volantino non leggibile: {e}")
        if trovati:
            print(f"   offerte del portale: {len(trovati)} prezzi")
        extra += trovati
    out = []
    t0 = time.time()
    # con l'AI: più pagine insieme (sono solo richieste via internet, thread sicuri);
    # solo OCR: una pagina alla volta, nel processo principale, così non può bloccarsi
    from concurrent.futures import ThreadPoolExecutor
    n_threads = config.AI_THREADS if ai.enabled() else 1
    with ThreadPoolExecutor(max_workers=n_threads) as ex:
        step = 10
        for i in range(0, len(jobs), step):
            if out_of_time():
                print(f"   tempo finito: lette {i} pagine su {len(jobs)} (il resto domani)")
                break
            for found in ex.map(_ocr_job, jobs[i:i + step]):
                out += found
            print(f"   ...lette {min(i + step, len(jobs))}/{len(jobs)} pagine "
                  f"[{time.time() - t0:.0f} s]")
    print(f"   OCR di {len(jobs)} pagine [{time.time() - t0:.0f} s]")
    # i prezzi del portale servono solo dove l'OCR non ha trovato quel prodotto
    letti = {c.product for c in out}
    out += [c for c in extra if c.product not in letti]
    today = date.today()
    return [c for c in out if c.valid_to is None or c.valid_to >= today]


def from_shop(ctx, chain: Chain, products) -> list:
    if not chain.site:
        print(f"   nessun sito di spesa online noto per {chain.name}")
        return []
    out = []
    for p in products:
        blocks, url = web.shop_search(ctx, chain.site, p, chain.name)
        for b in blocks:
            price = parse_price(b)
            if price is None:
                continue
            c = build_candidate(p, chain.name, "sito", b, price, url)
            if c:
                out.append(c)
        time.sleep(config.REQUEST_DELAY_S)
    return out


START = time.time()


def out_of_time() -> bool:
    """Lascia margine per scrivere il foglio e salvare la memoria prima del limite di GitHub."""
    return time.time() - START > config.TIME_BUDGET_MIN * 60


FOUND: list = []   # prezzi trovati finora (li usa il "guardiano")


def start_watchdog(sh, products, chains):
    """Se qualcosa si blocca, allo scadere del tempo scrive comunque il foglio ed esce
    'bene', così GitHub salva la memoria e il giorno dopo si riparte da lì."""
    import os
    import threading

    def guard():
        time.sleep((config.TIME_BUDGET_MIN + 12) * 60)
        print("Tempo massimo raggiunto: scrivo quello che ho trovato e chiudo.", flush=True)
        try:
            write_results(sh, products, chains, list(FOUND))
        except Exception as e:
            print(f"Scrittura finale non riuscita: {e}", flush=True)
        os._exit(0)
    threading.Thread(target=guard, daemon=True).start()


def collect(products, chains, on_progress=None) -> list:
    from playwright.sync_api import sync_playwright
    cands = FOUND
    with sync_playwright() as pw:
        browser, ctx = web.new_context(pw)
        for ch in chains:
            print(f"== {ch.name}  [{(time.time() - START) / 60:.0f} min]", flush=True)
            for fn in (from_flyers, from_shop):
                try:
                    found = fn(ctx, ch, products)
                    print(f"   {fn.__name__}: {len(found)} prezzi")
                    cands += found
                except Exception as e:
                    print(f"   {fn.__name__} non riuscito: {e}")
            if on_progress:          # il foglio si riempie man mano, catena per catena
                on_progress(cands)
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
    print("Lettura prezzi: " + ("AI (Claude) + OCR di riserva" if ai.enabled() else "solo OCR"))
    print(f"Prodotti: {[p.name for p in products]}\nSupermercati: {[c.name for c in chains]}")
    if not products or not chains:
        print("Foglio vuoto: aggiungi almeno un prodotto e un supermercato.")
        return
    start_watchdog(sh, products, chains)
    cands = collect(products, chains,
                    on_progress=lambda c: write_results(sh, products, chains, c))
    write_results(sh, products, chains, cands)
    print(f"Fatto: {len(cands)} prezzi trovati.")


if __name__ == "__main__":
    main()
