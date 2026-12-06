"""Video da un servizio con l'API "videos" in stile OpenAI (POST /v1/videos, poi si chiede lo stato e si scarica).

  - Server NEXUS (il PC con LTX-2.5 dietro la API key): video lunghi (clip in catena dall'ultimo fotogramma), audio,
    titolo, dissolvenze, voce narrante, upscaler AI e formato WhatsApp (campi in più rispetto a OpenAI)
  - OpenAI (Sora): solo i campi standard (4, 8 o 12 secondi, 1280x720 o 720x1280)
Le stesse regole stanno nelle app Android (VideoApi.kt), così PC e telefono si comportano uguale.
"""
import json
import re
import time
import urllib.error
import urllib.request
import uuid

# servizio → (nome, indirizzo, modello consigliato)
PRESETS = {
    "nexus": ("Server NEXUS (LTX)", "", "ltx-2.5-uncensored"),
    "openai": ("OpenAI (Sora)", "https://api.openai.com/v1", "sora-2"),
    "custom": ("Altro server compatibile", "", ""),
}
VIDEO_WORDS = re.compile(r"ltx|sora|veo|wan2|wan-|kling|video|hunyuan|mochi|seedance|hailuo|cogvideo", re.I)
# le opzioni in più che capisce solo un server NEXUS (vedi opencode-api-proxy / GUIDA LTX)
EXTRA = ("parts", "seed", "transition", "fade", "title", "speed", "audio", "narration", "voice", "subtitles",
         "upscale", "upscaler", "format", "strength", "src_audio")


def is_openai(url):
    return "api.openai.com" in (url or "")


def default_model(url):
    return "sora-2" if is_openai(url) else "ltx-2.5-uncensored"


def _base(url):
    url = (url or "").strip().rstrip("/")
    if not url:
        raise RuntimeError("manca l'indirizzo del servizio video: sceglilo in Personalizza → Video")
    return url if re.search(r"https?://[^/]+/.+", url) else url + "/v1"


def _req(method, url, key, data=None, headers=None, timeout=60):
    h = {"User-Agent": "nexus-assistant", **(headers or {})}
    if key:
        h["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            body = json.loads(body).get("error", {}).get("message") or body
        except (ValueError, AttributeError):
            pass
        raise RuntimeError(f"HTTP {e.code}: {str(body)[:300]}") from None


def _multipart(fields, files):
    """Corpo multipart/form-data (come vuole OpenAI; un server NEXUS lo capisce uguale)."""
    b = uuid.uuid4().hex
    out = bytearray()
    for k, v in fields.items():
        for one in (v if isinstance(v, list) else [v]):
            out += f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{one}\r\n".encode()
    for k, (name, data, ctype) in files.items():
        out += f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{name}\"\r\nContent-Type: {ctype}\r\n\r\n".encode()
        out += data + b"\r\n"
    out += f"--{b}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={b}"


def _openai_fit(seconds, w, h):
    secs = min((4, 8, 12), key=lambda s: abs(s - seconds))
    return secs, ("720x1280" if h > w else "1280x720")


def create(url, key, model, prompt, seconds=5, width=1024, height=576, image=None, end_image=None, video=None, **opts):
    """Avvia il video e ritorna l'oggetto del lavoro ({"id", "status", ...}). image: byte dell'immagine di partenza,
    end_image: byte dell'ultimo fotogramma, video: byte di un video da ridisegnare (video-to-video, con "strength";
    senza "seconds" lo usa tutto). end_image e video li capisce un server NEXUS con LTX; Sora no."""
    base = _base(url)
    model = (model or "").strip() or default_model(url)
    if is_openai(url):
        secs, size = _openai_fit(float(seconds), width, height)
        fields = {"model": model, "prompt": prompt, "seconds": str(secs), "size": size}
    else:
        fields = {"model": model, "prompt": prompt, "size": f"{width}x{height}"}
        if seconds:
            fields["seconds"] = f"{float(seconds):g}"
        for k in EXTRA:
            v = opts.get(k)
            if v in (None, "", [], False):
                continue
            fields[k] = [str(x) for x in v] if isinstance(v, list) else ("true" if v is True else str(v))
    files = {}
    if image:
        ext, ctype = ("jpg", "image/jpeg") if image[:3] == b"\xff\xd8\xff" else ("png", "image/png")
        files["input_reference"] = (f"start.{ext}", image, ctype)
    if end_image and not is_openai(url):
        ext, ctype = ("jpg", "image/jpeg") if end_image[:3] == b"\xff\xd8\xff" else ("png", "image/png")
        files["end_reference"] = (f"end.{ext}", end_image, ctype)
    if video and not is_openai(url):
        files["video_reference"] = ("source.mp4", video, "video/mp4")
    body, ctype = _multipart(fields, files)
    with _req("POST", base + "/videos", key, body, {"Content-Type": ctype}, timeout=120) as r:
        return json.loads(r.read())


def status(url, key, vid):
    with _req("GET", f"{_base(url)}/videos/{vid}", key, timeout=30) as r:
        return json.loads(r.read())


def cancel(url, key, vid):
    try:
        with _req("DELETE", f"{_base(url)}/videos/{vid}", key, timeout=30) as r:
            r.read()
    except Exception:
        pass


def wait(url, key, vid, on_progress=None, cancelled=lambda: False, timeout=4 * 3600, poll=5):
    """Aspetta la fine (un video da 40 s sul PC con LTX ci mette 10-20 minuti). Ritorna l'oggetto finale."""
    end, last, errors = time.time() + timeout, None, 0
    while time.time() < end:
        if cancelled():
            cancel(url, key, vid)
            raise RuntimeError("video annullato")
        try:
            j = status(url, key, vid)
            errors = 0
        except Exception:
            errors += 1                       # la rete può saltare per un po' (Tailscale, Wi-Fi): riprovo
            if errors > 30:
                raise
            time.sleep(poll * 2)
            continue
        st = j.get("status")
        if st == "completed":
            return j
        if st in ("failed", "cancelled", "expired"):
            raise RuntimeError((j.get("error") or {}).get("message") or f"video {st}")
        now = (j.get("progress"), j.get("step"))
        if on_progress and now != last:
            last = now
            on_progress(int(j.get("progress") or 0), j.get("step") or st or "")
        time.sleep(poll)
    raise RuntimeError("il video ci mette troppo")


def download(url, key, vid, dest):
    """Scarica il video finito in dest (Path) e ritorna dest."""
    tmp = dest.with_suffix(".part")
    with _req("GET", f"{_base(url)}/videos/{vid}/content", key, timeout=600) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.replace(dest)
    return dest


def list_models(url, key):
    """Modelli del servizio che sembrano fare video (per i suggerimenti)."""
    with _req("GET", _base(url) + "/models", key, timeout=20) as r:
        names = [m.get("id", "") for m in json.loads(r.read()).get("data", [])]
    return sorted({n for n in names if VIDEO_WORDS.search(n)})


def remote(cfg):
    """Chi fa i video (Personalizza → Video): (indirizzo, chiave, modello, nome). Errore chiaro se non è scelto."""
    mode = (cfg.get("video_mode") if cfg else "") or "custom"
    if mode == "brain":
        p = cfg.get_provider(cfg.get("video_provider")) if hasattr(cfg, "get_provider") else None
        if not p:
            raise RuntimeError("il provider scelto per i video non c'è più: sceglilo in Personalizza → Video")
        return p.get("base_url", ""), p.get("api_key", ""), cfg.get("video_model") or "", p.get("name", "")
    url = (cfg.get("video_url") if cfg else "") or ""
    if not url:
        raise RuntimeError("nessuno fa i video: scegli il servizio in Personalizza → Video (es. il tuo PC con la API key)")
    return url, cfg.get("video_key") or "", cfg.get("video_model") or "", url.split("//")[-1].split("/")[0]


def options(cfg):
    """Le scelte di Personalizza → Video che valgono per ogni video."""
    return {"upscale": cfg.get("video_upscale") or "none", "upscaler": cfg.get("video_upscaler") or "realesrgan",
            "transition": cfg.get("video_transition") or "cut", "fade": bool(cfg.get("video_fade")),
            "format": cfg.get("video_format") or "mp4"}


def size(cfg, shape):
    """Larghezza e altezza da Personalizza → Video (multipli di 64, come vuole LTX)."""
    w, h = (768, 448) if str(cfg.get("video_res") or "576") == "448" else (1024, 576)
    if shape == "verticale":
        return h, w
    if shape == "quadrata":
        return h, h
    return w, h
