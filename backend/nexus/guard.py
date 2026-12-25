"""Conferme che non si saltano: inviare, cancellare per sempre, pagare, pubblicare.

Valgono anche in Automode (si spengono solo con "confirm_sensitive": false in config.json). Il controllo sta in
un punto solo, prima di ogni tool (tools/__init__.py), così vale per mouse, tastiera, elementi e browser.
È una rete di sicurezza basata sulle scritte dei pulsanti: riduce gli errori, non li rende impossibili.
"""
import re

from .osys import IS_WIN

SEND, DELETE, PAY, PUBLISH = "inviare", "cancellare", "pagare", "pubblicare"

_PATTERNS = (
    (PAY, r"paga|pagare|pagamento|acquista|acquistare|compra|comprare|abbonati|dona|ordina ora|"
          r"(conferma|effettua|invia) (l.)?ordine|pay|buy|purchase|checkout|check out|place (your |the )?order|"
          r"subscribe|donate"),
    (DELETE, r"(elimina|eliminare|cancella|cancellare)(?! (i |il |la )?(filtr|ricerc))|rimuovi|rimuovere|svuota|"
             r"disinstalla|formatta|scarta|delete|remove|erase|uninstall|format|empty (the )?(trash|bin)|discard"),
    (PUBLISH, r"pubblica|pubblicare|publish|post|tweet"),
    (SEND, r"invia|inviare|manda|mandare|spedisci|send|submit|envoyer|enviar|senden"),
)
_PATTERNS = tuple((cat, re.compile(rf"(?<![\w-])(?:{rx})(?![\w-])", re.I)) for cat, rx in _PATTERNS)

# app e siti dove Invio manda subito il messaggio
_CHAT = re.compile(r"discord|telegram|whatsapp|signal|slack|element|teams|skype|messenger|instagram|thunderbird|"
                   r"geary|evolution|gmail|outlook|posta|mail", re.I)
# campi dove Invio pubblica quello che hai scritto
_MESSAGE_FIELD = re.compile(r"messaggi|message|comment|commento|rispondi|reply|chat|post|tweet", re.I)
_SEARCH = re.compile(r"cerca|ricerca|search", re.I)
_NEWLINE = re.compile(r"[\r\n]")

_last_browser_field = ""


def risk(label):
    """La categoria di una scritta di pulsante o voce di menu, o "" (i testi lunghi sono contenuto, non comandi)."""
    text = " ".join(str(label or "").split())
    if not text or len(text) > 48 or len(text.split()) > 6:
        return ""
    for category, rx in _PATTERNS:
        if rx.search(text):
            return category
    return ""


def _press_question(label):
    category = risk(label)
    return f"Sto per premere “{label}”: serve a {category}. Confermi?" if category else ""


def _send_question(text):
    text = " ".join(str(text).split())
    return f"Sto per inviare “{text[:100]}”. Confermi?" if text else "Sto per premere Invio e inviare. Confermi?"


def _label_at(x, y):
    """La scritta sotto il punto (coordinate 0-1000): si legge solo un ritaglio attorno, è veloce."""
    from PIL import Image
    from .config import CACHE
    from .tools import screen
    shot = screen.screenshot()
    img = Image.open(shot).convert("L")
    px, py = float(x) / 1000 * img.width, float(y) / 1000 * img.height
    scale = max(1.0, img.width / 1920)
    box = (max(0, int(px - 160 * scale)), max(0, int(py - 28 * scale)),
           min(img.width, int(px + 160 * scale)), min(img.height, int(py + 28 * scale)))
    crop = CACHE / "guard_crop.png"
    img.crop(box).save(crop)
    if IS_WIN:
        rows = [line["words"] for line in screen._ocr_windows(crop)]
    else:
        lines = {}
        try:
            for w in screen._ocr_band(crop, screen._langs()):
                lines.setdefault(w["line"], []).append(w)
        except FileNotFoundError:                    # senza tesseract non si può leggere la scritta
            return ""
        rows = list(lines.values())
    lx, ly, pad = px - box[0], py - box[1], 14 * scale
    for words in rows:
        # parole vicine tra loro = stesso pulsante: un vuoto largo separa due pulsanti affiancati
        groups = [[words[0]]]
        for w in words[1:]:
            last = groups[-1][-1]
            if w["x"] - (last["x"] + last["w"]) > 24 * scale:
                groups.append([])
            groups[-1].append(w)
        for g in groups:
            x0, x1 = g[0]["x"], g[-1]["x"] + g[-1]["w"]
            y0, y1 = min(w["y"] for w in g), max(w["y"] + w["h"] for w in g)
            if x0 - pad <= lx <= x1 + pad and y0 - pad <= ly <= y1 + pad:
                return " ".join(w["text"] for w in g)
    return ""


def _in_chat_app():
    from .tools import uia
    return bool(_CHAT.search(uia.active_title()))


def question(name, args):
    """La domanda da fare prima di eseguire il tool, o "" se non serve."""
    global _last_browser_field
    args = args or {}
    if name == "ui_press":
        from .tools import uia
        role, label = uia.describe(args.get("id"))
        return "" if role in ("entry", "text") else _press_question(label)
    if name == "ui_write":
        from .tools import uia
        _, label = uia.describe(args.get("id"))
        sends = args.get("enter") or _NEWLINE.search(str(args.get("text", "")))
        if sends and (_MESSAGE_FIELD.search(label) or _in_chat_app()) and not _SEARCH.search(label):
            return _send_question(args.get("text", ""))
        return ""
    if name == "click_text":
        return _press_question(args.get("text", ""))
    if name == "click":
        if args.get("button", "left") != "left":
            return ""
        return _press_question(_label_at(args.get("x", 0), args.get("y", 0)))
    if name == "press_keys":
        keys = set(str(args.get("combo", "")).lower().replace(" ", "").split("+"))
        enter = bool(keys & {"enter", "invio"})
        if keys & {"delete", "canc"} and "shift" in keys:
            return "Sto per cancellare per sempre, senza passare dal cestino. Confermi?"
        if enter and (keys & {"ctrl", "control"} or (len(keys) == 1 and _in_chat_app())):
            return _send_question("")
        return ""
    if name == "type_text":
        text = str(args.get("text", ""))
        sends = args.get("enter") or _NEWLINE.search(text)
        if sends and args.get("terminal"):
            return f"Sto per eseguire nel terminale: {text[:100]}. Confermi?"
        return _send_question(text) if sends and _in_chat_app() else ""
    if name == "browser_click":
        element = str(args.get("element", ""))
        if _SEARCH.search(element):
            return ""
        element = re.sub(r"\b(button|link|pulsante|bottone|icon|icona|menu item)\b", "", element, flags=re.I)
        return _press_question(" ".join(element.split()))
    if name in ("browser_type", "browser_fill_form"):
        _last_browser_field = str(args.get("element", ""))
        if args.get("submit") and _MESSAGE_FIELD.search(_last_browser_field) and not _SEARCH.search(_last_browser_field):
            return _send_question(args.get("text", ""))
        return ""
    if name == "browser_press_key":
        key = str(args.get("key", "")).lower()
        if key.endswith("enter") and _MESSAGE_FIELD.search(_last_browser_field) \
                and not _SEARCH.search(_last_browser_field):
            return _send_question("")
        return ""
    if name == "browser_handle_dialog":
        return "La pagina chiede una conferma: la accetto?" if args.get("accept") else ""
    return ""
