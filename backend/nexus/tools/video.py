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
      "Il video si crea in sottofondo: avvisa l'utente che ci vuole qualche minuto.",
      {"prompt": {"type": "string", "description": "descrizione in inglese, con 'Sound: ...' alla fine"},
       "seconds": {"type": "number", "description": "durata in secondi (1-60, se l'utente non la dice 5)"},
       "shape": {"type": "string", "enum": ["orizzontale", "verticale", "quadrata"]},
       "start_image": {"type": "string", "description": "percorso di un'immagine da animare (primo fotogramma), se l'utente la vuole"},
       "parts": {"type": "array", "items": {"type": "string"},
                 "description": "per i video lunghi: cosa succede nelle parti dopo la prima (in inglese), in ordine"},
       "title": {"type": "string", "description": "testo da scrivere sul video all'inizio, solo se richiesto"},
       "narration": {"type": "string", "description": "testo letto da una voce narrante, solo se richiesto"}},
      ["prompt"])
def generate_video(ctx, prompt, seconds=5, shape="orizzontale", start_image="", parts=None, title="", narration=""):
    cfg = ctx.cfg
    url, key, model, who = videoapi.remote(cfg)
    try:
        seconds = max(1.0, min(60.0, float(seconds or 5)))
    except (TypeError, ValueError):
        seconds = 5.0
    w, h = videoapi.size(cfg, shape)
    image = None
    if start_image:
        p = Path(start_image).expanduser()
        if not p.is_file():
            return f"L'immagine {start_image} non esiste: dimmi il percorso giusto."
        image = p.read_bytes()
    opts = dict(videoapi.options(cfg), parts=[x for x in (parts or []) if str(x).strip()], title=title, narration=narration)
    ctx.step("🎬", "Mando il video da fare")
    job = videoapi.create(url, key, model, prompt, seconds, w, h, image, **opts)
    vid = job["id"]
    RUNNING[vid] = f"{seconds:g} s"
    threading.Thread(target=_follow, args=(ctx, url, key, vid, seconds), daemon=True).start()
    mins = max(1, round(seconds * (25 if opts["upscale"] == "none" else 35) / 60))
    note = "" if not videoapi.is_openai(url) or seconds in (4, 8, 12) else " (Sora fa solo video da 4, 8 o 12 secondi)"
    return ToolResult(f"Video da {seconds:g} secondi avviato su {who}{note}: ci vogliono circa {mins} minuti. "
                      "Quando è pronto lo apro e te lo dico io: intanto puoi chiedermi altro.")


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
