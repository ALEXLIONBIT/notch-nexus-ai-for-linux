"""Sullo schermo: NEXUS indica dove cliccare (segni che spariscono da soli), disegna, scrive e attacca note (restano
finché non le togli). Niente blocca i clic tranne la × delle note. Disegna l'estensione di GNOME
(gnome/nexus-notch@nexus/guide.js)."""
import math

from . import tool
from .pictures import PICTURES, picture
from .. import gnome
from ..osys import IS_WIN

SHAPES = ("cerchio", "riquadro", "freccia")
DRAWINGS = ("cerchio", "riquadro", "linea", "freccia", "cuore", "stella", "spunta", "croce", "faccina", "percorso")
COLORS = ("giallo", "rosso", "verde", "blu", "bianco", "nero", "rosa")
ONLY_GNOME = "Non posso disegnare sullo schermo: serve GNOME con l'estensione «NEXUS notch» attiva."
OLD_EXTENSION = ("Non posso ancora disegnare: GNOME sta usando la versione vecchia dell'estensione di NEXUS. "
                 "Esci dalla sessione (Esci, non solo blocca lo schermo) e rientra.")


def _cannot_draw():
    """Perché adesso non si può disegnare, o "" se si può."""
    if not gnome.available():
        return ONLY_GNOME
    return "" if gnome.can_draw() else OLD_EXTENSION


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
    ctx.n.bus.emit("draw", items=item if isinstance(item, list) else [item])


def _figure_size(size):
    """Una figura con i particolari (un pupazzo di neve) sotto un certo formato non si capisce."""
    return max(350.0, min(900.0, _clamp(size, 450)))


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
        why = _cannot_draw()
        if why:
            return why + " Intanto spiega a parole dov'è."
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
          "Se la cosa chiesta non è tra le shape (es. una bicicletta, un cane) usa draw_picture: NON arrangiarti con "
          "linea o percorso. Coordinate 0-1000: x,y è il centro (o l'inizio di linea e freccia, che finiscono in x2,y2). "
          "Il disegno resta finché non lo togli.",
          {"shape": {"type": "string", "enum": list(DRAWINGS) + list(PICTURES)},
           "x": {"type": "number"}, "y": {"type": "number"},
           "size": {"type": "number", "description": "grandezza 0-1000; lascia vuoto per quella giusta"},
           "x2": {"type": "number"}, "y2": {"type": "number"}, "points": {"type": "string"},
           "color": {"type": "string", "enum": list(COLORS)}}, ["shape"])
    def draw_on_screen(ctx, shape, x=500, y=500, size=None, x2=None, y2=None, points="", color=""):
        why = _cannot_draw()
        if why:
            return why
        color = color if color in COLORS else ""
        name = str(shape).strip().lower().replace(" ", "_")
        if name in PICTURES:                                 # figure pronte, nei loro colori
            item = picture(PICTURES[name], _clamp(x), _clamp(y), _figure_size(size), color or None)
        else:
            item = drawing(shape, x, y, _clamp(size, 200), x2, y2, points)
            if item is None:
                return (f"Non so disegnare '{shape}' con draw_on_screen: usa draw_picture con un SVG "
                        "(per percorso servono almeno due punti).")
            item["color"] = color or "giallo"
        _draw(ctx, item, f"Disegno: {name.replace('_', ' ')}")
        return "Disegnato sullo schermo."


    @tool("draw_picture", "Disegna sopra lo schermo QUALSIASI cosa (animali, oggetti, persone, scene) a partire da un "
          "SVG che scrivi tu: riquadro 100x100, solo contorni, con circle, ellipse, rect, line, polygon e path "
          "(comandi M L Q C Z). Dai a ogni elemento stroke = white, black, red, green, blue, yellow o pink. Usa almeno "
          "6-15 elementi perché si riconosca. Es: <circle cx='30' cy='70' r='18' stroke='white'/>"
          "<path d='M30 70 L50 40 L70 70' stroke='red'/>",
          {"subject": {"type": "string", "description": "cosa rappresenta"},
           "svg": {"type": "string", "description": "gli elementi SVG"},
           "x": {"type": "number"}, "y": {"type": "number"}, "size": {"type": "number"}}, ["subject", "svg"])
    def draw_picture(ctx, subject, svg, x=500, y=500, size=None):
        why = _cannot_draw()
        if why:
            return why
        items = picture(svg, _clamp(x), _clamp(y), _figure_size(size))
        if not items:
            return "Non sono riuscito a leggere il disegno: riscrivi l'SVG con circle, rect, line, polygon o path."
        _draw(ctx, items, f"Disegno: {str(subject)[:40]}")
        return "Disegnato sullo schermo."


    @tool("write_on_screen", "Scrive un testo grande sopra lo schermo (non dentro un programma: per quello usa type_text). "
          "Resta finché non lo togli.",
          {"text": {"type": "string"}, "x": {"type": "number", "description": "0-1000, centro della scritta"},
           "y": {"type": "number"}, "color": {"type": "string", "enum": list(COLORS)}}, ["text"])
    def write_on_screen(ctx, text, x=500, y=500, color="giallo"):
        why = _cannot_draw()
        if why:
            return why
        text = str(text).strip()[:200]
        if not text:
            return "Cosa devo scrivere?"
        _draw(ctx, {"kind": "text", "text": text, "x": _clamp(x), "y": _clamp(y),
                    "color": color if color in COLORS else "giallo"}, "Scrivo sullo schermo")
        return "Scritto sullo schermo."


    @tool("note_on_screen", "Attacca sullo schermo una nota (un post-it) che resta finché l'utente non la chiude.",
          {"text": {"type": "string"}, "x": {"type": "number"}, "y": {"type": "number"}}, ["text"])
    def note_on_screen(ctx, text, x=None, y=None):
        why = _cannot_draw()
        if why:
            return why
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
