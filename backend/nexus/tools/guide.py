"""Guida a schermo: NEXUS cerchia o indica dove cliccare, senza farlo. I segni non si possono cliccare e
spariscono da soli. Li disegna l'estensione di GNOME (gnome/nexus-notch@nexus/guide.js)."""
from . import tool
from .. import gnome
from ..osys import IS_WIN

SHAPES = ("cerchio", "riquadro", "freccia")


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


    @tool("clear_drawings", "Toglie i segni disegnati sullo schermo.")
    def clear_drawings(ctx):
        ctx.n.bus.emit("highlight", items=[])
        return "Tolti."
