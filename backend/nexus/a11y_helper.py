#!/usr/bin/python3
"""Legge e aziona l'interfaccia delle app con l'accessibilità di Linux (AT-SPI), senza screenshot.

Gira con il Python DI SISTEMA (che ha PyGObject e Atspi), come processo a parte: nexus/tools/uia.py gli manda
una richiesta JSON per riga e legge una risposta JSON per riga. Se si blocca o cade, NEXUS lo riavvia.
L'idea (elementi numerati al posto di coordinate) è la stessa di Freefall (MIT, github.com/walidboulanouar/freefall);
il codice è scritto per NEXUS.
"""
import json
import sys
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi  # noqa: E402

MAX_NODES, MAX_DEPTH, BUDGET = 3000, 40, 3.0
PRESS = ("click", "press", "activate", "toggle", "jump", "open", "select", "clickancestor", "expand or contract")
OWN_APPS = ("gnome-shell", "nexus-ui", "mutter-x11-frames")

# ruolo AT-SPI -> nome breve; solo quello che si può usare o che dice dove sei
CONTROLS = {
    "push button": "button", "button": "button", "toggle button": "toggle", "check box": "checkbox",
    "radio button": "radio", "switch": "switch", "menu item": "menuitem", "check menu item": "menuitem",
    "radio menu item": "menuitem", "menu": "menu", "link": "link", "entry": "entry", "password text": "password",
    "combo box": "combo", "list item": "item", "tree item": "item", "table cell": "cell", "page tab": "tab",
    "slider": "slider", "spin button": "number", "icon": "icon", "text": "text",
}
TEXTS = {"heading": "heading", "label": "label", "static": "label", "alert": "alert", "notification": "alert"}

_objects = {}       # id dell'ultimo elenco -> oggetto


def states(node):
    try:
        return set(s.value_nick for s in node.get_state_set().get_states())
    except Exception:
        return set()


def clip(text, n=80):
    text = " ".join(str(text or "").replace("￼", " ").split())
    return text if len(text) <= n else text[:n - 1] + "…"


def content(node):
    """Il testo scritto in un campo."""
    try:
        iface = node.get_text_iface()
        if iface is None:
            return ""
        return clip(Atspi.Text.get_text(node, 0, min(Atspi.Text.get_character_count(node), 200)), 120)
    except Exception:
        return ""


def children(node):
    try:
        n = min(node.get_child_count(), 300)
    except Exception:
        return
    for i in range(n):
        try:
            child = node.get_child_at_index(i)
        except Exception:
            continue
        if child is not None:
            yield child


def windows():
    desktop = Atspi.get_desktop(0)
    for app in children(desktop):
        name = app.get_name() or ""
        for win in children(app):
            yield name, app, win


def pick_window(hint):
    """La finestra da leggere: quella indicata (titolo e app dal gestore finestre) o quella attiva."""
    found = [(a, w) for a, app, w in windows() if "showing" in states(w) or "visible" in states(w)]
    if hint and hint.get("title"):
        same = [(a, w) for a, w in found if (w.get_name() or "") == hint["title"]]
        if same:
            return same[0]
        key = (hint.get("app") or "").lower().split(".")[-1]
        same = [(a, w) for a, w in found if key and (key in a.lower() or a.lower() in key)]
        if same:
            return next(((a, w) for a, w in same if "active" in states(w)), same[0])
    for a, w in found:
        if a not in OWN_APPS and "active" in states(w):
            return a, w
    return None


def label_of(node, role):
    name = node.get_name() or ""
    if not name:
        try:
            for rel in node.get_relation_set() or []:
                if rel.get_relation_type() == Atspi.RelationType.LABELLED_BY and rel.get_n_targets():
                    name = rel.get_target(0).get_name() or ""
        except Exception:
            pass
    if not name:
        name = node.get_description() or ""
    if not name and role in ("button", "toggle", "link", "menuitem", "item", "tab", "cell"):
        # il nome sta nell'etichetta dentro al pulsante
        parts = []
        for child in children(node):
            text = child.get_name() or content(child)
            if text:
                parts.append(text)
            if len(parts) >= 3:
                break
        name = " ".join(parts)
    return clip(name)


def box(node):
    try:
        r = node.get_component_iface() and Atspi.Component.get_extents(node, Atspi.CoordType.WINDOW)
        return [r.x, r.y, r.width, r.height] if r and r.width > 0 else None
    except Exception:
        return None


def tree(hint=None, limit=70, query=""):
    _objects.clear()
    picked = pick_window(hint)
    if picked is None:
        return {"ok": False, "error": "non trovo una finestra che esponga i suoi elementi"}
    app, window = picked
    try:
        window.clear_cache()
    except Exception:
        pass
    elements, texts, seen = [], 0, 0
    query = query.lower().strip()
    end = time.monotonic() + BUDGET
    more = False

    def walk(node, depth):
        nonlocal texts, seen, more
        if seen >= MAX_NODES or depth > MAX_DEPTH or time.monotonic() > end:
            more = True
            return
        seen += 1
        try:
            raw = node.get_role_name()
        except Exception:
            return
        st = states(node)
        if depth and "visible" not in st and raw not in ("menu bar", "panel", "filler", "unknown"):
            return                                              # nascosto: niente di quello che c'è dentro
        role = CONTROLS.get(raw) or TEXTS.get(raw)
        if role and "showing" in st:
            if role == "text" and "editable" in st:
                role = "entry"
            name = label_of(node, role)
            value = content(node) if role in ("entry", "combo", "number", "text") else ""
            keep = bool(name or value or role in ("entry", "password", "checkbox", "switch", "slider"))
            if raw in TEXTS or role == "text":
                keep = bool(name or value) and texts < 12
                texts += keep
            if keep and query and query not in f"{name} {value} {role}".lower():
                keep = False
            if keep:
                if len(elements) >= limit:
                    more = True
                    return
                item = {"id": len(elements) + 1, "role": role, "name": name}
                if value and value != name:
                    item["value"] = value
                flags = [f for f, on in (("attivo", "focused" in st), ("selezionato", bool(st & {"checked", "selected"})),
                                         ("disabilitato", "sensitive" not in st and raw not in TEXTS)) if on]
                if flags:
                    item["flags"] = flags
                b = box(node)
                if b:
                    item["box"] = b
                elements.append(item)
                _objects[item["id"]] = node
                if role in ("button", "link", "menuitem", "tab"):
                    return                                      # dentro c'è solo la sua etichetta
        for child in children(node):
            walk(child, depth + 1)

    walk(window, 0)
    return {"ok": True, "app": app, "title": clip(window.get_name(), 100), "elements": elements, "truncated": more}


def act(ident, action="press", text=""):
    node = _objects.get(ident)
    if node is None:
        return {"ok": False, "error": "elemento non più valido: rileggi l'elenco"}
    if "defunct" in states(node):
        return {"ok": False, "error": "quell'elemento è sparito: rileggi l'elenco"}
    if action == "press":
        iface = node.get_action_iface()
        if iface is not None:
            names = [(Atspi.Action.get_action_name(node, i) or "").lower()
                     for i in range(Atspi.Action.get_n_actions(node))]
            for wanted in PRESS:
                for i, name in enumerate(names):
                    if name == wanted or name.split(".")[-1] == wanted:
                        return {"ok": bool(Atspi.Action.do_action(node, i)), "action": name}
        return {"ok": False, "error": "non ha un'azione da premere", "box": box(node)}
    focused = False
    try:
        focused = bool(Atspi.Component.grab_focus(node))
    except Exception:
        pass
    if action == "focus":
        return {"ok": focused, "box": box(node)}
    if action == "set_text":
        try:
            if node.get_editable_text_iface() is not None and Atspi.EditableText.set_text_contents(node, text):
                time.sleep(0.05)
                if content(node) == clip(text, 120):            # alcune app dicono sì e non scrivono
                    return {"ok": True, "focused": focused}
        except Exception:
            pass
        return {"ok": False, "error": "non accetta testo diretto", "focused": focused, "box": box(node)}
    return {"ok": False, "error": f"azione sconosciuta: {action}"}


def main():
    Atspi.set_timeout(800, 2000)                                # un'app bloccata non blocca NEXUS
    for line in sys.stdin:
        try:
            req = json.loads(line)
            if req.get("cmd") == "tree":
                out = tree(req.get("window"), int(req.get("limit", 70)), req.get("query", ""))
            elif req.get("cmd") == "act":
                out = act(int(req["id"]), req.get("action", "press"), req.get("text", ""))
            else:
                out = {"ok": False, "error": "comando sconosciuto"}
        except Exception as e:
            out = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        out["seq"] = req.get("seq") if isinstance(req, dict) else None
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
