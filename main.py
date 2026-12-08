"""Monitor prezzi della spesa.

Uso:
    python main.py                      fa tutto: legge il foglio, tutti i supermercati, scrive
    python main.py elenco               stampa l'elenco dei supermercati (per GitHub)
    python main.py raccogli "Esselunga" legge i volantini di UN supermercato e salva il risultato
    python main.py scrivi               scrive nel foglio i risultati salvati

Su GitHub ogni supermercato ha il suo giro (con il suo tempo) e alla fine un ultimo giro
scrive la tabella nel foglio.
"""
from __future__ import annotations

import json
import sys
import traceback
from dataclasses import asdict
from datetime import date
from pathlib import Path

import config
import sheet
from comune import Volantino, fuori_tempo, minuti, nuovo_browser, slug
from products import Candidate

sys.stdout.reconfigure(line_buffering=True)   # il registro di GitHub si aggiorna subito


def fonte(tipo: str):
    import importlib
    try:
        return importlib.import_module(f"fonte_{tipo}")
    except ModuleNotFoundError:
        return importlib.import_module("fonte_generico")


# ---------------------------------------------------------------- salvataggio risultati
def _file(neg) -> Path:
    return Path(config.RESULTS_DIR, f"{neg.slug}.json")


def salva(neg, volantini: list[Volantino], candidati: list[Candidate], errore: str = ""):
    p = _file(neg)
    p.parent.mkdir(parents=True, exist_ok=True)
    d = {"negozio": neg.nome, "errore": errore,
         "volantini": [v.to_json() for v in volantini],
         "candidati": [{**asdict(c), "valid_to": c.valid_to.isoformat() if c.valid_to else None}
                       for c in candidati]}
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1))


def carica(neg) -> dict | None:
    p = _file(neg)
    if not p.exists():
        return None
    d = json.loads(p.read_text())
    cands = []
    for c in d["candidati"]:
        c["valid_to"] = date.fromisoformat(c["valid_to"]) if c.get("valid_to") else None
        cands.append(Candidate(**c))
    return {"volantini": [Volantino.from_json(v) for v in d["volantini"]],
            "candidati": cands, "errore": d.get("errore", "")}


# ---------------------------------------------------------------- un supermercato
def raccogli(neg, prodotti) -> None:
    from playwright.sync_api import sync_playwright

    print(f"\n=== {neg.nome}  ({neg.nome_negozio or neg.tipo}) ===")
    if not neg.pagina:
        msg = ("non so dove sono i volantini di questo supermercato: scrivi l'indirizzo della "
               "pagina dei volantini del negozio nella scheda Supermercati, colonna B")
        print("   " + msg)
        salva(neg, [], [], msg)
        return
    mod = fonte(neg.tipo)
    vols: list[Volantino] = []
    cands: list[Candidate] = []
    errore = ""
    with sync_playwright() as pw:
        browser, ctx = nuovo_browser(pw)
        try:
            try:
                tutti = mod.volantini(ctx, neg)
            except Exception as e:
                traceback.print_exc()
                tutti, errore = [], f"pagina dei volantini non leggibile: {e}"
            vols = [v for v in tutti if v.valido()]
            scaduti = len(tutti) - len(vols)
            print(f"   volantini validi oggi: {len(vols)}" + (f" (scartati {scaduti} scaduti o futuri)" if scaduti else ""))
            for v in vols:
                print(f"   - {v.titolo}  {v.dal or ''} → {v.al or ''}  {v.url}")
            for v in vols:
                if fuori_tempo():
                    v.esito = "non letto: tempo finito, riprova domani"
                    continue
                try:
                    trovati = mod.prezzi(ctx, neg, v, prodotti)
                except Exception as e:
                    traceback.print_exc()
                    v.esito = f"errore: {str(e)[:150]}"
                    trovati = []
                cands += trovati
                print(f"   [{minuti():.0f} min] {v.titolo}: {v.esito or 'nessuna offerta'}"
                      f" → {len(trovati)} prezzi dei tuoi prodotti")
                for c in trovati:
                    print(f"        {c.product}: {c.label} ({c.price:.2f} €)  «{c.text[:90]}»")
                salva(neg, vols, cands, errore)      # salva a ogni passo
            # prezzi arancioni dal sito della spesa, solo per i prodotti senza volantino
            mancano = [p for p in prodotti if not any(c.product == p.name for c in cands)]
            if config.USA_SITI_SPESA and neg.sito and mancano and not fuori_tempo():
                import spesa
                print(f"   sito spesa online per: {', '.join(p.name for p in mancano)}")
                try:
                    sito = spesa.prezzi_sito(ctx, neg, mancano)
                    for c in sito:
                        print(f"        {c.product}: {c.label} (sito)  «{c.text[:90]}»")
                    cands += sito
                except Exception:
                    traceback.print_exc()
        finally:
            browser.close()
    import gemini
    if gemini.riassunto():
        print("   " + gemini.riassunto())
    salva(neg, vols, cands, errore)


# ---------------------------------------------------------------- comandi
def _foglio(controlla_schede: bool = False):
    """Legge il foglio. Se Google risponde "troppe letture in questo minuto" (succede quando
    partono tanti supermercati insieme), aspetta un po' e riprova."""
    import random
    import time
    for tentativo in range(8):
        try:
            sh = sheet.open_sheet()
            if controlla_schede:          # solo il giro finale: ogni lettura conta nel limite
                sheet.ensure_tabs(sh)
            return sh, *sheet.read_inputs(sh)
        except Exception as e:
            if "429" not in str(e) or tentativo == 7:
                raise
            attesa = random.uniform(20, 70)
            print(f"Google chiede di rallentare: riprovo tra {attesa:.0f} secondi")
            time.sleep(attesa)


def cmd_elenco():
    # solo i nomi: GitHub nasconde le uscite che contengono "{" (riga del segreto Google)
    _, prodotti, negozi = _foglio()
    # l'apostrofo diritto (In's) romperebbe i comandi di GitHub: si usa quello tipografico
    print(json.dumps([n.nome.replace("'", "\u2019") for n in negozi], ensure_ascii=False))


def cmd_raccogli(nome: str):
    _, prodotti, negozi = _foglio()
    neg = next((n for n in negozi if n.nome == nome or n.slug in (nome, slug(nome))), None)
    if neg is None:
        neg = sheet.Negozio.da_riga(nome)
    print(f"Prodotti: {', '.join(p.name for p in prodotti)}")
    raccogli(neg, prodotti)


def cmd_scrivi():
    sh, prodotti, negozi = _foglio(controlla_schede=True)
    risultati = {}
    for n in negozi:
        r = carica(n)
        if r is not None:
            risultati[n.nome] = r
        print(f"{n.nome}: " + ("nessun risultato" if r is None else
              f"{sum(v.letto for v in r['volantini'])}/{len(r['volantini'])} volantini, "
              f"{len(r['candidati'])} prezzi"))
    sheet.write_results(sh, prodotti, negozi, risultati)
    print("Foglio aggiornato.")


def main():
    args = sys.argv[1:]
    if args[:1] == ["elenco"]:
        return cmd_elenco()
    if args[:1] == ["slug"] and len(args) > 1:
        from comune import slug
        return print(slug(args[1]))
    if args[:1] == ["raccogli"] and len(args) > 1:
        return cmd_raccogli(args[1])
    if args[:1] == ["scrivi"]:
        return cmd_scrivi()
    _, prodotti, negozi = _foglio(controlla_schede=True)
    for n in negozi:
        raccogli(n, prodotti)
    cmd_scrivi()


if __name__ == "__main__":
    main()
