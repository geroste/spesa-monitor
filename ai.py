"""Lettura delle pagine dei volantini con un'AI che "vede" le immagini (Claude, API di Anthropic).

Per ogni pagina chiede: "ci sono questi prodotti? con che nome, formato e prezzo?"
e riceve una risposta in JSON. Ogni pagina viene letta una volta sola: la risposta
resta in cache/ e i giorni successivi non costa più niente.
Senza la chiave ANTHROPIC_API_KEY il programma usa solo l'OCR, come prima.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import time
from pathlib import Path

import config
from products import Candidate, Product, build_candidate

API_URL = "https://api.anthropic.com/v1/messages"
KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()


def enabled() -> bool:
    return bool(KEY)


def _images_of(path: Path):
    """Pagine come JPEG (lato lungo max 1568 px, quello che l'AI usa al meglio)."""
    from PIL import Image
    if path.suffix.lower() == ".pdf":
        from pdf2image import convert_from_path
        from ocr import POPPLER
        pages = convert_from_path(str(path), dpi=150, poppler_path=POPPLER)
    else:
        pages = [Image.open(path)]
    for i, img in enumerate(pages, 1):
        img = img.convert("RGB")
        s = 1568 / max(img.size)
        if s < 1:
            img = img.resize((int(img.width * s), int(img.height * s)))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=88)
        yield i, buf.getvalue()


def _prompt(products: list[Product]) -> str:
    righe = []
    for p in products:
        r = f'- "{p.name}"'
        if p.alternatives:
            r += f" (può comparire anche come: {', '.join(p.alternatives)})"
        if p.exclude:
            r += f" (NON va bene se è: {', '.join(p.exclude)})"
        righe.append(r)
    return (
        "Questa è una pagina del volantino di un supermercato italiano.\n"
        "Cerco SOLO questi prodotti:\n" + "\n".join(righe) + "\n\n"
        "Per ogni offerta della pagina che corrisponde a uno di questi prodotti, rispondi con "
        "un elemento JSON. Rispondi SOLO con un array JSON, senza altro testo; se non ce ne "
        "sono rispondi []. Formato di ogni elemento:\n"
        '{"prodotto": "<il nome esatto come nella mia lista>", '
        '"nome_letto": "<nome del prodotto come scritto sul volantino>", '
        '"formato": "<quantità, es. 6 x 1,5 L, 750 g, 8 rotoli, 24 pezzi>", '
        '"prezzo": <prezzo di vendita in euro, numero con il punto, es. 1.19>, '
        '"condizioni": "<es. con carta fedeltà, dal 2° pezzo, oppure vuoto>"}\n'
        "Il prezzo è quello scontato/finale, non il prezzo pieno barrato né il prezzo al kg o al "
        "litro. Se un prodotto è simile ma non è lo stesso (altra marca, altro gusto, una parola "
        "esclusa), NON includerlo. Se non riesci a leggere il prezzo con sicurezza, non includerlo."
    )


def _call(jpeg: bytes, prompt: str) -> list:
    global KEY
    import requests
    body = {
        "model": config.AI_MODEL,
        "max_tokens": 1024,
        "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                         "data": base64.b64encode(jpeg).decode()}},
            {"type": "text", "text": prompt},
        ]}],
    }
    headers = {"x-api-key": KEY, "anthropic-version": "2023-06-01",
               "content-type": "application/json"}
    for attempt in range(4):
        r = requests.post(API_URL, json=body, headers=headers, timeout=90)
        if r.status_code in (429, 500, 502, 503, 529):   # occupato: riprova tra poco
            time.sleep(5 * (attempt + 1))
            continue
        if r.status_code in (401, 403):   # chiave sbagliata o senza credito: niente AI oggi
            KEY = ""
            raise RuntimeError(f"chiave API non valida o senza credito ({r.status_code})")
        if r.status_code != 200:
            raise RuntimeError(f"API {r.status_code}: {r.text[:300]}")
        text = "".join(b.get("text", "") for b in r.json().get("content", []))
        m = re.search(r"\[.*\]", text, re.S)
        return json.loads(m.group(0)) if m else []
    raise RuntimeError("API occupata, riprovo domani")


def candidates_from_file(path: Path, products: list[Product], chain: str, url: str,
                         valid_to=None) -> list[Candidate]:
    prompt = _prompt(products)
    pkey = hashlib.sha1((config.AI_MODEL + prompt).encode()).hexdigest()[:10]
    out = []
    for i, jpeg in _images_of(path):
        cache = Path(config.CACHE_DIR, "ai", f"{hashlib.sha1(jpeg).hexdigest()[:16]}_{pkey}.json")
        if cache.exists():
            items = json.loads(cache.read_text())
        else:
            items = _call(jpeg, prompt)
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(items, ensure_ascii=False))
        by_name = {p.name: p for p in products}
        for it in items if isinstance(items, list) else []:
            p = by_name.get(str(it.get("prodotto", "")).strip())
            try:
                price = float(str(it.get("prezzo")).replace(",", "."))
            except (TypeError, ValueError):
                continue
            if p is None or not 0.1 <= price <= 300:
                continue
            letto = f'{it.get("nome_letto", "")} {it.get("formato", "")}'.strip()
            if any(e.lower() in letto.lower() for e in p.exclude):
                continue
            cond = str(it.get("condizioni") or "").strip()
            text = f"{letto} {price:.2f} €" + (f" [{cond}]" if cond else "")
            c = build_candidate(p, chain, "volantino", text, price, url, valid_to)
            if c:
                out.append(c)
    return out

