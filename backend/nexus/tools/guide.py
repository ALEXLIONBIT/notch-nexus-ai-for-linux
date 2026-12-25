"""Sullo schermo: NEXUS indica dove cliccare (segni che spariscono da soli), disegna, scrive e attacca note (restano
finché non le togli). Niente blocca i clic tranne la × delle note. Disegna l'estensione di GNOME
(gnome/nexus-notch@nexus/guide.js)."""
import math

from . import tool
from .. import gnome
from ..osys import IS_WIN

SHAPES = ("cerchio", "riquadro", "freccia")
DRAWINGS = ("cerchio", "riquadro", "linea", "freccia", "cuore", "stella", "spunta", "croce", "faccina", "percorso")
COLORS = ("giallo", "rosso", "verde", "blu", "bianco", "nero", "rosa")
ONLY_GNOME = "Per disegnare sullo schermo serve GNOME con l'estensione «NEXUS notch» attiva."


def _clamp(v, default=500.0):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1000.0, v)) if math.isfinite(v) else default


def _ring(radius, cx=0.0, cy=0.0, start=0.0, end=2 * math.pi, steps=48):
    return [[round(cx + radius * math.cos(start + (end - start) * i / steps), 2),
             round(cy + radius * math.sin(start + (end - start) * i / steps), 2)] for i in range(steps + 1)]


def _figure(shape, r):
    """I tratti di una figura attorno a (0, 0), in millesimi dell'ALTEZZA dello schermo (così non si schiaccia)."""
    if shape == "cerchio":
        return [_ring(r)]
    if shape == "riquadro":
        return [[[-r, -r], [r, -r], [r, r], [-r, r], [-r, -r]]]
    if shape == "cuore":
        pts = []
        for i in range(65):
            t = 2 * math.pi * i / 64
            x = 16 * math.sin(t) ** 3
            y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
            pts.append([round(x * r / 16, 2), round(-y * r / 16, 2)])
        return [pts]
    if shape == "stella":
        return [[[round((r if i % 2 == 0 else r * .42) * math.sin(math.pi * i / 5), 2),
                  round(-(r if i % 2 == 0 else r * .42) * math.cos(math.pi * i / 5), 2)] for i in range(11)]]
    if shape == "spunta":
        return [[[-r, 0], [-r * .35, r * .65], [r, -r * .7]]]
    if shape == "croce":
        return [[[-r, -r], [r, r]], [[r, -r], [-r, r]]]
    if shape == "faccina":
        return [_ring(r), _ring(r * .08, -r * .35, -r * .3), _ring(r * .08, r * .35, -r * .3),
                _ring(r * .55, 0, r * .1, .2 * math.pi, .8 * math.pi, 16)]
    return []


def drawing(shape, x=500, y=500, size=200, x2=None, y2=None, points=""):
    """Il disegno da mandare all'estensione, o None se mancano i punti."""
    if shape in ("linea", "freccia"):
        a = [_clamp(x, 350), _clamp(y)]
        b = [_clamp(x2, min(1000.0, a[0] + _clamp(size, 200))), _clamp(y2, a[1])]
        return {"kind": "path", "strokes": [[a, b]], "arrow": shape == "freccia"}
    if shape == "riquadro" and x2 is not None and y2 is not None:
        a, b = [_clamp(x), _clamp(y)], [_clamp(x2), _clamp(y2)]
        return {"kind": "path", "strokes": [[a, [b[0], a[1]], b, [a[0], b[1]], a]]}
    if shape == "percorso":
        pts = []
        for pair in str(points).replace(";", " ").split():
            xy = pair.strip("()[]").split(",")
            if len(xy) == 2:
                pts.append([_clamp(xy[0]), _clamp(xy[1])])
        return {"kind": "path", "strokes": [pts[:400]]} if len(pts) > 1 else None
    strokes = _figure(shape, max(10.0, _clamp(size, 200)) / 2)
    return {"kind": "path", "strokes": strokes, "center": [_clamp(x), _clamp(y)]} if strokes else None


def _draw(ctx, item, step):
    ctx.step("✏️", step)
    ctx.n.bus.emit("draw", items=[item])


def _from_element(ident):
    """Posizione 0-1000 di un elemento di ui_elements: finestra (da GNOME) + posizione dentro la finestra."""
    from . import uia
    e = uia.element(ident)
    w = uia.active_window()
    if not e or not e.get("box") or not w or "sw" not in w:
        return None
    x, y, width, height = e["box"]
    return ((w["x"] + x + width / 2) / w["sw"] * 1000, (w["y"] + y + height / 2) / w["sh"] * 1000,
            width / w["sw"] * 1000, height / w["sh"] * 1000)


if not IS_WIN:
    @tool("show_on_screen", "Indica un punto sullo schermo disegnandoci sopra (senza cliccare). Usalo quando l'utente "
          "chiede DOVE o COME si fa una cosa, invece di farla. Dai il numero id di ui_elements, oppure x,y (0-1000) "
          "presi da look_screen.",
          {"id": {"type": "integer"}, "x": {"type": "number"}, "y": {"type": "number"},
           "label": {"type": "string", "description": "nota breve, es. 'clicca qui'"},
           "shape": {"type": "string", "enum": list(SHAPES)}})
    def show_on_screen(ctx, id=None, x=None, y=None, label="", shape="cerchio"):
        if not gnome.available():
            return "La guida a schermo funziona solo su GNOME con l'estensione «NEXUS notch»: spiega a parole dov'è."
        size = None
        if id is not None:
            found = _from_element(id)
            if found is None:
                return "Non so dove sia quell'elemento: usa look_screen e dammi x,y."
            x, y, *size = found
        if x is None or y is None:
            return "Serve id oppure x e y."
        item = {"x": max(0, min(1000, float(x))), "y": max(0, min(1000, float(y))), "label": str(label)[:60],
                "shape": shape if shape in SHAPES else "cerchio"}
        if size:
            item["w"], item["h"] = size
        ctx.step("✏️", label or "Ti indico il punto")
        ctx.n.bus.emit("highlight", items=[item])
        return "Indicato sullo schermo."


    @tool("draw_on_screen", "Disegna sopra lo schermo (per creare un'immagine come file usa invece generate_image). "
          "Coordinate 0-1000: x,y è il centro della figura (o l'inizio di linea e freccia, che finiscono in x2,y2). "
          "Con shape=percorso dai points, es. '100,100 200,150 300,120'. Il disegno resta finché non lo togli.",
          {"shape": {"type": "string", "enum": list(DRAWINGS)}, "x": {"type": "number"}, "y": {"type": "number"},
           "size": {"type": "number", "description": "grandezza 0-1000, di solito 200"},
           "x2": {"type": "number"}, "y2": {"type": "number"}, "points": {"type": "string"},
           "color": {"type": "string", "enum": list(COLORS)}}, ["shape"])
    def draw_on_screen(ctx, shape, x=500, y=500, size=200, x2=None, y2=None, points="", color="giallo"):
        if not gnome.available():
            return ONLY_GNOME
        item = drawing(shape, x, y, size, x2, y2, points)
        if item is None:
            return f"Non so disegnare '{shape}': scegli tra {', '.join(DRAWINGS)} (per percorso servono almeno due punti)."
        item["color"] = color if color in COLORS else "giallo"
        _draw(ctx, item, f"Disegno: {shape}")
        return "Disegnato sullo schermo."


    @tool("write_on_screen", "Scrive un testo grande sopra lo schermo (non dentro un programma: per quello usa type_text). "
          "Resta finché non lo togli.",
          {"text": {"type": "string"}, "x": {"type": "number", "description": "0-1000, centro della scritta"},
           "y": {"type": "number"}, "color": {"type": "string", "enum": list(COLORS)}}, ["text"])
    def write_on_screen(ctx, text, x=500, y=500, color="giallo"):
        if not gnome.available():
            return ONLY_GNOME
        text = str(text).strip()[:200]
        if not text:
            return "Cosa devo scrivere?"
        _draw(ctx, {"kind": "text", "text": text, "x": _clamp(x), "y": _clamp(y),
                    "color": color if color in COLORS else "giallo"}, "Scrivo sullo schermo")
        return "Scritto sullo schermo."


    @tool("note_on_screen", "Attacca sullo schermo una nota (un post-it) che resta finché l'utente non la chiude.",
          {"text": {"type": "string"}, "x": {"type": "number"}, "y": {"type": "number"}}, ["text"])
    def note_on_screen(ctx, text, x=None, y=None):
        if not gnome.available():
            return ONLY_GNOME
        text = str(text).strip()[:400]
        if not text:
            return "Cosa scrivo nella nota?"
        item = {"kind": "note", "text": text}
        if x is not None and y is not None:
            item["x"], item["y"] = _clamp(x), _clamp(y)
        _draw(ctx, item, "Attacco una nota")
        return "Nota attaccata sullo schermo: si chiude con la ×."


    @tool("clear_drawings", "Toglie disegni, scritte, note e segni dallo schermo.")
    def clear_drawings(ctx):
        ctx.n.bus.emit("highlight", items=[])
        ctx.n.bus.emit("draw", items=[], clear=True)
        return "Tolti."
