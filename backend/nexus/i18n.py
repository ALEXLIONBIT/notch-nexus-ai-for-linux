"""Lingua di NEXUS: quella del sistema operativo, oppure config "language" ("auto" = quella del sistema).

- l'assistente parla, ascolta (Whisper) e risponde nella lingua scelta: it, en, es, fr, de, pt
- le scritte dell'app sono in italiano o in inglese (per tutte le altre lingue: inglese).
  Il dizionario sta in ui/qml/i18n/en.json (testo italiano → inglese) ed è lo stesso per interfaccia e backend.
"""
import json
import locale
import os
import re
import sys

from .config import ROOT

# lingua → (nome da dire al modello, voce Piper predefinita)
SPEECH = {
    "it": ("italiano", "it_IT-paola-medium"),
    "en": ("English", "en_US-lessac-medium"),
    "es": ("español", "es_ES-davefx-medium"),
    "fr": ("français", "fr_FR-siwis-medium"),
    "de": ("Deutsch", "de_DE-thorsten-medium"),
    "pt": ("português", "pt_BR-faber-medium"),
}
DEFAULT_VOICES = {v for _, v in SPEECH.values()}


def system_lang():
    """Le prime due lettere della lingua del sistema operativo (es. 'it', 'en')."""
    if sys.platform == "win32":
        try:
            import ctypes
            lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            name = locale.windows_locale.get(lcid, "")
            if name:
                return name[:2].lower()
        except Exception:
            pass
    for var in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG"):
        v = os.environ.get(var, "")
        if v and v not in ("C", "POSIX") and not v.startswith("C."):
            return v.split(":")[0][:2].lower()
    try:
        name = locale.getlocale()[0] or ""
        if name:
            return name[:2].lower()
    except Exception:
        pass
    return "it"


def lang(cfg=None):
    """Lingua in cui NEXUS parla e ascolta."""
    v = ((cfg or {}).get("language") or "auto").lower()
    if v == "auto":
        v = system_lang()
    return v if v in SPEECH else "en"


def ui_lang(cfg=None):
    """Lingua delle scritte dell'app: italiano o inglese."""
    return "it" if lang(cfg) == "it" else "en"


def lang_name(cfg=None):
    return SPEECH[lang(cfg)][0]


def voice(cfg):
    """La voce Piper: quella scelta dall'utente, ma se è una predefinita segue la lingua."""
    v = cfg.get("voice") or ""
    if not v or v in DEFAULT_VOICES:
        return SPEECH[lang(cfg)][1]
    return v


# ---------------------------------------------------------------- traduzione dei testi
_DICT = None
_PATTERNS = []
_cfg = None


def _load():
    global _DICT
    if _DICT is not None:
        return _DICT
    _DICT = {}
    for base in (ROOT / "ui" / "qml" / "i18n", ROOT / "qml" / "i18n"):
        f = base / "en.json"
        if f.exists():
            try:
                _DICT = json.loads(f.read_text(encoding="utf-8"))
            except ValueError as e:
                print("i18n: en.json non valido:", e)
            break
    # voci con {} = testi con un pezzo che cambia (nomi, numeri): diventano espressioni regolari
    for src, dst in _DICT.items():
        if "{}" in src:
            rx = re.compile("^" + re.escape(src).replace(r"\{\}", "(.+?)") + "$", re.S)
            _PATTERNS.append((rx, dst))
    return _DICT


def set_config(cfg):
    global _cfg
    _cfg = cfg


def t(text, _depth=0):
    """Il testo nella lingua delle scritte (l'originale è in italiano)."""
    if not text or not isinstance(text, str) or ui_lang(_cfg) == "it" or _depth > 3:
        return text
    d = _load()
    if text in d:
        return d[text]
    for rx, dst in _PATTERNS:
        m = rx.match(text)
        if m:
            out = dst
            for g in m.groups():
                out = out.replace("{}", t(g, _depth + 1), 1)
            return out
    return text
