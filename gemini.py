"""Gemini come "correttore" delle letture OCR.

Quando l'OCR trova uno dei prodotti del foglio in un riquadro di volantino, il ritaglio
dell'immagine viene mandato a Gemini (Google AI Studio, piano gratuito) che legge nome,
formato e prezzi come farebbe una persona. Se Gemini conferma il prodotto, il suo prezzo
sostituisce quello dell'OCR; se dice che il prodotto non c'è, la lettura OCR viene scartata.

- Serve la chiave gratuita nel segreto GitHub GEMINI_API_KEY. Senza chiave non fa nulla.
- Per restare nei limiti gratuiti: al massimo GEMINI_MAX richieste per supermercato al giorno,
  risposte già avute salvate nella memoria (lo stesso ritaglio non si chiede due volte), e se
  Google risponde "troppe richieste" si aspetta; se continua, si torna all'OCR normale.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import time
from pathlib import Path

import config

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODELLI = [m for m in os.getenv("GEMINI_MODEL",
                                "gemini-2.5-flash,gemini-flash-latest,gemini-2.0-flash").split(",") if m]
MAX = int(os.getenv("GEMINI_MAX", "40"))

DOMANDA = """Questa immagine è un riquadro di un volantino di un supermercato italiano.
Cerco il prodotto: "{prodotto}".
Se nel riquadro c'è un'offerta per questo prodotto (anche con un nome un po' diverso), leggila.
Rispondi SOLO con un oggetto JSON con questi campi:
- "trovato": true se il prodotto cercato c'è, false altrimenti
- "nome": nome del prodotto come scritto (marca, tipo, varianti)
- "formato": formato della confezione come scritto, per esempio "2 l", "6x33 cl", "12 rotoli", "750 g"
- "prezzo": prezzo da pagare in euro (quello in offerta, NON quello barrato), numero con il punto
- "prezzo_pieno": prezzo barrato o di listino, se c'è, altrimenti null
- "prezzo_unitario": prezzo al kg o al litro stampato sul volantino, se c'è, altrimenti null
- "unita": "kg" o "l" se c'è il prezzo unitario, altrimenti null
- "condizioni": eventuali condizioni (es. "con carta fedeltà", "punti", "acquistandone 2"), altrimenti ""
- "sicuro": true se hai letto tutto chiaramente, false se qualcosa è poco leggibile
Se ci sono più prodotti, rispondi solo per quello cercato."""

_stato = {"usate": 0, "spento": False, "motivo": ""}


def attivo() -> bool:
    return bool(os.getenv("GEMINI_API_KEY")) and not _stato["spento"] and _stato["usate"] < MAX


def riassunto() -> str:
    if not os.getenv("GEMINI_API_KEY"):
        return ""
    s = f"Gemini: {_stato['usate']} controlli"
    return s + (f" (fermato: {_stato['motivo']})" if _stato["motivo"] else "")


def _png(img) -> bytes:
    from PIL import Image
    im = img.convert("RGB")
    if im.width > 1200:                       # basta e avanza, e costa meno "token"
        im = im.resize((1200, int(im.height * 1200 / im.width)), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return b.getvalue()


def _chiedi(dati: bytes, prodotto: str) -> dict | None:
    import requests
    corpo = {
        "contents": [{"parts": [
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(dati).decode()}},
            {"text": DOMANDA.format(prodotto=prodotto)}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    if "2.5" in "".join(MODELLI[:1]):   # niente "ragionamento": risposta più veloce
        corpo["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}
    chiave = os.environ["GEMINI_API_KEY"]
    for modello in MODELLI:
        for tentativo in range(3):
            try:
                c = dict(corpo)
                if "2.5" not in modello:
                    c["generationConfig"] = {k: v for k, v in corpo["generationConfig"].items()
                                             if k != "thinkingConfig"}
                r = requests.post(URL.format(model=modello), params={"key": chiave},
                                  json=c, timeout=120)
            except Exception as e:
                print(f"      Gemini: errore di rete ({e})")
                time.sleep(5)
                continue
            if r.status_code == 429:          # troppe richieste in questo minuto
                if tentativo < 2:
                    time.sleep(30 * (tentativo + 1))
                    continue
                _stato["spento"], _stato["motivo"] = True, "limite gratuito raggiunto"
                return None
            if r.status_code == 404:          # modello non disponibile: si prova il prossimo
                print(f"      Gemini: modello {modello} non disponibile")
                break
            if r.status_code in (401, 403):
                _stato["spento"], _stato["motivo"] = True, f"chiave non valida ({r.status_code})"
                return None
            if r.status_code == 400:          # richiesta non accettata da questo modello
                print(f"      Gemini {modello}: {r.text[:200]}")
                break
            if not r.ok:
                print(f"      Gemini {modello}: risposta {r.status_code}")
                time.sleep(5)
                continue
            try:
                parti = r.json()["candidates"][0]["content"]["parts"]
                testo = "".join(p.get("text", "") for p in parti if not p.get("thought"))
                testo = testo.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
                d = json.loads(testo)
                d = d[0] if isinstance(d, list) and d else d
                print(f"      Gemini ({modello}): {json.dumps(d, ensure_ascii=False)[:160]}")
                return d
            except Exception as e:
                print(f"      Gemini {modello}: risposta non leggibile ({e}): {r.text[:200]}")
                return None
    return None


def leggi(img, prodotto: str) -> dict | None:
    """Chiede a Gemini di leggere il riquadro. None se Gemini non è disponibile."""
    if not attivo():
        return None
    dati = _png(img)
    chiave = hashlib.sha1(dati + prodotto.encode()).hexdigest()[:20]
    cache = Path(config.CACHE_DIR, "gemini", f"{chiave}.json")
    if cache.exists():
        try:
            return json.loads(cache.read_text())
        except ValueError:
            pass
    _stato["usate"] += 1
    d = _chiedi(dati, prodotto)
    if isinstance(d, dict):
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(d, ensure_ascii=False))
        return d
    return None


def correggi(img, prod, cand):
    """Rilegge con Gemini il riquadro di un prezzo trovato con l'OCR.
    Ritorna il prezzo corretto, None se Gemini dice che il prodotto non c'è,
    oppure il prezzo dell'OCR com'era se Gemini non è disponibile."""
    from products import build_candidate, matches
    d = leggi(img, prod.name)
    if d is None:
        return cand
    if not d.get("trovato"):
        return None
    try:
        prezzo = float(str(d.get("prezzo")).replace(",", "."))
    except (TypeError, ValueError):
        return cand
    nome = str(d.get("nome") or "")
    if not matches(prod, f"{prod.name} {nome} {d.get('formato') or ''}"):
        return None          # Gemini ha letto una variante esclusa nel foglio (es. "zero")
    noti = {}
    if d.get("prezzo_unitario") and d.get("unita") in ("kg", "l"):
        try:
            noti[d["unita"]] = float(str(d["prezzo_unitario"]).replace(",", "."))
        except ValueError:
            pass
    cond = str(d.get("condizioni") or "")
    testo = f"{nome} {d.get('formato') or ''} {cond}".strip() + " [letto da Gemini]"
    nuovo = build_candidate(prod, cand.chain, cand.source, testo, prezzo, cand.url, cand.valid_to,
                            uncertain=not d.get("sicuro", True) or bool(cond), allow_no_unit=True,
                            known=noti, flyer=cand.flyer)
    if not nuovo:
        return cand
    nuovo.immagine = salva_immagine(img)
    return nuovo


def salva_immagine(img) -> str:
    """Salva il ritaglio tra i risultati: alla fine viene pubblicato e mostrato nel foglio."""
    dati = _png(img)
    nome = hashlib.sha1(dati).hexdigest()[:16] + ".jpg"
    p = Path(config.RESULTS_DIR, "immagini", nome)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(dati)
    return nome
