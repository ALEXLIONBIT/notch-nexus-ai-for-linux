"""Gestione finestre: KDE Plasma (Wayland) tramite script KWin caricati via D-Bus, altri desktop X11 con wmctrl,
Windows con le API Win32 (_win_windows.py).

Elenca, attiva, affianca (sinistra/destra/quarti), massimizza, riduce a icona e chiude finestre.
I risultati tornano indietro tramite il journal (print dello script con un marcatore unico).
"""
import json
import os
import re
import shutil
import subprocess
import time
import uuid

from . import tool
from .. import gnome
from ..config import CACHE
from ..osys import IS_WIN

if IS_WIN:
    from . import _win_windows as w32

QDBUS = "qdbus6"


def use_kwin():
    return not IS_WIN and bool(shutil.which(QDBUS)) and "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


# ---------------------------------------------------------------- X11 generico (wmctrl): Mint, XFCE, MATE…

def _norm(s):
    return re.sub(r"[^a-z0-9àèéìòù]+", " ", (s or "").lower()).strip()


def _wm_list():
    if not shutil.which("wmctrl"):
        raise RuntimeError("per gestire le finestre su questo desktop installa wmctrl (sudo apt install wmctrl)")
    out = subprocess.run(["wmctrl", "-lx"], capture_output=True, text=True, timeout=10).stdout
    wins = []
    for line in out.splitlines():
        p = line.split(None, 4)
        if len(p) < 4 or p[1] == "-1":            # -1 = pannelli/desktop
            continue
        wins.append({"id": p[0], "app": p[2].split(".")[-1], "title": p[4] if len(p) > 4 else ""})
    return wins


def _wm_find(q):
    words = _norm(q).split()
    for w in reversed(_wm_list()):                # le ultime sono le più recenti
        hay = " " + _norm(w["title"]) + " " + _norm(w["app"]) + " "
        if words and all(x in hay for x in words):
            return w
    return None


def _wm_workarea():
    out = subprocess.run(["wmctrl", "-d"], capture_output=True, text=True, timeout=10).stdout
    for line in out.splitlines():
        if " * " in line:
            m = re.search(r"WA: (\d+),(\d+) (\d+)x(\d+)", line)
            if m:
                return tuple(map(int, m.groups()))
    return (0, 0, 1920, 1080)


def _wm(*args):
    subprocess.run(["wmctrl", *args], capture_output=True, timeout=10)

# ---------------------------------------------------------------- GNOME: tramite l'estensione (nexus/gnome.py)

def _gn_find(q):
    words = _norm(q).split()
    best = None
    for w in gnome.windows():                     # dal basso verso l'alto: vince quella attiva, poi la più in alto
        hay = " " + _norm(w["title"]) + " " + _norm(w["app"]) + " " + _norm(w.get("app_id", "")) + " "
        if words and all(x in hay for x in words):
            best = w
            if w["active"]:
                break
    return best


def bring_app_here(app):
    """Se l'app ha già una finestra, anche in un altro spazio di lavoro, la porta qui davanti. True se c'era."""
    if IS_WIN or not gnome.available():
        return False
    ident = app["id"].lower().removesuffix(".desktop") + ".desktop"
    try:
        mine = [w for w in gnome.windows() if w.get("app_id", "").lower() == ident]
        return bool(mine) and gnome.action(mine[-1]["id"], "activate")      # l'ultima usata
    except (RuntimeError, OSError):
        return False


def window_ids():
    """Le finestre aperte adesso, per riconoscere quella che compare dopo un avvio. None se non si possono sapere."""
    if IS_WIN or not gnome.available():
        return None
    try:
        return {w["id"] for w in gnome.windows()}
    except (RuntimeError, OSError):
        return None


def show_new_window(before, app_id="", wait=8.0):
    """Porta davanti la finestra comparsa dopo window_ids(). Un programma partito da un servizio non prende il primo
    piano da solo. Ritorna True se l'ha mostrata, False se non è comparsa, None se non si può controllare."""
    if before is None:
        return None
    ident = app_id.lower().removesuffix(".desktop") + ".desktop" if app_id else ""
    end = time.monotonic() + wait
    try:
        while True:
            new = [w for w in gnome.windows() if w["id"] not in before]
            mine = [w for w in new if w.get("app_id", "").lower() == ident]
            if mine or new:
                return gnome.action((mine or new)[-1]["id"], "activate")
            if time.monotonic() >= end:
                return False
            time.sleep(0.25)
    except (RuntimeError, OSError):
        return None


def _where(w):
    if not w.get("ws"):
        return ""
    return f", spazio {w['ws']}" + (" (qui)" if w.get("here") else "")


# nomi delle azioni dei tool → nomi dell'estensione
_GN_ACTIONS = {"attiva": "activate", "porta_qui": "activate", "massimizza": "maximize", "riduci": "minimize", "ripristina": "restore",
               "schermo_intero": "fullscreen", "chiudi": "close"}

# trova le finestre che corrispondono alla richiesta (titolo o nome dell'app)
_MATCH_JS = r"""
function norm(s) { return String(s || "").toLowerCase().replace(/[^a-z0-9àèéìòù]+/g, " ").trim(); }
function matches(w, q) {
  var hay = " " + norm(w.caption) + " " + norm(w.resourceClass) + " " + norm(w.resourceName) + " ";
  var words = norm(q).split(" ").filter(function (x) { return x.length > 0; });
  if (!words.length) return false;
  for (var i = 0; i < words.length; i++) if (hay.indexOf(words[i]) < 0) return false;
  return true;
}
function normalWindows() {
  var r = [], ws = workspace.windowList();
  for (var i = 0; i < ws.length; i++) {
    var w = ws[i];
    if (w.normalWindow && !w.skipTaskbar && w.resourceClass !== "nexus-ui") r.push(w);
  }
  return r;
}
function find(q) {
  var ws = normalWindows(), best = null;
  for (var i = 0; i < ws.length; i++) if (matches(ws[i], q)) { best = ws[i]; if (ws[i] === workspace.activeWindow) break; }
  return best;
}
function info(w) { return { title: w.caption, app: w.resourceClass, min: w.minimized, active: w === workspace.activeWindow }; }
"""


def run_kwin(body):
    """Esegue codice JS dentro KWin e ritorna l'oggetto stampato con out(...)."""
    tag = "NEXUS" + uuid.uuid4().hex[:10]
    js = _MATCH_JS + f'\nfunction out(o) {{ print("{tag} " + JSON.stringify(o)); }}\ntry {{\n{body}\n}} catch (e) {{ out({{error: String(e)}}); }}\n'
    path = CACHE / f"{tag}.js"
    path.write_text(js)
    since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 1))
    try:
        sid = subprocess.run([QDBUS, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript",
                              str(path), tag], capture_output=True, text=True, timeout=10).stdout.strip()
        if not sid.lstrip("-").isdigit() or int(sid) < 0:
            raise RuntimeError("KWin non ha caricato lo script")
        subprocess.run([QDBUS, "org.kde.KWin", f"/Scripting/Script{sid}", "org.kde.kwin.Script.run"],
                       capture_output=True, timeout=10)
        for _ in range(20):
            time.sleep(0.1)
            log = subprocess.run(["journalctl", "--user", "--since", since, "--no-pager", "-o", "cat"],
                                 capture_output=True, text=True, timeout=10).stdout
            m = re.search(rf"{tag} (.*)", log)
            if m:
                return json.loads(m.group(1))
        return None
    finally:
        subprocess.run([QDBUS, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", tag],
                       capture_output=True, timeout=10)
        path.unlink(missing_ok=True)


def _ensure_open(ctx, app):
    """Se la finestra non c'è, apre l'app e aspetta che compaia."""
    q = json.dumps(app)

    def present(name):
        if IS_WIN:
            return w32.find(name) is not None
        if use_kwin():
            return run_kwin(f"out(find({json.dumps(name)}) ? 1 : 0);") == 1
        if gnome.available():
            return _gn_find(name) is not None
        return _wm_find(name) is not None
    if present(app):
        return True
    from .apps import find_app
    a = find_app(app, ctx.cfg)
    if not a:
        return False
    ctx.step("🚀", f"Apro {a['name']}")
    from .apps import launch_app
    launch_app(a)
    for _ in range(20):
        time.sleep(0.6)
        if present(app) or present(a["name"]):
            return True
    return False


# posizioni: frazioni (x, y, larghezza, altezza) dell'area utile dello schermo
POSITIONS = {
    "sinistra": (0, 0, .5, 1), "destra": (.5, 0, .5, 1), "alto": (0, 0, 1, .5), "basso": (0, .5, 1, .5),
    "alto-sinistra": (0, 0, .5, .5), "alto-destra": (.5, 0, .5, .5),
    "basso-sinistra": (0, .5, .5, .5), "basso-destra": (.5, .5, .5, .5),
    "centro": (.15, .1, .7, .8),
}


def _place_js(app, pos):
    fx, fy, fw, fh = POSITIONS[pos]
    return f"""
var w = find({json.dumps(app)});
if (!w) {{ out({{ok: false}}); }} else {{
  w.minimized = false;
  if (w.fullScreen) w.fullScreen = false;
  w.setMaximize(false, false);
  var a = workspace.clientArea(KWin.MaximizeArea, w);
  w.frameGeometry = {{ x: a.x + a.width * {fx}, y: a.y + a.height * {fy}, width: a.width * {fw}, height: a.height * {fh} }};
  workspace.activeWindow = w;
  out({{ok: true, title: w.caption}});
}}"""


@tool("list_windows", "Elenca le finestre aperte (titolo e app).")
def list_windows(ctx):
    ctx.step("🪟", "Guardo le finestre aperte")
    if IS_WIN:
        ws = w32.list_windows()
        return "; ".join(f"{w['title']} ({w['app']}{', ridotta' if w['min'] else ''}{', attiva' if w['active'] else ''})"
                         for w in ws) or "Non ci sono finestre aperte."
    if gnome.available():
        ws = gnome.windows()
        here = next((f"Sei nello spazio di lavoro {w['cur']}. " for w in ws if w.get("cur")), "")
        return here + "; ".join(
            f"{w['title']} ({w['app']}{', ridotta' if w['min'] else ''}{', attiva' if w['active'] else ''}{_where(w)})"
            for w in ws) if ws else "Non ci sono finestre aperte."
    if not use_kwin():
        ws = _wm_list()
        return "; ".join(f"{w['title']} ({w['app']})" for w in ws) or "Non ci sono finestre aperte."
    res = run_kwin("var ws = normalWindows(), r = []; for (var i = 0; i < ws.length; i++) r.push(info(ws[i])); out(r);")
    if not res:
        return "Non ci sono finestre aperte."
    return "; ".join(f"{w['title']} ({w['app']}{', ridotta' if w['min'] else ''}{', attiva' if w['active'] else ''})"
                     for w in res)


@tool("place_window", "Sposta una finestra in una zona dello schermo: sinistra, destra, alto, basso, "
      "alto-sinistra, alto-destra, basso-sinistra, basso-destra, centro. Se l'app non è aperta la apre.",
      {"app": {"type": "string", "description": "nome dell'app o parte del titolo, es. firefox, writer"},
       "position": {"type": "string", "enum": list(POSITIONS)}}, ["app", "position"])
def place_window(ctx, app, position):
    if position not in POSITIONS:
        return f"Posizione sconosciuta: {position}"
    if not _ensure_open(ctx, app):
        return f"Non trovo né riesco ad aprire '{app}'."
    ctx.step("🪟", f"Metto {app} a {position}")
    if IS_WIN:
        w = w32.find(app)
        if not w:
            return f"Non trovo la finestra di '{app}'."
        w32.place(w, POSITIONS[position])
        return f"Ho messo “{w['title']}” a {position}."
    if gnome.available():
        w = _gn_find(app)
        if not w or not gnome.place(w["id"], *POSITIONS[position]):
            return f"Non trovo la finestra di '{app}'."
        return f"Ho messo “{w['title']}” a {position}."
    if not use_kwin():
        w = _wm_find(app)
        if not w:
            return f"Non trovo la finestra di '{app}'."
        ax, ay, aw, ah = _wm_workarea()
        fx, fy, fw, fh = POSITIONS[position]
        _wm("-i", "-r", w["id"], "-b", "remove,maximized_vert,maximized_horz,fullscreen")
        _wm("-i", "-r", w["id"], "-e", f"0,{int(ax + aw * fx)},{int(ay + ah * fy)},{int(aw * fw)},{int(ah * fh)}")
        _wm("-i", "-a", w["id"])
        return f"Ho messo “{w['title']}” a {position}."
    r = run_kwin(_place_js(app, position))
    return f"Ho messo “{r['title']}” a {position}." if r and r.get("ok") else f"Non trovo la finestra di '{app}'."


@tool("split_screen", "Affianca due app: una a sinistra e una a destra (le apre se servono).",
      {"left": {"type": "string"}, "right": {"type": "string"}}, ["left", "right"])
def split_screen(ctx, left, right):
    msgs = [place_window(ctx, left, "sinistra"), place_window(ctx, right, "destra")]
    return " ".join(msgs)


@tool("window_action", "Agisce su una finestra: attiva (portala davanti), massimizza, riduci (a icona), "
      "ripristina, schermo_intero, chiudi, porta_qui (nello spazio di lavoro dove sei), sposta_spazio (con space).",
      {"app": {"type": "string"},
       "action": {"type": "string", "enum": ["attiva", "massimizza", "riduci", "ripristina", "schermo_intero", "chiudi",
                                             "porta_qui", "sposta_spazio"]},
       "space": {"type": "integer", "description": "numero dello spazio di lavoro, solo per sposta_spazio"}},
      ["app", "action"])
def window_action(ctx, app, action, space=None):
    q = json.dumps(app)
    if action == "chiudi" and not ctx.confirm(f"Chiudo la finestra di {app}? Se c'è lavoro non salvato potresti perderlo."):
        return "L'utente non ha voluto chiudere la finestra."
    code = {
        "attiva": "w.minimized = false; workspace.activeWindow = w;",
        "massimizza": "w.minimized = false; w.setMaximize(true, true); workspace.activeWindow = w;",
        "riduci": "w.minimized = true;",
        "ripristina": "w.minimized = false; w.setMaximize(false, false); workspace.activeWindow = w;",
        "schermo_intero": "w.minimized = false; w.fullScreen = !w.fullScreen; workspace.activeWindow = w;",
        "chiudi": "w.closeWindow();",
        "porta_qui": "w.desktops = [workspace.currentDesktop]; w.minimized = false; workspace.activeWindow = w;",
        "sposta_spazio": f"w.desktops = [workspace.desktops[{int(space or 1) - 1}]];",
    }.get(action)
    if not code:
        return f"Azione sconosciuta: {action}"
    if action == "sposta_spazio" and not 1 <= int(space or 0) <= 9:
        return "In quale spazio di lavoro? Serve un numero da 1 a 9."
    ctx.step("🪟", f"{action.replace('_', ' ').capitalize()}: {app}")
    if IS_WIN:
        w = w32.find(app)
        if not w:
            return f"Non trovo nessuna finestra di '{app}'."
        if action == "sposta_spazio":
            return "Su Windows non so spostare le finestre tra i desktop."
        w32.action(w, "attiva" if action == "porta_qui" else action)
        return f"Fatto ({action}) su “{w['title']}”."
    if gnome.available():
        w = _gn_find(app)
        if not w:
            return f"Non trovo nessuna finestra di '{app}'."
        if action in ("porta_qui", "sposta_spazio") and "ws" not in w:
            return "Non riesco ancora a usare gli spazi di lavoro: esci da GNOME e rientra, poi riprova."
        name = f"workspace:{int(space)}" if action == "sposta_spazio" else _GN_ACTIONS[action]
        if not gnome.action(w["id"], name):
            return f"Non riesco a farlo con “{w['title']}”."
        return f"Fatto ({action}) su “{w['title']}”."
    if not use_kwin():
        w = _wm_find(app)
        if not w:
            return f"Non trovo nessuna finestra di '{app}'."
        i = w["id"]
        if action == "attiva":
            _wm("-i", "-a", i)
        elif action == "massimizza":
            _wm("-i", "-r", i, "-b", "add,maximized_vert,maximized_horz"); _wm("-i", "-a", i)
        elif action == "riduci":
            if shutil.which("xdotool"):
                subprocess.run(["xdotool", "windowminimize", str(int(i, 16))], capture_output=True, timeout=10)
            else:
                _wm("-i", "-r", i, "-b", "add,hidden")
        elif action == "ripristina":
            _wm("-i", "-r", i, "-b", "remove,maximized_vert,maximized_horz,hidden"); _wm("-i", "-a", i)
        elif action == "schermo_intero":
            _wm("-i", "-r", i, "-b", "toggle,fullscreen")
        elif action == "chiudi":
            _wm("-i", "-c", i)
        elif action == "porta_qui":
            _wm("-i", "-R", i)
        elif action == "sposta_spazio":
            _wm("-i", "-r", i, "-t", str(int(space) - 1))
        return f"Fatto ({action}) su “{w['title']}”."
    r = run_kwin(f"var w = find({q}); if (!w) out({{ok:false}}); else {{ var t = w.caption; {code} out({{ok:true, title:t}}); }}")
    return f"Fatto ({action}) su “{r['title']}”." if r and r.get("ok") else f"Non trovo nessuna finestra di '{app}'."
