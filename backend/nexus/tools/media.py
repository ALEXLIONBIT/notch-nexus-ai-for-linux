"""Tool: montaggi a ritmo di musica e modifiche di foto, video e audio (ffmpeg sul PC, vedi media.py) e modifica delle
foto con l'AI (stesso servizio di Personalizza → Immagini).

I file arrivano dagli allegati della chat (percorsi scritti nel messaggio) o da percorsi che dice l'utente.
Montaggi e modifiche durano da pochi secondi a un paio di minuti: il cervello aspetta (vede i passi nel notch) e riceve
il percorso del risultato, così può continuare a modificarlo ("ora mettici il titolo").
"""
import time
from pathlib import Path

from . import tool, ToolResult
from .. import media
from ..osys import open_path, pictures_dir, videos_dir

LOOK_ENUM = ["naturale", "vivace", "cinematico", "bianco e nero", "vintage", "caldo", "freddo", "nessuno"]


def _path(p):
    s = str(p or "").strip().strip('"').removeprefix("file://")
    path = Path(s).expanduser()
    if not s or not path.is_file():
        raise ValueError(f"il file {s or '(vuoto)'} non esiste: usa il percorso esatto dell'allegato")
    return path


def _dir(kind):
    d = (pictures_dir() if kind in ("foto", "gif") else videos_dir()) / "NEXUS"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _progress(ctx, icon):
    last = [0.0]

    def say(pct, step):
        if time.time() - last[0] > 2.5 or pct >= 100:
            last[0] = time.time()
            ctx.step(icon, f"{step} ({pct}%)")
    return say


def _opts(**kw):
    return {k: v for k, v in kw.items() if v not in (None, "", [])}


@tool("make_montage", "Monta video e foto A RITMO DI MUSICA: trova i battiti della canzone, sceglie i momenti migliori dei "
      "video e taglia sui battiti, con transizioni ed effetti (come un editor). Usalo per 'montalo', 'fai un video con queste "
      "foto e questa canzone', 'edit', 'reel'. I file sono i percorsi degli allegati.",
      {"files": {"type": "array", "items": {"type": "string"}, "description": "percorsi di video e foto, nell'ordine"},
       "music": {"type": "string", "description": "percorso della canzone (mp3, m4a…); vuoto = suoni originali"},
       "seconds": {"type": "number", "description": "durata in secondi; 0 o vuoto = automatica (quanto il girato, max 60)"},
       "style": {"type": "string", "enum": ["veloce", "normale", "lento"],
                 "description": "veloce = tagli fitti ed energici, lento = cinematico con dissolvenze"},
       "shape": {"type": "string", "enum": ["auto", "verticale", "orizzontale", "quadrata"]},
       "look": {"type": "string", "enum": LOOK_ENUM, "description": "colori"},
       "transition": {"type": "string", "enum": ["auto", "taglio", "dissolvenza", "flash", "zoom", "scorri"]},
       "effects": {"type": "string", "enum": ["auto", "nessuno", "flash", "scossa", "entrambi"],
                   "description": "effetti sui battiti forti"},
       "title": {"type": "string", "description": "scritta grande all'inizio, solo se richiesta"},
       "original_audio": {"type": "number", "description": "volume dei suoni dei video sotto la musica, 0-1 (0 = solo musica)"},
       "music_start": {"type": "number", "description": "secondo della canzone da cui partire; vuoto = il pezzo più carico"}},
      ["files"])
def make_montage(ctx, files, music="", seconds=0, style="normale", shape="auto", look="naturale", transition="auto",
                 effects="auto", title="", original_audio=None, music_start=None):
    try:
        paths = [_path(f) for f in (files if isinstance(files, list) else [files])]
        mpath = _path(music) if music else None
    except ValueError as e:
        return str(e)
    if not media.available():
        return "Manca ffmpeg su questo PC: installalo e riprova."
    ctx.step("🎬", "Preparo il montaggio")
    out = _dir("video") / f"montaggio-{time.strftime('%Y%m%d-%H%M%S')}.mp4"
    opts = _opts(seconds=seconds, style=style, shape=shape, look=look, transition=transition, effects=effects,
                 title=title, original_audio=original_audio, music_start=music_start)
    try:
        res = media.montage([str(p) for p in paths], str(mpath) if mpath else None, out, opts, _progress(ctx, "🎬"))
    except Exception as e:
        return f"Il montaggio non è riuscito: {e}"
    info = media.describe(res)
    ctx.n._chat_add("assistant", f"🎬 Montaggio pronto: {res}")
    open_path(res)
    return ToolResult(f"Montaggio pronto e aperto: {res} ({info}). Per altre modifiche usa edit_media su questo file.")


@tool("edit_media", "Modifica una foto, un video o un audio (tutto insieme in un passo): taglia, velocità/rallentatore, "
      "al contrario, ruota, specchia, formato verticale/quadrato, colori e filtri, luminosità, scritte, musica sotto, "
      "togli l'audio, dissolvenze, stabilizza, boomerang, GIF, estrai l'audio o un fotogramma, comprimi per WhatsApp. "
      "Più video nei file = prima messi in fila. Per cambiare il CONTENUTO di una foto (sfondo, oggetti, stile) usa edit_image.",
      {"files": {"type": "array", "items": {"type": "string"}, "description": "percorso del file (o più video da unire)"},
       "music": {"type": "string", "description": "canzone da mettere sotto (percorso)"},
       "start": {"type": "string", "description": "da dove tenere, secondi o mm:ss"},
       "end": {"type": "string", "description": "fin dove tenere, secondi o mm:ss"},
       "speed": {"type": "number", "description": "0.25-4: 2 = doppia velocità, 0.5 = rallentatore"},
       "reverse": {"type": "boolean"},
       "rotate": {"type": "integer", "enum": [0, 90, 180, 270], "description": "gradi in senso orario"},
       "flip": {"type": "string", "enum": ["orizzontale", "verticale"]},
       "shape": {"type": "string", "enum": ["originale", "verticale", "orizzontale", "quadrata"]},
       "fit": {"type": "string", "enum": ["riempi", "sfocato", "intero"],
               "description": "come entrare nel formato: taglia i bordi, sfondo sfocato o bande nere"},
       "look": {"type": "string", "enum": LOOK_ENUM},
       "brightness": {"type": "number", "description": "-100…100"},
       "contrast": {"type": "number", "description": "-100…100"},
       "saturation": {"type": "number", "description": "-100…100 (-100 = bianco e nero)"},
       "blur": {"type": "boolean", "description": "sfoca tutto"},
       "text": {"type": "string", "description": "scritta da mettere"},
       "text_position": {"type": "string", "enum": ["alto", "centro", "basso"]},
       "text_start": {"type": "number"}, "text_end": {"type": "number"},
       "music_volume": {"type": "number", "description": "0-2"},
       "original_volume": {"type": "number", "description": "volume dei suoni originali 0-2 (0 = muto)"},
       "mute": {"type": "boolean", "description": "togli l'audio"},
       "fade": {"type": "boolean", "description": "dissolvenza all'inizio e alla fine"},
       "stabilize": {"type": "boolean"}, "boomerang": {"type": "boolean"},
       "loop": {"type": "integer", "description": "quante volte ripetere"},
       "resize": {"type": "integer", "description": "lato lungo in pixel"},
       "whatsapp": {"type": "boolean", "description": "comprimi per mandarlo su WhatsApp"},
       "frame_at": {"type": "number", "description": "con output foto: secondo del video da cui prendere la foto"},
       "output": {"type": "string", "enum": ["video", "foto", "gif", "audio"], "description": "vuoto = come il file"}},
      ["files"])
def edit_media(ctx, files, music="", output="", **kw):
    try:
        paths = [_path(f) for f in (files if isinstance(files, list) else [files])]
        mpath = _path(music) if music else None
    except ValueError as e:
        return str(e)
    if not media.available():
        return "Manca ffmpeg su questo PC: installalo e riprova."
    ctx.step("✂️", "Modifico")
    try:
        kinds = {media.probe(p)["kind"] for p in paths}
        kind = output or ("foto" if kinds == {"image"} else "audio" if kinds == {"audio"} else "video")
        res = media.edit([str(p) for p in paths], _dir(kind) / f"modifica-{time.strftime('%Y%m%d-%H%M%S')}",
                         _opts(output=output, **kw), _progress(ctx, "✂️"), music=str(mpath) if mpath else None)
    except Exception as e:
        return f"La modifica non è riuscita: {e}"
    still = res.suffix.lower() in (".jpg", ".png")
    info = "GIF" if res.suffix.lower() == ".gif" else media.describe(res)
    ctx.n._chat_add("assistant", f"✂️ Fatto: {res}")
    if still:
        ctx.image(str(res))
    open_path(res)
    return ToolResult(f"Fatto e aperto: {res} ({info}).", image=str(res) if still else None)


@tool("edit_image", "Cambia il CONTENUTO di una foto con l'AI (servizio di Personalizza → Immagini): togli o aggiungi "
      "oggetti, cambia lo sfondo, il vestito, l'ora del giorno, lo stile (cartone, pittura…). Prompt IN INGLESE che dice "
      "cosa cambiare e cosa tenere uguale. Per tagli, luce, filtri e scritte usa edit_media.",
      {"file": {"type": "string", "description": "percorso della foto"},
       "prompt": {"type": "string",
                  "description": "la modifica, in inglese (es. 'replace the background with a beach at sunset, keep the person unchanged')"},
       "strength": {"type": "number", "description": "solo per Z-Image sul PC: quanto cambiare, 0.3 poco - 0.9 tanto (default 0.6)"}},
      ["file", "prompt"])
def edit_image(ctx, file, prompt, strength=0.6):
    from .. import imagegen
    try:
        path = _path(file)
    except ValueError as e:
        return str(e)
    ctx.step("🎨", "Modifico la foto con l'AI")
    try:
        res = imagegen.edit(path, prompt, strength=strength, cfg=ctx.cfg)
    except Exception as e:
        return f"La modifica della foto non è riuscita: {e}"
    ctx.image(str(res))
    ctx.n._chat_add("assistant", f"🎨 Foto modificata: {res}")
    open_path(res)
    return ToolResult(f"Foto modificata e aperta: {res}.", image=str(res))
