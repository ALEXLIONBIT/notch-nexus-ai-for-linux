"""Eventi su Google Calendar senza cercare in giro: si apre la pagina dell'evento già compilata e si salva.

La pagina è quella pubblica "calendar/render?action=TEMPLATE" (usa l'accesso del browser, niente chiavi). Si salva con
Ctrl+S, la scorciatoia di Google Calendar, solo quando davanti c'è davvero quella pagina; dopo si controlla che sia
cambiata, altrimenti si dice all'utente di premere Salva."""
import os
import time
import urllib.parse
from datetime import date, datetime, timedelta

from . import tool
from .apps import open_in_browser
from ..osys import IS_WIN


def when(in_minutes=None, clock="", day="", now=None):
    """L'inizio dell'evento: tra `in_minutes`, oppure alle `clock` (HH:MM) di `day` (oggi, domani o AAAA-MM-GG).
    Senza giorno, un'ora già passata vale per domani. None se non si capisce."""
    now = (now or datetime.now()).replace(second=0, microsecond=0)
    if in_minutes not in (None, ""):
        try:
            return now + timedelta(minutes=float(in_minutes))
        except (TypeError, ValueError, OverflowError):
            return None
    try:
        hour, _, minute = str(clock).strip().replace(".", ":").partition(":")
        at = now.replace(hour=int(hour), minute=int(minute or 0))
        day = str(day).strip().lower()
        if day in ("domani", "tomorrow"):
            return at + timedelta(days=1)
        if day in ("", "oggi", "today"):
            return at + timedelta(days=1) if not day and at <= now else at
        d = date.fromisoformat(day)
        return at.replace(year=d.year, month=d.month, day=d.day)
    except ValueError:
        return None


def timezone():
    """Il fuso del PC (es. Europe/Rome), perché Calendar non legga l'ora in un altro."""
    path = os.path.realpath("/etc/localtime")
    return path.split("zoneinfo/", 1)[1] if "zoneinfo/" in path else ""


def template_url(title, start, minutes=60, details=""):
    stamp = "%Y%m%dT%H%M%S"
    query = {"action": "TEMPLATE", "text": title,
             "dates": f"{start.strftime(stamp)}/{(start + timedelta(minutes=minutes)).strftime(stamp)}"}
    if details:
        query["details"] = details
    if timezone():
        query["ctz"] = timezone()
    return "https://calendar.google.com/calendar/render?" + urllib.parse.urlencode(query)


def spoken(start, now=None):
    days = (start.date() - (now or datetime.now()).date()).days
    day = {0: "oggi", 1: "domani"}.get(days, f"il {start.day}/{start.month}")
    return f"{day} alle {start.strftime('%H:%M')}"


def _title():
    from . import uia
    return uia.active_title()


def _save(before, keys, title=_title, wait=12.0, settle=2.0, pause=time.sleep):
    """Preme Ctrl+S quando davanti c'è la pagina nuova di Calendar. True se la pagina poi è cambiata (salvato)."""
    end = time.monotonic() + wait
    while True:
        seen = title()
        if seen != before and "google calendar" in seen.lower():
            break
        if time.monotonic() >= end:
            return False
        pause(0.25)
    pause(settle)                                  # il titolo arriva prima che la pagina ascolti la tastiera
    editor = title()
    if "google calendar" not in editor.lower():    # l'utente è passato ad altro: non si preme niente
        return False
    keys("ctrl+s")
    end = time.monotonic() + 6
    while time.monotonic() < end:
        pause(0.3)
        now = title()
        if now != editor:
            return "google calendar" in now.lower()
    return False


@tool("calendar_event", "Crea un evento o appuntamento su Google Calendar (cercare sul web NON lo crea). Per \"fra "
      "un'ora\" usa in_minutes=60; per un orario usa time='18:30' e date='domani' o AAAA-MM-GG.",
      {"title": {"type": "string"}, "in_minutes": {"type": "number"}, "time": {"type": "string"},
       "date": {"type": "string"}, "duration": {"type": "number", "description": "minuti, di solito 60"},
       "details": {"type": "string"}}, ["title"])
def calendar_event(ctx, title, in_minutes=None, time="", date="", duration=60, details=""):
    start = when(in_minutes, time, date)
    if start is None:
        return "Quando lo metto? Dimmi tra quanto oppure a che ora."
    title = str(title).strip()[:200] or "Evento"
    try:
        minutes = max(5.0, min(1440.0, float(duration or 60)))
    except (TypeError, ValueError):
        minutes = 60
    url = template_url(title, start, minutes, str(details)[:1000])
    label = f"“{title}” {spoken(start)}"
    ctx.step("📅", f"Creo l'evento {label}")
    before = "" if IS_WIN else _title()
    open_in_browser(ctx, url)
    if not IS_WIN:
        from .. import gnome
        if gnome.available():
            from .inputs import press
            try:
                if _save(before, press):
                    return f"Ho salvato l'evento {label} nel tuo Google Calendar."
            except (RuntimeError, OSError):
                pass
    return f"Ho aperto l'evento {label} già compilato: premi Salva per confermarlo."
