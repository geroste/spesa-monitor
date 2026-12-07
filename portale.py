"""Prezzi già scritti in testo dal portale dei volantini (DoveConviene).

Mentre il programma sfoglia un volantino, il visualizzatore scarica anche i dati
delle offerte (nome del prodotto, prezzo...). Qui li leggiamo e cerchiamo i prodotti
del foglio. Questi prezzi vengono dal portale, non dalla nostra lettura del volantino:
per questo nella tabella sono ARANCIONI, e valgono solo se l'OCR non ha trovato niente.
"""
from __future__ import annotations

import json
from pathlib import Path

from products import Candidate, Product, build_candidate, matches

TEXT_KEYS = ("title", "name", "nome", "description", "descrizione", "brand", "marca",
             "subtitle", "label", "product", "prodotto", "quantity", "format", "formato",
             "unit", "weight", "size")
SKIP_PRICE = ("unit", "kg", "liter", "litre", "litro", "per_", "old", "original", "full",
              "before", "regular", "barrato", "pieno")


def _num(v):
    try:
        f = float(str(v).replace("€", "").replace(",", ".").strip())
    except (TypeError, ValueError):
        return None
    return f if 0.1 <= f <= 300 else None


def offers_from_json(data) -> list[tuple[str, float]]:
    """Cerca negli oggetti JSON quelli che hanno un testo e un prezzo:
    ritorna [(testo, prezzo)]. Non dipende dal formato preciso del portale."""
    out = []

    def walk(x):
        if isinstance(x, dict):
            texts, prices = [], []
            for k, v in x.items():
                kl = str(k).lower()
                if isinstance(v, str) and any(t in kl for t in TEXT_KEYS) and len(v) < 300:
                    texts.append(v)
                if ("price" in kl or "prezz" in kl) and not any(s in kl for s in SKIP_PRICE):
                    if isinstance(v, dict):          # es. "prices": {"price": .., "old_price": ..}
                        for k2, v2 in v.items():
                            k2 = str(k2).lower()
                            if ("price" in k2 or "prezz" in k2 or k2 in ("value", "amount")) \
                                    and not any(s in k2 for s in SKIP_PRICE):
                                n = _num(v2) if not isinstance(v2, (dict, list)) else None
                                if n is not None:
                                    prices.append(n)
                    elif not isinstance(v, list):
                        n = _num(v)
                        if n is not None:
                            prices.append(n)
            if texts and prices:
                out.append((" ".join(texts), min(prices)))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(data)
    return out


def offers_from_html(html: str) -> list[tuple[str, float]]:
    """La pagina del volantino su DoveConviene contiene l'elenco delle offerte in un
    formato standard per i motori di ricerca (schema.org "Product", nome + prezzo)."""
    import re
    out = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            data = json.loads(block)
        except Exception:
            continue
        for d in data if isinstance(data, list) else [data]:
            if not isinstance(d, dict) or d.get("@type") != "Product":
                continue
            offer = d.get("offers") or {}
            if isinstance(offer, list):
                offer = offer[0] if offer else {}
            price = _num(offer.get("price")) if isinstance(offer, dict) else None
            name = str(d.get("name") or "").strip()
            if name and price is not None:
                out.append((name, price))
    return out


def candidates_from_html(html: str, products: list[Product], chain: str, url: str,
                         valid_to=None) -> list[Candidate]:
    return _to_candidates(offers_from_html(html), products, chain, url, valid_to)


def candidates(files: list[Path], products: list[Product], chain: str, url: str,
               valid_to=None) -> list[Candidate]:
    offers = []
    for f in files:
        try:
            offers += offers_from_json(json.loads(f.read_text(encoding="utf-8", errors="replace")))
        except Exception:
            continue
    return _to_candidates(offers, products, chain, url, valid_to)


def _to_candidates(offers, products, chain, url, valid_to) -> list[Candidate]:
    out, seen = [], set()
    if True:
        for text, price in offers:
            for p in products:
                if not matches(p, text):
                    continue
                key = (p.name, text, price)
                if key in seen:
                    continue
                seen.add(key)
                c = build_candidate(p, chain, "portale", f"{text} {price:.2f} €", price,
                                    url, valid_to, allow_no_unit=True)
                if c:
                    out.append(c)
    return out
