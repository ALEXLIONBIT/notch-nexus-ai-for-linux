"""Figure da disegnare sullo schermo: un SVG semplice (scritto dal modello o già pronto qui) diventa i tratti che
l'estensione di GNOME sa tracciare. Solo contorni, nei colori di guide.COLORS."""
import math
import re

# figure pronte (riquadro 100x100): le più chieste vengono bene anche con un modello piccolo
PICTURES = {
    "pupazzo_di_neve": """
        <circle cx="50" cy="78" r="21" stroke="white"/><circle cx="50" cy="45" r="15" stroke="white"/>
        <circle cx="50" cy="20" r="11" stroke="white"/>
        <path d="M37 11 L63 11 M42 11 L42 0 L58 0 L58 11" stroke="black"/>
        <circle cx="46" cy="17" r="1.2" stroke="black"/><circle cx="54" cy="17" r="1.2" stroke="black"/>
        <polygon points="50,20 62,23 50,24" stroke="red"/><path d="M44 26 Q50 30 56 26" stroke="black"/>
        <path d="M36 42 L16 30 M22 34 L19 26 M64 42 L84 30 M78 34 L81 26" stroke="yellow"/>
        <path d="M38 31 Q50 37 62 31 M58 34 L64 48" stroke="red"/>
        <circle cx="50" cy="40" r="1.6" stroke="black"/><circle cx="50" cy="48" r="1.6" stroke="black"/>
        <circle cx="50" cy="70" r="1.8" stroke="black"/><circle cx="50" cy="81" r="1.8" stroke="black"/>""",
    "albero_di_natale": """
        <polygon points="50,12 30,38 42,38 22,62 38,62 12,88 88,88 62,62 78,62 58,38 70,38" stroke="green"/>
        <rect x="44" y="88" width="12" height="11" stroke="yellow"/>
        <polygon points="50,0 53,8 61,8 55,13 57,21 50,16 43,21 45,13 39,8 47,8" stroke="yellow"/>
        <circle cx="46" cy="33" r="2.5" stroke="red"/><circle cx="58" cy="54" r="2.5" stroke="red"/>
        <circle cx="34" cy="76" r="2.5" stroke="red"/><circle cx="68" cy="80" r="2.5" stroke="red"/>
        <circle cx="42" cy="55" r="2.5" stroke="blue"/><circle cx="52" cy="73" r="2.5" stroke="blue"/>""",
    "casa": """
        <rect x="20" y="45" width="60" height="50" stroke="white"/><polygon points="12,46 50,10 88,46" stroke="red"/>
        <rect x="43" y="68" width="15" height="27" stroke="yellow"/><circle cx="54" cy="82" r="1.2" stroke="yellow"/>
        <path d="M26 54 h13 v13 h-13 z M32.5 54 v13 M26 60.5 h13 M61 54 h13 v13 h-13 z M67.5 54 v13 M61 60.5 h13"
              stroke="blue"/>
        <path d="M66 25 V14 H74 V32" stroke="red"/><path d="M2 95 H98" stroke="green"/>""",
    "albero": """
        <path d="M44 95 L45 60 M56 95 L55 60 M45 70 L36 60 M55 68 L64 58" stroke="yellow"/>
        <path d="M30 62 C10 62 8 38 26 34 C22 12 46 4 54 16 C70 4 90 20 76 34 C94 40 88 66 68 60 C60 72 40 70 30 62 Z"
              stroke="green"/>
        <path d="M20 95 H80" stroke="green"/>""",
    "sole": """
        <circle cx="50" cy="50" r="22" stroke="yellow"/>
        <path d="M50 3 V20 M50 80 V97 M3 50 H20 M80 50 H97 M17 17 L29 29 M71 71 L83 83 M83 17 L71 29 M29 71 L17 83"
              stroke="yellow"/>
        <circle cx="42" cy="44" r="2" stroke="yellow"/><circle cx="58" cy="44" r="2" stroke="yellow"/>
        <path d="M39 57 Q50 67 61 57" stroke="yellow"/>""",
    "fiore": """
        <circle cx="50" cy="35" r="9" stroke="yellow"/><circle cx="50" cy="15" r="11" stroke="pink"/>
        <circle cx="69" cy="29" r="11" stroke="pink"/><circle cx="62" cy="51" r="11" stroke="pink"/>
        <circle cx="38" cy="51" r="11" stroke="pink"/><circle cx="31" cy="29" r="11" stroke="pink"/>
        <path d="M50 62 V98 M50 85 C62 70 76 74 76 76 C72 88 60 90 50 85 M50 92 C40 78 26 80 24 83 C30 94 42 96 50 92"
              stroke="green"/>""",
    "gatto": """
        <path d="M22 45 L20 12 L40 27 Q50 24 60 27 L80 12 L78 45 Q86 72 50 80 Q14 72 22 45 Z" stroke="white"/>
        <circle cx="37" cy="48" r="4.5" stroke="green"/><circle cx="63" cy="48" r="4.5" stroke="green"/>
        <polygon points="46,59 54,59 50,64" stroke="pink"/><path d="M50 64 Q46 72 40 68 M50 64 Q54 72 60 68" stroke="white"/>
        <path d="M34 61 L8 57 M34 66 L9 70 M66 61 L92 57 M66 66 L91 70" stroke="white"/>""",
    "cane": """
        <path d="M24 34 C24 8 76 8 76 34 L76 60 C76 90 24 90 24 60 Z" stroke="white"/>
        <path d="M27 24 C6 20 2 52 12 64 C22 70 28 50 27 36 M73 24 C94 20 98 52 88 64 C78 70 72 50 73 36" stroke="yellow"/>
        <circle cx="38" cy="42" r="4" stroke="blue"/><circle cx="62" cy="42" r="4" stroke="blue"/>
        <ellipse cx="50" cy="59" rx="8" ry="5.5" stroke="black"/>
        <path d="M50 64.5 V71 M38 70 Q44 76 50 71 Q56 76 62 70" stroke="white"/>
        <path d="M45 74 V80 C45 88 55 88 55 80 V74" stroke="pink"/>""",
    "bicicletta": """
        <circle cx="24" cy="66" r="20" stroke="white"/><circle cx="76" cy="66" r="20" stroke="white"/>
        <path d="M24 66 L40 38 H66 L48 66 Z M40 38 L48 66 M66 38 L76 66" stroke="red"/>
        <path d="M40 38 L37 28 M30 28 H44" stroke="yellow"/><path d="M66 38 L62 24 H72" stroke="blue"/>
        <circle cx="48" cy="66" r="5" stroke="yellow"/><path d="M43 74 H53 M48 66 V74" stroke="yellow"/>""",
    "pesce": """
        <path d="M14 50 C28 22 64 22 80 50 C64 78 28 78 14 50 Z M80 50 L96 32 L96 68 Z" stroke="blue"/>
        <circle cx="30" cy="45" r="4" stroke="white"/><path d="M42 36 Q52 50 42 64" stroke="blue"/>
        <path d="M14 55 Q19 57 24 54" stroke="white"/><circle cx="6" cy="34" r="3" stroke="white"/>
        <circle cx="10" cy="20" r="4" stroke="white"/>""",
    "babbo_natale": """
        <path d="M28 34 C32 10 62 2 78 20 L86 34 M28 34 H72" stroke="red"/><circle cx="88" cy="39" r="6" stroke="white"/>
        <rect x="25" y="34" width="50" height="9" stroke="white"/>
        <circle cx="41" cy="50" r="2.5" stroke="blue"/><circle cx="59" cy="50" r="2.5" stroke="blue"/>
        <circle cx="50" cy="58" r="5" stroke="pink"/>
        <path d="M50 65 C44 60 34 62 32 68 C38 72 46 70 50 65 C56 60 66 62 68 68 C62 72 54 70 50 65" stroke="white"/>
        <path d="M27 43 C16 66 26 74 30 78 C32 90 44 90 50 98 C56 90 68 90 70 78 C74 74 84 66 73 43" stroke="white"/>
        <path d="M43 74 Q50 80 57 74" stroke="red"/>""",
    "luna": """<path d="M62 8 C30 8 10 30 10 52 C10 76 32 94 62 92 C44 84 34 70 34 50 C34 30 44 16 62 8 Z" stroke="yellow"/>
        <path d="M76 22 v14 M69 29 h14 M84 58 v10 M79 63 h10 M58 42 v8 M54 46 h8" stroke="white"/>""",
    "nuvola": """<path d="M26 72 C6 72 6 46 25 45 C22 22 52 14 60 34 C72 22 92 34 84 48 C100 52 96 72 78 72 Z"
        stroke="white"/><path d="M32 80 l-5 12 M50 80 l-5 12 M68 80 l-5 12" stroke="blue"/>""",
    "macchina": """
        <path d="M6 70 V54 L22 50 L34 32 H66 L80 50 L94 55 V70 H82 M62 70 H38 M18 70 H6" stroke="red"/>
        <path d="M36 37 H48 V50 H27 Z M53 37 H64 L74 50 H53 Z" stroke="blue"/>
        <circle cx="28" cy="72" r="10" stroke="white"/><circle cx="72" cy="72" r="10" stroke="white"/>
        <circle cx="28" cy="72" r="3" stroke="white"/><circle cx="72" cy="72" r="3" stroke="white"/>""",
    "regalo": """
        <rect x="18" y="45" width="64" height="50" stroke="red"/><rect x="12" y="32" width="76" height="13" stroke="red"/>
        <path d="M45 32 V95 M55 32 V95" stroke="yellow"/>
        <path d="M50 32 C30 4 14 24 50 32 C86 24 70 4 50 32" stroke="yellow"/>""",
}

# colori che l'estensione sa fare
_RGB = {"giallo": (255, 210, 64), "rosso": (255, 75, 75), "verde": (75, 215, 115), "blu": (65, 140, 255),
        "bianco": (255, 255, 255), "nero": (15, 15, 15), "rosa": (255, 115, 190)}
_NAMES = {"white": "bianco", "black": "nero", "red": "rosso", "green": "verde", "blue": "blu", "yellow": "giallo",
          "pink": "rosa", "gold": "giallo", "orange": "rosso", "brown": "giallo", "purple": "rosa", "magenta": "rosa",
          "cyan": "blu", "gray": "bianco", "grey": "bianco", **{c: c for c in _RGB}}
_NUMBER = r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def _color(element, inherited):
    """Il colore del contorno (o del riempimento, se il contorno non c'è) portato a quello più vicino che esiste."""
    style = dict(p.split(":", 1) for p in element.get("style", "").split(";") if ":" in p)
    for key in ("stroke", "fill"):
        value = (style.get(key) or element.get(key) or "").strip().lower()
        if value in _NAMES:
            return _NAMES[value]
        m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", value)
        if m:
            h = m.group(1) if len(m.group(1)) == 6 else "".join(c * 2 for c in m.group(1))
            rgb = [int(h[i:i + 2], 16) for i in (0, 2, 4)]
            return min(_RGB, key=lambda n: sum((a - b) ** 2 for a, b in zip(_RGB[n], rgb)))
    return inherited


def _numbers(text):
    return [float(n) for n in re.findall(_NUMBER, text or "")]


def _ellipse(cx, cy, rx, ry, steps=40):
    return [(cx + rx * math.cos(2 * math.pi * i / steps), cy + ry * math.sin(2 * math.pi * i / steps))
            for i in range(steps + 1)]


def _bezier(points, steps=14):
    """Curva di Bézier (2° o 3° grado) campionata, senza il punto di partenza."""
    out = []
    for i in range(1, steps + 1):
        t, level = i / steps, points
        while len(level) > 1:
            level = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1]) for a, b in zip(level, level[1:])]
        out.append(level[0])
    return out


def _path(d):
    """I tratti di un attributo d="…". Gli archi (A) diventano un segmento fino al punto d'arrivo."""
    tokens = re.findall(rf"[MmLlHhVvCcSsQqTtAaZz]|{_NUMBER}", d or "")
    sizes = {"m": 2, "l": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4, "t": 2, "a": 7, "z": 0}
    strokes, stroke, pos, start, control, cmd, i = [], [], (0.0, 0.0), (0.0, 0.0), None, "", 0
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd, i = tokens[i], i + 1
            if cmd in "Zz":
                if stroke:
                    stroke.append(start)
                    strokes.append(stroke)
                stroke, pos, control = [], start, None
                continue
        low = cmd.lower()
        n = sizes.get(low, 0)
        args = tokens[i:i + n]
        if not n or len(args) < n or any(a.isalpha() for a in args):
            break
        i += n
        v = [float(a) for a in args]
        ox, oy = pos if cmd.islower() else (0.0, 0.0)
        pts = [(v[k] + ox, v[k + 1] + oy) for k in range(0, len(v) - 1, 2)]
        if low == "m":
            if len(stroke) > 1:
                strokes.append(stroke)
            pos = start = pts[0]
            stroke, control = [pos], None
            cmd = "l" if cmd == "m" else "L"            # le coppie dopo la prima sono linee
            continue
        if not stroke:
            stroke = [pos]
        mirror = (2 * pos[0] - control[0], 2 * pos[1] - control[1]) if control else pos
        control = None
        if low == "l":
            stroke.append(pts[0])
        elif low == "h":
            stroke.append((v[0] + ox, pos[1]))
        elif low == "v":
            stroke.append((pos[0], v[0] + oy))
        elif low in "cs":
            c1, c2, end = pts if low == "c" else (mirror, *pts)
            stroke += _bezier([pos, c1, c2, end])
            control = c2
        elif low in "qt":
            c1, end = pts if low == "q" else (mirror, pts[0])
            stroke += _bezier([pos, c1, end])
            control = c1
        elif low == "a":
            stroke.append((v[5] + ox, v[6] + oy))
        pos = stroke[-1]
    if len(stroke) > 1:
        strokes.append(stroke)
    return strokes


def _shape(tag, e):
    def get(name):
        return (_numbers(e.get(name)) or [0.0])[0]
    if tag == "circle":
        return [_ellipse(get("cx"), get("cy"), get("r"), get("r"))] if get("r") > 0 else []
    if tag == "ellipse":
        return [_ellipse(get("cx"), get("cy"), get("rx"), get("ry"))] if get("rx") > 0 and get("ry") > 0 else []
    if tag == "line":
        return [[(get("x1"), get("y1")), (get("x2"), get("y2"))]]
    if tag == "rect":
        x, y, w, h = get("x"), get("y"), get("width"), get("height")
        return [[(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]] if w > 0 and h > 0 else []
    if tag in ("polyline", "polygon"):
        n = _numbers(e.get("points"))
        pts = list(zip(n[::2], n[1::2]))
        return [pts + pts[:1] if tag == "polygon" else pts] if len(pts) > 1 else []
    if tag == "path":
        return _path(e.get("d"))
    return []


_TAG = re.compile(r"<\s*(/?)\s*([a-zA-Z]+)((?:\"[^\"]*\"|'[^']*'|[^<>\"'])*?)(/?)\s*>")
_ATTR = re.compile(r"([a-zA-Z_][\w:-]*)\s*=\s*(\"([^\"]*)\"|'([^']*)')")


def _attributes(text):
    """Gli attributi di un elemento. Un modello piccolo a volte ripete x1 o y1 dove voleva x2 o y2: si aggiusta."""
    out = {}
    for name, _, double, single in _ATTR.findall(text):
        name = name.lower()
        if name in ("x1", "y1") and name in out:
            name = name[0] + "2"
        out[name] = double or single
    return out


def _parse(svg):
    """[(colore o None, tratto)] di un SVG semplice, anche senza <svg> attorno e con qualche errore: ogni elemento
    si legge da solo, quello rotto si salta e gli altri restano."""
    svg = str(svg)
    if len(svg) > 12000:
        return []
    svg = re.sub(r"<!--.*?-->|<(defs|clippath|mask|marker|pattern|text)\b.*?</\1\s*>", " ", svg, flags=re.I | re.S)
    out, groups = [], [None]          # i colori ereditati dai <g> (e da <svg>) aperti
    for closing, tag, text, empty in _TAG.findall(svg):
        tag = tag.lower()
        if tag in ("g", "svg"):
            if closing:
                if len(groups) > 1:
                    groups.pop()
            elif not empty:
                groups.append(_color(_attributes(text), groups[-1]))
        elif not closing:
            e = _attributes(text)
            color = _color(e, groups[-1])
            out += [(color, stroke) for stroke in _shape(tag, e)]
    return out[:150]


def picture(svg, x=500, y=500, size=450, color=None):
    """Gli elementi da mandare all'estensione: la figura centrata in (x, y), alta o larga `size` millesimi di schermo.
    Con `color` tutta di quel colore. Lista vuota se l'SVG non ha niente da disegnare."""
    strokes = _parse(svg)
    points = [p for _, s in strokes for p in s if math.isfinite(p[0]) and math.isfinite(p[1])]
    if not points:
        return []
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    mid_x, mid_y = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    scale = size / (max(max(xs) - min(xs), max(ys) - min(ys)) or 1)
    if all(own in ("nero", None) for own, _ in strokes):     # tutto nero (la scelta pigra): sullo schermo si vede poco
        color = color or "giallo"
    items = []
    for own, stroke in strokes:
        tint = color or own or "giallo"
        pts = [[round((px - mid_x) * scale, 1), round((py - mid_y) * scale, 1)] for px, py in stroke
               if math.isfinite(px) and math.isfinite(py)]
        if len(pts) < 2:
            continue
        if not items or items[-1]["color"] != tint:       # l'ordine conta: si accorpano solo tratti vicini
            items.append({"kind": "path", "center": [x, y], "color": tint, "strokes": []})
        items[-1]["strokes"].append(pts)
    return items
