"""Aprire applicazioni, link e ricerche."""
import configparser
import difflib
import json
import os
import subprocess
import time
import urllib.parse
from pathlib import Path

from . import tool
from ..osys import IS_WIN, run, popen, open_path

DIRS = [Path.home() / ".local/share/applications", Path("/usr/share/applications"),
        Path("/var/lib/flatpak/exports/share/applications"),
        Path.home() / ".local/share/flatpak/exports/share/applications"]

ALIASES = {
    "chrome": "google chrome", "google": "google chrome", "browser": "google chrome",
    "terminale": "konsole", "terminal": "konsole", "file": "dolphin", "cartelle": "dolphin",
    "esplora file": "dolphin", "impostazioni": "impostazioni di sistema",
    "calcolatrice": "kcalc", "musica": "spotify", "editor": "kate",
}


if IS_WIN:
    ALIASES = {
        "chrome": "google chrome", "google": "google chrome", "browser": "microsoft edge", "edge": "microsoft edge",
        "terminale": "terminale", "terminal": "terminale", "powershell": "windows powershell",
        "prompt": "prompt dei comandi", "cmd": "prompt dei comandi", "file": "esplora file",
        "cartelle": "esplora file", "esplora risorse": "esplora file", "explorer": "esplora file",
        "impostazioni": "impostazioni", "calcolatrice": "calcolatrice", "musica": "spotify",
        "editor": "blocco note", "notepad": "blocco note", "word": "word", "excel": "excel",
        "paint": "paint", "store": "microsoft store", "negozio": "microsoft store",
    }

_win_cache = {"t": 0.0, "apps": {}}

# programmi di sistema sempre presenti (anche se manca il collegamento nel menu Start)
WIN_SYSTEM_APPS = {
    "blocco note": "notepad.exe", "calcolatrice": "calc.exe", "paint": "mspaint.exe",
    "esplora file": "explorer.exe", "prompt dei comandi": "cmd.exe", "windows powershell": "powershell.exe",
    "gestione attività": "taskmgr.exe", "pannello di controllo": "control.exe", "impostazioni": "ms-settings:",
    "terminale": "wt.exe", "strumento di cattura": "ms-screenclip:", "editor del registro": "regedit.exe",
}


def _win_scan():
    """App di Windows: collegamenti del menu Start (.lnk) + app dello Store (Get-StartApps). Tenute 2 minuti."""
    if time.time() - _win_cache["t"] < 120 and _win_cache["apps"]:
        return _win_cache["apps"]
    apps = {}
    roots = [Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
             Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft/Windows/Start Menu/Programs"]
    for root in roots:
        if not root.is_dir():
            continue
        for f in root.rglob("*.lnk"):
            low = f.stem.lower()
            if any(w in low for w in ("uninstall", "disinstalla", "readme", "leggimi", "help", "guida")):
                continue
            apps.setdefault(low, {"id": str(f), "name": f.stem, "search": f"{low} {f.parent.name.lower()}"})
    try:
        out = run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                   "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                  capture_output=True, text=True, encoding="utf-8", timeout=30).stdout.strip()
        items = json.loads(out) if out else []
        for it in items if isinstance(items, list) else [items]:
            name, appid = it.get("Name") or "", it.get("AppID") or ""
            if name and appid and name.lower() not in apps:
                apps[name.lower()] = {"id": "shell:AppsFolder\\" + appid, "name": name, "search": name.lower()}
    except Exception as e:
        print("Get-StartApps non disponibile:", e)
    _win_cache.update(t=time.time(), apps=apps)
    return apps


def launch_app(app):
    """Avvia un'app trovata con find_app."""
    if IS_WIN:
        if app.get("system"):
            open_path(app["id"])
        elif app["id"].startswith("shell:AppsFolder"):
            popen(["explorer.exe", app["id"]])
        else:
            open_path(app["id"])
    else:
        popen(["gtk-launch", app["id"]])


def scan_apps():
    if IS_WIN:
        return _win_scan()
    apps = {}
    for d in DIRS:
        if not d.is_dir():
            continue
        for f in d.glob("*.desktop"):
            if f.stem in apps:
                continue
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(f, encoding="utf-8")
                e = cp["Desktop Entry"]
            except Exception:
                continue
            if e.get("Type") != "Application" or e.get("NoDisplay", "").lower() == "true":
                continue
            names = [e.get("Name[it]", ""), e.get("Name", ""), e.get("GenericName[it]", ""),
                     e.get("GenericName", ""), e.get("Keywords[it]", ""), e.get("Keywords", ""), f.stem]
            apps[f.stem] = {"id": f.stem, "name": e.get("Name[it]") or e.get("Name", f.stem),
                            "search": " ".join(n.lower() for n in names if n)}
    return apps


def _win_browsers():
    """Browser registrati in Windows: {chiave: {id, name, exe}}."""
    import winreg
    found = {}
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            root = winreg.OpenKey(hive, r"SOFTWARE\Clients\StartMenuInternet")
        except OSError:
            continue
        i = 0
        while True:
            try:
                key = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(root, key) as k:
                    name = winreg.QueryValue(k, None) or key
                with winreg.OpenKey(root, key + r"\shell\open\command") as k:
                    exe = winreg.QueryValue(k, None).strip()
            except OSError:
                continue
            exe = exe.split('"')[1] if exe.startswith('"') else exe.split(" ")[0]
            found.setdefault(key, {"id": key, "name": name, "exe": exe})
    return found


def list_browsers():
    """Browser installati: [{id, name}] (un solo elemento per nome)."""
    if IS_WIN:
        try:
            return sorted(({"id": b["id"], "name": b["name"]} for b in _win_browsers().values()),
                          key=lambda b: b["name"].lower())
        except Exception:
            return []
    found = {}
    for d in DIRS:
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.desktop")):
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(f, encoding="utf-8")
                e = cp["Desktop Entry"]
            except Exception:
                continue
            if e.get("Type") != "Application" or e.get("NoDisplay", "").lower() == "true":
                continue
            mime, cats = e.get("MimeType", ""), e.get("Categories", "")
            if "x-scheme-handler/http" not in mime and not ("WebBrowser" in cats and "Settings" not in cats):
                continue
            name = e.get("Name", f.stem)
            if f.stem.endswith(".settings") or "settings" in name.lower() or "impostazioni" in name.lower():
                continue
            if name not in found or "x-scheme-handler/http" in mime:
                found[name] = {"id": f.stem, "name": name}
    return sorted(found.values(), key=lambda b: b["name"].lower())


def _default_browser():
    try:
        return subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True,
                              timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def open_in_browser(ctx, url):
    """Apre l'url nel browser scelto nelle impostazioni (o in quello di sistema)."""
    b = ctx.cfg.get("browser") or ""
    if IS_WIN:
        exe = _win_browsers().get(b, {}).get("exe") if b else None
        popen([exe, url]) if exe else open_path(url)
        return
    from .windows import bring_app_here, window_ids, show_new_window
    mine = b or _default_browser()
    here = mine and bring_app_here({"id": mine})  # il browser viene da te, e la scheda si apre in quella finestra
    before = None if here else window_ids()
    cmd = ["gtk-launch", b, url] if b else ["xdg-open", url]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    show_new_window(before, mine or "")           # browser chiuso: la sua finestra va portata davanti


# siti che si chiamano come un programma: "apri Google Calendar" apre il sito se non c'è un'app con quel nome
SITES = {
    "google calendar": "calendar.google.com", "calendar": "calendar.google.com", "calendario google": "calendar.google.com",
    "gmail": "mail.google.com", "google drive": "drive.google.com", "drive": "drive.google.com",
    "google documenti": "docs.google.com", "google docs": "docs.google.com", "google fogli": "sheets.google.com",
    "google sheets": "sheets.google.com", "google presentazioni": "slides.google.com",
    "google maps": "maps.google.com", "maps": "maps.google.com", "google foto": "photos.google.com",
    "google photos": "photos.google.com", "google meet": "meet.google.com", "google traduttore": "translate.google.com",
    "youtube": "youtube.com", "youtube music": "music.youtube.com", "whatsapp": "web.whatsapp.com",
    "whatsapp web": "web.whatsapp.com", "instagram": "instagram.com", "facebook": "facebook.com", "tiktok": "tiktok.com",
    "linkedin": "linkedin.com", "reddit": "reddit.com", "twitter": "x.com", "netflix": "netflix.com",
    "prime video": "primevideo.com", "disney plus": "disneyplus.com", "twitch": "twitch.tv", "github": "github.com",
    "chatgpt": "chatgpt.com", "claude": "claude.ai", "gemini": "gemini.google.com", "perplexity": "perplexity.ai",
    "amazon": "amazon.it", "wikipedia": "it.wikipedia.org", "outlook": "outlook.live.com",
}


def web_app(query, app=None):
    """L'indirizzo, se il nome è quello di un sito e l'app trovata (per somiglianza) non è davvero lui."""
    name = " ".join(query.lower().replace("+", " plus").split()).strip(" .!?")
    url = SITES.get(name)
    if not url or (app and (name in app["name"].lower() or name in app.get("search", ""))):
        return None
    return url


def find_app(query, cfg=None):
    raw = query.lower().strip()
    if raw in ("browser", "internet", "il browser") and cfg and cfg.get("browser") and IS_WIN:
        name = _win_browsers().get(cfg["browser"], {}).get("name", "")
        raw = name.lower() or raw
    elif raw in ("browser", "internet", "il browser") and cfg and cfg.get("browser"):
        for a in scan_apps().values():
            if a["id"] == cfg["browser"]:
                return a
    q = ALIASES.get(raw, raw)
    def rate(q, a):
        name = a["name"].lower()
        if q == name:
            return 100
        if name.startswith(q):
            return 85
        if q in name:
            return 75
        if q in a["search"]:
            return 55
        return difflib.SequenceMatcher(None, q, name).ratio() * 60

    best, best_score = None, 0.0
    for a in scan_apps().values():
        # sia il nome detto sia il suo sinonimo: "calcolatrice" è "kcalc" su KDE ma "Calcolatrice" su GNOME
        score = max(rate(raw, a), rate(q, a))
        if score > best_score:
            best, best_score = a, score
    if IS_WIN and best_score < 75 and q in WIN_SYSTEM_APPS:
        import shutil
        target = WIN_SYSTEM_APPS[q]
        if target.endswith(":") or shutil.which(target):
            return {"id": target, "name": q.capitalize(), "search": q, "system": True}
    return best if best_score >= 40 else None


@tool("open_app", "Apre un'applicazione installata sul PC o un sito noto per nome, es. Gmail (es. Chrome, "
      + ("Esplora file, Spotify, Blocco note, Steam)." if IS_WIN else "Dolphin, Spotify, Konsole, Steam)."),
      {"name": {"type": "string", "description": "nome dell'app"}}, ["name"])
def open_app(ctx, name):
    app = find_app(name, ctx.cfg)
    url = web_app(name, app)
    if url:
        ctx.step("🌐", f"Apro {name}")
        open_in_browser(ctx, "https://" + url)
        return f"Ho aperto {name} nel browser."
    if not app:
        return (f"Non ho trovato nessuna app chiamata '{name}'. Se è un sito, aprilo con open_url; "
                "se non sai l'indirizzo usa web_search.")
    ctx.step("🚀", f"Apro {app['name']}")
    from .windows import bring_app_here, window_ids, show_new_window
    if bring_app_here(app):
        return f"{app['name']} era già aperta: l'ho portata qui."
    before = window_ids()
    launch_app(app)
    shown = show_new_window(before, app["id"])
    if shown is False:
        return f"Ho avviato {app['name']}, ma non vedo ancora nessuna sua finestra."
    return f"Ho aperto {app['name']}." + (" È in primo piano." if shown else "")


@tool("open_url", "Apre un sito web nel browser.",
      {"url": {"type": "string", "description": "indirizzo, es. youtube.com"}}, ["url"])
def open_url(ctx, url):
    if "://" not in url:
        url = "https://" + url
    ctx.step("🌐", f"Apro {url}")
    open_in_browser(ctx, url)
    return f"Ho aperto {url}."


@tool("web_search", "Cerca qualcosa su Google aprendo il browser.",
      {"query": {"type": "string"}}, ["query"])
def web_search(ctx, query):
    ctx.step("🔎", f"Cerco: {query}")
    url = "https://www.google.com/search?q=" + urllib.parse.quote(query)
    open_in_browser(ctx, url)
    return f"Ho cercato '{query}' su Google."


@tool("open_folder", "Apre una cartella nel file manager.",
      {"path": {"type": "string", "description": "es. ~/Scaricati" + (", ~/Downloads, C:/Users" if IS_WIN else "")}}, ["path"])
def open_folder(ctx, path):
    p = Path(path).expanduser()
    if not p.exists():
        return f"La cartella {p} non esiste."
    ctx.step("📂", f"Apro {p}")
    open_path(p)
    return f"Ho aperto {p}."
