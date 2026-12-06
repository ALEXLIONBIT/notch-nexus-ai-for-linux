"""Tool: creare video (con il servizio scelto in Personalizza → Video, es. il PC con LTX dietro la API key).

Un video lungo ci mette minuti (40 s ≈ 10-20 minuti): parte in sottofondo, NEXUS risponde subito e quando il video
è pronto lo scarica in Video/NEXUS, lo apre, lo scrive in chat e lo dice a voce.
"""
import threading
import time
from pathlib import Path

from . import tool, ToolResult
from .. import videoapi
from ..osys import open_path, videos_dir

RUNNING = {}            # id del lavoro → descrizione (per non perdere il conto dei video in corso)


def _out_dir():
    d = videos_dir() / "NEXUS"
    d.mkdir(parents=True, exist_ok=True)
    return d


@tool("generate_video", "Crea un video con audio da una descrizione (servizio scelto in Personalizza → Video). "
      "Prompt IN INGLESE e descrittivo: soggetto, azione, ambiente, luce, movimento di camera, e alla fine 'Sound: ...' con i suoni. "
      "Video lunghi (fino a 60 s) si fanno da soli unendo più parti: metti i secondi che chiede l'utente. "
      "Il video si crea in sottofondo: avvisa l'utente che ci vuole qualche minuto. "
      "Con 'video' MODIFICA CON L'AI un video esistente (LTX lo ridisegna seguendone movimento e inquadrature: "
      "\"trasformalo in un cartone\", \"mettici la neve\", \"fallo sott'acqua\"); il prompt descrive tutto il video "
      "risultante ('The same ... but ...'). Per tagli, velocità, colori e scritte usa invece edit_media. "
      "Mai per cambiare la faccia o l'identità di persone reali.",
      {"prompt": {"type": "string", "description": "descrizione in inglese, con 'Sound: ...' alla fine"},
       "seconds": {"type": "number", "description": "durata in secondi (1-60, se l'utente non la dice 5); con 'video': "
                   "quanto del video usare, vuoto = tutto (max 60)"},
       "video": {"type": "string", "description": "percorso di un video da modificare con l'AI (video-to-video), se l'utente lo vuole"},
       "strength": {"type": "number", "description": "con 'video': quanto cambiare, 0.8 ritocchi e dettagli, 0.87 cambia "
                    "oggetti e stile (predefinito), 0.93 reinventa tutto seguendo solo il movimento"},
       "keep_audio": {"type": "boolean", "description": "con 'video': tieni l'audio originale (predefinito sì); "
                      "false = suoni nuovi fatti dall'AI"},
       "shape": {"type": "string", "enum": ["orizzontale", "verticale", "quadrata"]},
       "start_image": {"type": "string", "description": "percorso di un'immagine da animare (primo fotogramma), se l'utente la vuole"},
       "end_image": {"type": "string", "description": "percorso dell'immagine su cui il video deve FINIRE (ultimo fotogramma), "
                     "se l'utente la vuole; si può usare insieme a start_image"},
       "parts": {"type": "array", "items": {"type": "string"},
                 "description": "per i video lunghi: cosa succede nelle parti dopo la prima (in inglese), in ordine"},
       "title": {"type": "string", "description": "testo da scrivere sul video all'inizio, solo se richiesto"},
       "narration": {"type": "string", "description": "testo letto da una voce narrante, solo se richiesto"}},
      ["prompt"])
def generate_video(ctx, prompt, seconds=None, shape="orizzontale", start_image="", parts=None, title="", narration="",
                   end_image="", video="", strength=None, keep_audio=True):
    cfg = ctx.cfg
    url, key, model, who = videoapi.remote(cfg)
    try:
        seconds = max(1.0, min(60.0, float(seconds))) if seconds else (None if video else 5.0)
    except (TypeError, ValueError):
        seconds = None if video else 5.0
    src = None
    if video:
        if videoapi.is_openai(url):
            return "Sora non sa modificare un video: serve il tuo PC con LTX in Personalizza → Video."
        try:
            src, src_secs = _source(Path(video).expanduser(), seconds)
        except Exception as e:
            return f"Non riesco a preparare il video da modificare: {e}"
        seconds = seconds or src_secs
    w, h = videoapi.size(cfg, shape)
    image = end = None
    for which, path in (("start", start_image), ("end", end_image)):
        if not path:
            continue
        p = Path(path).expanduser()
        if not p.is_file():
            return f"L'immagine {path} non esiste: dimmi il percorso giusto."
        data = p.read_bytes()
        if p.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            from ..imagegen import _jpeg
            data = _jpeg(p, 2048)
        if which == "start":
            image = data
        else:
            end = data
    if end and videoapi.is_openai(url):
        return "Sora non sa finire su un'immagine scelta: usa il PC con LTX in Personalizza → Video, oppure solo start_image."
    opts = dict(videoapi.options(cfg), parts=[x for x in (parts or []) if str(x).strip()], title=title, narration=narration)
    if src:
        try:
            opts["strength"] = round(max(0.3, min(0.95, float(strength or 0.87))), 2)
        except (TypeError, ValueError):
            opts["strength"] = 0.87
        opts["src_audio"] = "keep" if keep_audio not in (False, "false", 0) else "new"
        opts["transition"] = "cut"
    ctx.step("🎬", "Mando il video da modificare" if src else "Mando il video da fare")
    job = videoapi.create(url, key, model, prompt, None if src and not seconds else seconds, w, h, image, end, video=src, **opts)
    vid = job["id"]
    RUNNING[vid] = f"{seconds:g} s"
    threading.Thread(target=_follow, args=(ctx, url, key, vid, seconds), daemon=True).start()
    mins = max(1, round(seconds * (25 if opts["upscale"] == "none" else 35) / 60))
    note = "" if not videoapi.is_openai(url) or seconds in (4, 8, 12) else " (Sora fa solo video da 4, 8 o 12 secondi)"
    if src:
        msg = f"Modifica con l'AI di {seconds:g} secondi di video avviata su {who}: ci vogliono circa {mins} minuti. "
    else:
        msg = f"Video da {seconds:g} secondi avviato su {who}{note}: ci vogliono circa {mins} minuti. "
    return ToolResult(msg + "Quando è pronto lo apro e te lo dico io: intanto puoi chiedermi altro.")

def _source(path, seconds=None):
    """Il video da modificare, pronto da spedire: al massimo 60 s (o i secondi chiesti) e lato lungo 1280 (LTX lavora
    comunque a ~1024): così anche un video 4K del telefono parte in pochi secondi. Ritorna (byte, durata)."""
    from .. import media
    if not path.is_file():
        raise ValueError(f"il video {path} non esiste")
    info = media.probe(path)
    if info.get("kind") != "video" and not info.get("w"):
        raise ValueError(f"{path.name} non è un video")
    secs = min(60.0, seconds or info.get("duration") or 60.0)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "src.mp4"
        r = media._run(["-y", "-i", str(path), "-t", f"{secs:.3f}", "-vf",
                        "scale='if(gt(iw,ih),min(1280,trunc(iw/2)*2),-2)':'if(gt(iw,ih),-2,min(1280,trunc(ih/2)*2))'",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "160k", str(out)], timeout=600)
        if not out.is_file() or out.stat().st_size == 0:
            raise RuntimeError(str(r)[-300:] if r else "ffmpeg non ha fatto il file")
        return out.read_bytes(), round(secs, 2)


def _follow(ctx, url, key, vid, seconds):
    n = ctx.n
    task = ctx.task
    last = [0.0]

    def progress(pct, step):
        if time.time() - last[0] > 20:            # un passo nel notch ogni tanto, non a ogni controllo
            last[0] = time.time()
            n.bus.emit("log", text=f"🎬 Video {pct}% · {step}")

    try:
        videoapi.wait(url, key, vid, progress, cancelled=lambda: task is not None and task.cancelled)
        dest = _out_dir() / f"nexus-{time.strftime('%Y%m%d-%H%M%S')}.mp4"
        videoapi.download(url, key, vid, dest)
        n._chat_add("assistant", f"🎬 Video pronto ({seconds:g} s): {dest}")
        open_path(dest)
        n.say(None, "Il video è pronto, l'ho aperto.")
    except Exception as e:
        n._chat_add("assistant", f"🎬 Il video non è riuscito: {e}")
        n.say(None, "Il video non è riuscito.")
    finally:
        RUNNING.pop(vid, None)
