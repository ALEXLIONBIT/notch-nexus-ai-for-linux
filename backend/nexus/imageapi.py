"""Immagini da un servizio online o da un altro server, al posto di Z-Image-Turbo sul PC.

Tre modi di chiederle, scelti dall'indirizzo:
  - Google (generativelanguage.googleapis.com): API di Gemini, generateContent con risposta IMAGE
  - OpenRouter: chat/completions con modalities ["image", "text"]
  - tutti gli altri (OpenAI, xAI, Together, NEXUS su un altro PC, LocalAI, sd-server…): /v1/images/generations
Le stesse regole stanno nelle app Android (Images.kt), così PC, telefono e orologio si comportano uguale.
"""
import base64
import json
import re
import time
import urllib.error
import urllib.request

# servizio → (nome, indirizzo, modello consigliato)
PRESETS = {
    "openai": ("OpenAI", "https://api.openai.com/v1", "gpt-image-1"),
    "gemini": ("Google (Nano Banana)", "https://generativelanguage.googleapis.com/v1beta", "gemini-2.5-flash-image"),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1", "google/gemini-2.5-flash-image"),
    "xai": ("xAI (Grok)", "https://api.x.ai/v1", "grok-imagine-image-2.0"),
    "together": ("Together (FLUX)", "https://api.together.xyz/v1", "black-forest-labs/FLUX.1-schnell"),
    "custom": ("Altro server compatibile OpenAI", "", ""),
}
# chi non sa fare immagini (meglio dirlo subito che mostrare un errore HTTP)
NO_IMAGES = {"api.anthropic.com": "Claude", "api.groq.com": "Groq"}
IMAGE_WORDS = re.compile(r"image|imagen|dall-?e|flux|stable|sdxl|diffusion|z-image|kolors|recraft|ideogram|seedream|qwen-image", re.I)


def default_model(url):
    u = (url or "").lower()
    for _, base, model in PRESETS.values():
        if base and base.split("/")[2] in u:
            return model
    return "z-image-turbo"            # NEXUS su un altro PC o un server locale


def unsupported(url):
    for host, name in NO_IMAGES.items():
        if host in (url or ""):
            return f"{name} non crea immagini: scegli un altro provider in Personalizza → Immagini"
    return ""


def _post(url, body, headers, timeout=420):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "nexus-assistant", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from None


def _get_bytes(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "nexus-assistant"}), timeout=120) as r:
        return r.read()


def _data_url(s):
    return base64.b64decode(s.split(",", 1)[1]) if s.startswith("data:") else _get_bytes(s)


def _size(model, w, h):
    m = (model or "").lower()
    if w == h:
        return "1024x1024"
    tall = h > w
    if m.startswith("gpt-image"):
        return "1024x1536" if tall else "1536x1024"
    if m.startswith("dall-e-3"):
        return "1024x1792" if tall else "1792x1024"
    return f"{w}x{h}"


def _has_path(url):
    return bool(re.search(r"https?://[^/]+/.+", url))


def generate(url, key, model, prompt, w=1024, h=1024, upscale=None):
    """Ritorna i byte dell'immagine (PNG, JPEG o WebP). upscale ("1080p", "1440p", "4k"): upscaler AI di un server NEXUS
    (gli altri servizi non lo conoscono: se lo rifiutano si riprova senza)."""
    url = (url or "").strip().rstrip("/")
    if not url:
        raise RuntimeError("manca l'indirizzo del servizio immagini")
    if msg := unsupported(url):
        raise RuntimeError(msg)
    model = (model or "").strip() or default_model(url)
    auth = {"Authorization": f"Bearer {key}"} if key else {}

    if "generativelanguage.googleapis.com" in url:                     # Gemini: generateContent
        base = re.sub(r"/openai$", "", url)
        if not re.search(r"/v1(beta)?$", base):
            base += "/v1beta"
        aspect = "1:1" if w == h else ("3:4" if h > w else "4:3")
        r = _post(f"{base}/models/{model.removeprefix('models/')}:generateContent", {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["IMAGE", "TEXT"], "imageConfig": {"aspectRatio": aspect}},
        }, {"x-goog-api-key": key} if key else {})
        for c in r.get("candidates", []):
            for p in (c.get("content") or {}).get("parts", []):
                d = p.get("inlineData") or p.get("inline_data")
                if d and d.get("data"):
                    return base64.b64decode(d["data"])
        raise RuntimeError("Gemini non ha mandato un'immagine: " + json.dumps(r)[:200])

    if "openrouter.ai" in url:                                          # OpenRouter: chat con immagini
        r = _post(f"{url}/chat/completions", {"model": model, "modalities": ["image", "text"],
                                              "messages": [{"role": "user", "content": prompt}]}, auth)
        msg = (r.get("choices") or [{}])[0].get("message") or {}
        for im in msg.get("images") or []:
            u = (im.get("image_url") or {}).get("url") or ""
            if u:
                return _data_url(u)
        raise RuntimeError("OpenRouter non ha mandato un'immagine (il modello sa farle?): " + (msg.get("content") or "")[:150])

    # API in stile OpenAI
    path = url + ("/images/generations" if _has_path(url) else "/v1/images/generations")
    body = {"model": model, "prompt": prompt, "n": 1, "size": _size(model, w, h)}
    if not model.lower().startswith("gpt-image"):
        body["response_format"] = "b64_json"
    if upscale and upscale != "none" and "api.openai.com" not in url:
        body["upscale"] = upscale
    try:
        r = _post(path, body, auth)
    except RuntimeError as e:                    # alcuni servizi non accettano size, response_format o upscale: riprovo senza
        if "HTTP 400" not in str(e) and "HTTP 422" not in str(e):
            raise
        for k in ("size", "response_format", "upscale"):
            body.pop(k, None)
        r = _post(path, body, auth)
    d = (r.get("data") or [{}])[0]
    if d.get("b64_json"):
        return base64.b64decode(d["b64_json"])
    if d.get("url"):
        return _data_url(d["url"])
    raise RuntimeError("il servizio non ha mandato un'immagine: " + json.dumps(r)[:200])


def _mime(data):
    return "image/jpeg" if data[:3] == b"\xff\xd8\xff" else "image/webp" if data[8:12] == b"WEBP" else "image/png"


def _multipart(fields, files):
    """Corpo multipart/form-data: fields {nome: testo}, files [(nome, nomefile, byte, tipo)]."""
    import uuid
    b = uuid.uuid4().hex
    out = bytearray()
    for k, v in fields.items():
        out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for k, fn, data, ctype in files:
        out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{fn}"\r\nContent-Type: {ctype}\r\n\r\n'.encode()
        out += data + b"\r\n"
    out += f"--{b}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={b}"


def edit(url, key, model, prompt, image, strength=None):
    """Modifica una foto (byte) con un prompt: Gemini e OpenRouter ricevono la foto nella domanda, gli altri
    /v1/images/edits (OpenAI gpt-image, xAI, un server NEXUS con Z-Image…). Ritorna i byte della nuova immagine."""
    url = (url or "").strip().rstrip("/")
    if not url:
        raise RuntimeError("manca l'indirizzo del servizio immagini")
    if msg := unsupported(url):
        raise RuntimeError(msg)
    model = (model or "").strip() or default_model(url)
    auth = {"Authorization": f"Bearer {key}"} if key else {}
    mime = _mime(image)
    b64 = base64.b64encode(image).decode()
    if "generativelanguage.googleapis.com" in url:
        base = re.sub(r"/openai$", "", url)
        if not re.search(r"/v1(beta)?$", base):
            base += "/v1beta"
        r = _post(f"{base}/models/{model.removeprefix('models/')}:generateContent", {
            "contents": [{"parts": [{"inline_data": {"mime_type": mime, "data": b64}}, {"text": prompt}]}],
            "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
        }, {"x-goog-api-key": key} if key else {})
        for c in r.get("candidates", []):
            for p in (c.get("content") or {}).get("parts", []):
                d = p.get("inlineData") or p.get("inline_data")
                if d and d.get("data"):
                    return base64.b64decode(d["data"])
        raise RuntimeError("Gemini non ha mandato un'immagine: " + json.dumps(r)[:200])
    if "openrouter.ai" in url:
        r = _post(f"{url}/chat/completions", {"model": model, "modalities": ["image", "text"], "messages": [{
            "role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                                        {"type": "text", "text": prompt}]}]}, auth)
        msg = (r.get("choices") or [{}])[0].get("message") or {}
        for im in msg.get("images") or []:
            u = (im.get("image_url") or {}).get("url") or ""
            if u:
                return _data_url(u)
        raise RuntimeError("OpenRouter non ha mandato un'immagine (il modello sa modificarle?): " + (msg.get("content") or "")[:150])
    path = url + ("/images/edits" if _has_path(url) else "/v1/images/edits")
    fields = {"model": model, "prompt": prompt, "n": "1"}
    if not model.lower().startswith("gpt-image"):
        fields["response_format"] = "b64_json"
    if strength is not None and "api.openai.com" not in url:
        fields["strength"] = str(strength)
    ext = {"image/jpeg": "jpg", "image/webp": "webp"}.get(mime, "png")
    body, ctype = _multipart(fields, [("image", f"foto.{ext}", image, mime)])
    req = urllib.request.Request(path, data=body, method="POST",
                                 headers={"Content-Type": ctype, "User-Agent": "nexus-assistant", **auth})
    try:
        with urllib.request.urlopen(req, timeout=420) as resp:
            r = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from None
    d = (r.get("data") or [{}])[0]
    if d.get("b64_json"):
        return base64.b64decode(d["b64_json"])
    if d.get("url"):
        return _data_url(d["url"])
    raise RuntimeError("il servizio non ha mandato un'immagine: " + json.dumps(r)[:200])


def list_models(url, key):
    """Modelli del servizio che sembrano fare immagini (per i suggerimenti)."""
    url = (url or "").strip().rstrip("/")
    if "generativelanguage.googleapis.com" in url:
        base = re.sub(r"/openai$", "", url)
        req = urllib.request.Request(f"{base}/models?pageSize=200", headers={"x-goog-api-key": key or ""})
        with urllib.request.urlopen(req, timeout=20) as r:
            names = [m["name"].removeprefix("models/") for m in json.loads(r.read()).get("models", [])]
    else:
        path = url + ("/models" if _has_path(url) else "/v1/models")
        req = urllib.request.Request(path, headers={"User-Agent": "nexus-assistant",
                                                    **({"Authorization": f"Bearer {key}"} if key else {})})
        with urllib.request.urlopen(req, timeout=20) as r:
            names = [m.get("id", "") for m in json.loads(r.read()).get("data", [])]
    return sorted({n for n in names if IMAGE_WORDS.search(n)})


def save(data, out_dir):
    ext = ".jpg" if data[:3] == b"\xff\xd8\xff" else ".webp" if data[8:12] == b"WEBP" else ".png"
    out = out_dir / f"nexus-{time.strftime('%Y%m%d-%H%M%S')}{ext}"
    out.write_bytes(data)
    return out
