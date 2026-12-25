"""Comandi istantanei: le frasi semplici si eseguono subito, senza passare dal modello.

Vale solo la frase intera ("apri Firefox", "scorri giù"): tutto quello che ha altro dentro ("apri Firefox e
cerca…") torna None e va al cervello come sempre. L'idea viene da Freefall (MIT), la grammatica è di NEXUS.
"""
import re

# cose che "apri X" non deve trattare come un'app
_NOT_APPS = re.compile(r"\b(file|cartell|sito|pagina|scheda|link|folder|page|site|tab|e|and|poi|con|su|in)\b", re.I)
_PREFIX = r"^\s*(?:(?:ehi|hey|ok|okay)[\s,]+)?(?:{name}[\s,]+)?(?:(?:per favore|please|puoi|can you)[\s,]+)?"
_SUFFIX = re.compile(r"(?:[\s,]+(?:per favore|please|grazie))?[\s.!?]*$", re.I)

# frase -> (tool, argomenti, risposta)
_RULES = (
    (r"scorri (?:in )?gi[uù]|vai gi[uù]|scroll down", "scroll", {"direction": "giu"}, ""),
    (r"scorri (?:in )?su|vai su|scroll up", "scroll", {"direction": "su"}, ""),
    (r"(?:apri )?(?:una )?nuova scheda|new tab", "press_keys", {"combo": "ctrl+t"}, ""),
    (r"chiudi (?:la |questa )?scheda|close (?:the |this )?tab", "press_keys", {"combo": "ctrl+w"}, ""),
    (r"riapri (?:la )?scheda(?: chiusa)?|reopen (?:the )?tab", "press_keys", {"combo": "ctrl+shift+t"}, ""),
    (r"(?:vai alla )?scheda successiva|prossima scheda|next tab", "press_keys", {"combo": "ctrl+tab"}, ""),
    (r"(?:vai alla )?scheda precedente|previous tab", "press_keys", {"combo": "ctrl+shift+tab"}, ""),
    (r"torna indietro|pagina precedente|go back", "press_keys", {"combo": "alt+left"}, ""),
    (r"ricarica(?: la pagina)?|aggiorna la pagina|reload(?: the page)?", "press_keys", {"combo": "f5"}, ""),
    (r"seleziona tutto|select all", "press_keys", {"combo": "ctrl+a"}, ""),
    (r"copia|copy", "press_keys", {"combo": "ctrl+c"}, ""),
    (r"incolla|paste", "press_keys", {"combo": "ctrl+v"}, ""),
    (r"(?:metti in )?pausa(?: la musica| il video)?|pause", "media_control", {"action": "pausa"}, ""),
    (r"(?:riprendi|fai partire) (?:la musica|il video)|play", "media_control", {"action": "play"}, ""),
    (r"(?:prossima|prossimo) (?:canzone|brano|video)|next (?:song|track)", "media_control", {"action": "avanti"}, ""),
    (r"(?:canzone|brano) precedente|previous (?:song|track)", "media_control", {"action": "indietro"}, ""),
    (r"alza(?: il)? volume|volume (?:più )?su|volume up", "press_keys", {"combo": "volumeup"}, ""),
    (r"abbassa(?: il)? volume|volume (?:più )?gi[uù]|volume down", "press_keys", {"combo": "volumedown"}, ""),
    (r"(?:togli|cancella|pulisci) (?:(?:i|le|la|tutto|tutti i|tutte le) )?(?:segni|cerchi|disegni|note|nota|scritte|scritta)"
     r"(?: (?:dallo|sullo) schermo)?|pulisci (?:lo )?schermo|clear (?:the )?(?:drawings|screen)", "clear_drawings", {}, ""),
    (r"(?:(?:attiva|inizia|metti|accendi) )?(?:il )?(?:parlato|ascolto) continuo|(?:modalit[aà] )?conversazione continua"
     r"|ascoltami sempre", "set_listening", {"mode": "continuo"}, None),
    (r"(?:disattiva|ferma|togli|spegni|chiudi|stop) (?:il )?(?:parlato|ascolto) continuo"
     r"|smetti di ascoltar(?:mi|e)(?: sempre)?", "set_listening", {"mode": "parola"}, None),
)
_RULES = tuple((re.compile(rf"(?:{rx})\Z", re.I), t, a, r) for rx, t, a, r in _RULES)
_VOLUME = re.compile(r"(?:metti |imposta )?(?:il )?volume al? (\d{1,3})(?: ?%| per ?cento)?\Z", re.I)
_OPEN = re.compile(r"(?:(?:mi )?(?:apri|apre|avvii?|lanci)|aprimi|avvia|lancia|"
                   r"(?:(?:mi )?(?:puoi|potresti) )?(?:aprirmi|aprire|avviare)|(?:mi )?potresti (?:aprire|avviare)|open|launch)\s+(?:(?:il|la|lo|l'|the)\s*)?([\w .+-]{2,30})\Z", re.I)


_MOVE = r"(?:sposta(?:re|mi)?|sposti|porta(?:re|mi)?|porti|metti(?:mi)?|mettere)"
_ARTICLE = r"(?:(?:il|la|lo|the)\s+|l'\s*)?"
_SPACE = r"(?:spazio(?: virtuale| di lavoro)?|desktop(?: virtuale)?)"
_HERE = re.compile(rf"{_MOVE}\s+{_ARTICLE}([\w .+-]{{2,30}}?)\s+(?:qui|qua|(?:(?:in|su|nel|sul|nello|sullo)\s+)?"
                   rf"(?:questo|quest'|mio|il mio)\s*{_SPACE})(?:\s+(?:qui|qua))?\Z", re.I)
_TO_SPACE = re.compile(rf"{_MOVE}\s+{_ARTICLE}([\w .+-]{{2,30}}?)\s+(?:in|su|nel|sul|nello|sullo|al|allo)\s+"
                       rf"{_SPACE}\s+(?:numero\s+)?([1-9]|uno|due|tre|quattro)\Z", re.I)
_INSTALL = re.compile(r"(?:(?:mi )?(?:scarica|scarichi|installa|installi)|(?:scaricami|installami)|"
                      r"(?:(?:mi )?(?:puoi|potresti) )?(?:scaricare|installare|scaricarmi|installarmi)|install|download)"
                      r"\s+(?:(?:l'app(?:licazione)?|l'applicazione|il programma|app)\s+(?:di\s+)?)?"
                      r"(?:(?:il|la|lo|l'|the)\s*)?([\w .+-]{2,30})\Z", re.I)
# "scarica il video / la musica" non è un'app: decide il modello
_NOT_SOFTWARE = re.compile(r"\b(video|foto|musica|canzone|canzoni|film|documento|immagine|aggiornament\w*|gioco|"
                           r"questo|quello|tutto|ultim\w*|allegato|pdf)\b", re.I)
_NUMBERS = {"un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8,
            "nove": 9, "dieci": 10, "quindici": 15, "venti": 20, "trenta": 30, "quaranta": 40, "quarantacinque": 45}
_AMOUNT = rf"(\d{{1,3}}|mezz[' ]?|{'|'.join(sorted(_NUMBERS, key=len, reverse=True))})\s*(second[io]|minut[io]|or[ae])"
_TIMER = re.compile(rf"(?:(?:metti|imposta|fai partire|avvia|crea)\s+)?(?:un\s+)?timer\s+(?:di|da|per)\s+{_AMOUNT}\Z", re.I)
_REMIND = (re.compile(rf"(?:ricordami|ricordarmi)\s+(?:tra|fra)\s+{_AMOUNT}\s+(?:di\s+|che\s+)?(?P<what>.+)\Z", re.I),
           re.compile(rf"(?:tra|fra)\s+{_AMOUNT}\s+(?:ricordami|avvisami)\s+(?:di\s+|che\s+)?(?P<what>.+)\Z", re.I),
           re.compile(rf"(?:ricordami|ricordarmi)\s+(?:di\s+|che\s+)?(?P<what>.+?)\s+(?:tra|fra)\s+{_AMOUNT}\Z", re.I))
_LEFT = re.compile(r"(?:quanto (?:tempo )?manca(?: al (?:timer|promemoria))?|(?:che|quali) (?:timer|promemoria) "
                   r"(?:ho|ci sono)|(?:elenca|dimmi) i (?:miei )?(?:timer|promemoria))\Z", re.I)
_CANCEL = re.compile(r"(?:annulla|cancella|ferma|togli|stoppa)\s+(?:(il|i|tutti i)\s+)?(?:miei\s+)?"
                     r"(?:timer|promemoria)\Z", re.I)


def _minutes(amount, unit):
    amount = amount.lower().strip(" '")
    value = 0.5 if amount == "mezz" else float(_NUMBERS.get(amount, amount))
    unit = unit.lower()
    return value / 60 if unit.startswith("second") else value * 60 if unit.startswith("or") else value


def _timers(phrase):
    m = _TIMER.match(phrase)
    if m:
        return "reminder", {"minutes": _minutes(m.group(1), m.group(2)), "text": f"timer di {m.group(1)} {m.group(2)}"}, None
    for n, rx in enumerate(_REMIND):
        m = rx.match(phrase)
        if m:
            amount, unit = (m.group(2), m.group(3)) if n == 2 else (m.group(1), m.group(2))
            return "reminder", {"minutes": _minutes(amount, unit), "text": m.group("what").strip()}, None
    if _LEFT.match(phrase):
        return "list_reminders", {}, None
    m = _CANCEL.match(phrase)
    if m:
        return "cancel_reminder", {"text": "tutti" if (m.group(1) or "").lower() in ("i", "tutti i") else ""}, None
    return None


# scrivere, disegnare e attaccare note: senza "sullo schermo" (o i due punti) decide il modello
_JOT = re.compile(r"(?:prendi|segna|segnati)\s+(?:(?:un|una)\s+)?(?:appunt[oi]|nota)\s*:?\s+(.+)\Z", re.I)
_WRITE = (re.compile(r"(?:scrivi|scrivimi) sullo schermo\s*[:,]?\s+(?:che |la scritta |con scritto )?(.+)\Z", re.I),
          re.compile(r"(?:scrivi|scrivimi)\s+(?:la scritta\s+)?(.+?)\s+sullo schermo\Z", re.I))
_NOTE = re.compile(r"(?:metti|mettimi|crea|aggiungi|attacca|scrivi)\s+(?:(?:una|un)\s+)?(?:nota|post[ -]?it|appunt[oi])"
                   r"(?:\s+sullo schermo(?:\s*[:,]\s*|\s+)|\s*:\s*|\s+(?:che dice|con scritto)\s+)"
                   r"(?:che dice\s+|con scritto\s+)?(.+)\Z", re.I)
# le cose che NEXUS sa già disegnare, senza chiedere al modello (l'ordine conta: "albero di natale" prima di "albero")
_SHAPES = {"pupazzo di neve": "pupazzo_di_neve", "albero di natale": "albero_di_natale", "cerchio": "cerchio",
           "riquadro": "riquadro", "quadrato": "riquadro", "linea": "linea", "freccia": "freccia", "cuore": "cuore",
           "stella": "stella", "spunta": "spunta", "croce": "croce", "faccina": "faccina", "casa": "casa",
           "albero": "albero", "sole": "sole", "fiore": "fiore", "gatto": "gatto", "luna": "luna", "nuvola": "nuvola",
           "macchina": "macchina", "regalo": "regalo", "cane": "cane", "cagnolino": "cane", "gattino": "gatto",
           "bicicletta": "bicicletta", "bici": "bicicletta", "pesce": "pesce", "babbo natale": "babbo_natale"}
_DRAW = re.compile(r"(?:(?:mi|puoi)\s+)?(?:disegna|disegnami|disegni|disegno|disegnare|fai|fare|fammi)\s+(?:(?:un|una|uno|il)\s+)?("
                   + "|".join(_SHAPES) + r")(?:\s+(giall[oa]|ross[oa]|verde|blu|bianc[oa]|ner[oa]|rosa))?"
                   r"\s+(?:sullo|sul mio|nello) schermo\Z", re.I)
# "metti Firefox sullo schermo", "porta la calcolatrice in primo piano": aprire e mostrare
_SHOW = re.compile(r"(?:metti|mettimi|porta|portami|mostra|mostrami|fammi vedere)\s+(?:(?:il|la|lo|the)\s+|l'\s*)?"
                   r"([\w .+-]{2,30}?)\s+(?:sullo schermo|in primo piano)\Z", re.I)
_COLOR = {"gial": "giallo", "ross": "rosso", "verd": "verde", "blu": "blu", "bian": "bianco", "ner": "nero", "rosa": "rosa"}


def _screen(phrase):
    m = _NOTE.match(phrase) or _JOT.match(phrase)          # "prendi appunti Marco": un post-it, non un file
    if m:
        return "note_on_screen", {"text": m.group(1).strip()}, None
    m = _DRAW.match(phrase)
    if m:
        color = next((v for k, v in _COLOR.items() if (m.group(2) or "").lower().startswith(k)), "")
        return "draw_on_screen", {"shape": _SHAPES[m.group(1).lower()], **({"color": color} if color else {})}, None
    for rx in _WRITE:
        m = rx.match(phrase)
        if m:
            return "write_on_screen", {"text": m.group(1).strip().strip('"«»“”')}, None
    return None


# "crea un evento su Google Calendar fra un'ora chiamato Marco": i pezzi arrivano in qualsiasi ordine
_EVENT = re.compile(r"\b(?:crea|creami|fai|fammi|metti|mettimi|aggiungi|segna|segnami|fissa)\b.{0,40}?\b(?:evento|appuntamento)\b", re.I)
_EVENT_IN = re.compile(r"\b(?:fra|tra)\s+(mezz[' ]?|un['’]?|\d{1,3}|" + "|".join(sorted(_NUMBERS, key=len, reverse=True))
                       + r")\s*(minut[oi]|or[ae])\b", re.I)
_EVENT_AT = re.compile(r"\b(?:(oggi|domani)\s+)?alle(?:\s+ore)?\s+([01]?\d|2[0-3])(?:(?:[:.]|\s+e\s+)([0-5]\d|mezz[ao]))?(?:\s+di\s+(oggi|domani))?\b", re.I)
_EVENT_NAME = re.compile(r"\b(?:chiamat[oa]|intitolat[oa]|che si chiama|dal titolo|con (?:il )?(?:nome|titolo))\s+(.+?)"
                         r"(?=\s+(?:fra|tra|alle|domani|oggi|su google|sul (?:mio )?calendario|nel (?:mio )?calendario)\b|\Z)", re.I)


def _event(phrase):
    if not _EVENT.search(phrase):
        return None
    name = _EVENT_NAME.search(phrase)
    if not name:
        return None                                   # senza nome o con cose in più decide il modello
    args = {"title": name.group(1).strip().strip('"«»“”')}
    rest = phrase[:name.start()] + " " + phrase[name.end():]
    soon, at = _EVENT_IN.search(rest), _EVENT_AT.search(rest)
    if soon:
        amount = soon.group(1).lower().strip(" '’")
        value = 0.5 if amount == "mezz" else float(_NUMBERS.get(amount, amount))
        args["in_minutes"] = value * 60 if soon.group(2).lower().startswith("or") else value
    elif at:
        minute = (at.group(3) or "00").lower()
        args["time"] = f"{int(at.group(2))}:{'30' if minute.startswith('mezz') else minute}"
        day = at.group(1) or at.group(4) or ("domani" if re.search(r"\bdomani\b", rest, re.I) else "")
        if day:
            args["date"] = day.lower()
    else:
        return None
    return "calendar_event", args, None


def clean(text, name=""):
    """La frase senza "ehi Nexus", "per favore" e punteggiatura."""
    prefix = re.compile(_PREFIX.format(name=re.escape(name or "nexus")), re.I)
    return " ".join(_SUFFIX.sub("", prefix.sub("", text or "")).split())


def match(text, name="", cfg=None, find_app=None):
    """(tool, argomenti, risposta) se la frase è un comando istantaneo, altrimenti None."""
    phrase = clean(text, name)
    if not phrase or len(phrase) > 90:
        return None
    event = _event(phrase)
    if event:
        return event
    timer = _timers(phrase)
    if timer:
        return timer
    screen = _screen(phrase)
    if screen:
        return screen
    m = _HERE.match(phrase)
    if m and not _NOT_APPS.search(m.group(1)):
        return "window_action", {"app": m.group(1).strip(), "action": "porta_qui"}, "Eccola."
    m = _TO_SPACE.match(phrase)
    if m and not _NOT_APPS.search(m.group(1)):
        space = int(_NUMBERS.get(m.group(2).lower(), m.group(2)))
        return "window_action", {"app": m.group(1).strip(), "action": "sposta_spazio", "space": space}, "Fatto."
    if len(phrase) > 60:
        return None
    for rx, tool, args, reply in _RULES:
        if rx.match(phrase):
            return tool, dict(args), reply
    m = _VOLUME.match(phrase)
    if m:
        return "set_volume", {"percent": min(100, int(m.group(1)))}, f"Volume al {min(100, int(m.group(1)))}%."
    m = _INSTALL.match(phrase)
    if m and len(m.group(1).split()) <= 3 and not _NOT_APPS.search(m.group(1)) \
            and not _NOT_SOFTWARE.search(m.group(1)):
        return "install_app", {"name": m.group(1).strip()}, None
    m = _OPEN.match(phrase) or _SHOW.match(phrase)
    if m and len(m.group(1).split()) <= 3 and not _NOT_APPS.search(m.group(1)):
        wanted = m.group(1).strip()
        if find_app is None:
            from .tools.apps import find_app
        app = find_app(wanted, cfg)
        from .tools.apps import web_app
        if web_app(wanted, app):
            return "open_app", {"name": wanted}, f"Apro {wanted}."
        # solo se il nome corrisponde davvero: le somiglianze vaghe le decide il modello
        if app and (wanted.lower() in app["name"].lower() or wanted.lower() in ("browser", "il browser")):
            return "open_app", {"name": wanted}, f"Apro {app['name']}."
    return None
