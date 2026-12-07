"""Il Gigante: la scheda del punto vendita elenca i volantini del negozio; ogni volantino si
apre in un visualizzatore (ShopFully) che riceve, insieme alle pagine, l'elenco delle offerte
disegnate sul volantino: nome del prodotto, prezzo e testo letto dalla pagina."""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import config
from comune import Offerta, Volantino, apri, prezzi_da_offerte

DETTAGLIO = "https://ilgigante.net/volantini/dettaglio/?flyer-id={id}&punto={punto}"


def ids_dalla_scheda(html: str) -> list[str]:
    out = []
    for m in re.finditer(r"flyer-id=(\d+)", html):
        if m.group(1) not in out:
            out.append(m.group(1))
    return out


def _cattura(ctx, url: str, chiavi: tuple[str, ...], attesa_s: int = 25) -> dict:
    """Apre il volantino e tiene le risposte del visualizzatore che contengono le chiavi."""
    got: dict = {}

    def on_response(resp):
        for k in chiavi:
            if k in resp.url and k not in got:
                try:
                    got[k] = json.loads(resp.text())
                except Exception:
                    pass

    ctx.on("response", on_response)          # anche le risposte del riquadro interno (iframe)
    page = ctx.new_page()
    try:
        page.goto(url, wait_until="domcontentloaded")
        for _ in range(attesa_s * 2):
            if len(got) == len(chiavi):
                break
            page.wait_for_timeout(500)
    finally:
        page.close()
        ctx.remove_listener("response", on_response)
    return got


def volantini(ctx, neg) -> list[Volantino]:
    page = apri(ctx, neg.pagina, 3_000)
    try:
        ids = ids_dalla_scheda(page.content())
    finally:
        page.close()
    if not ids:
        return []
    info = _cattura(ctx, DETTAGLIO.format(id=ids[0], punto=neg.codice), ("customResources/flyers",))
    lista = ((info.get("customResources/flyers") or {}).get("data") or {}).get("list") or {}
    out = []
    for i in ids:
        x = lista.get(i, {})
        dal = date.fromisoformat(x["start_date"]) if x.get("start_date") else None
        al = date.fromisoformat(x["end_date"]) if x.get("end_date") else None
        out.append(Volantino(neg.nome, x.get("title") or f"Volantino {i}",
                             DETTAGLIO.format(id=i, punto=neg.codice), i, dal, al))
    return out


def offerte_da_gibs(d: dict) -> list[Offerta]:
    out = []
    for g in d.get("data") or []:
        s = g.get("settings") or {}
        digits = (s.get("price_extended") or {}).get("digits") or ""
        m = re.search(r"\d+(?:[.,]\d+)?", digits or s.get("price") or "")
        if not m:
            continue
        prezzo = float(m.group(0).replace(",", "."))
        nome = " ".join(x for x in (g.get("title"), s.get("brand"), g.get("description"),
                                    s.get("price_suffix")) if x)
        out.append(Offerta(" ".join(nome.split()), prezzo,
                           dettagli=" ".join((s.get("google_vision_text") or "").split())))
    return out


def prezzi(ctx, neg, vol: Volantino, prodotti):
    cache = Path(config.CACHE_DIR, "gigante", f"{vol.codice}.json")
    if cache.exists():
        gibs = json.loads(cache.read_text())
    else:
        got = _cattura(ctx, vol.url, (f"flyers/{vol.codice}/flyerGibs",))
        gibs = got.get(f"flyers/{vol.codice}/flyerGibs")
        if not gibs:
            vol.esito = "offerte del volantino non ricevute dal visualizzatore"
            return []
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(gibs))
    offerte = offerte_da_gibs(gibs)
    vol.letto = True
    vol.offerte = len(offerte)
    vol.esito = f"letto: {len(offerte)} offerte"
    return prezzi_da_offerte(offerte, prodotti, neg.nome, vol)
