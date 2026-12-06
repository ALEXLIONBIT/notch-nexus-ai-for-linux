"""Immagini con Z-Image-Turbo (stable-diffusion.cpp), pensato per GPU piccole (6 GB).

Modelli in ~/.local/share/nexus/image (Linux, scaricati da install.sh) o %LOCALAPPDATA%\\NEXUS\\image (Windows,
scaricati al primo uso con install()):
  z_image_turbo-Q4_0.gguf, qwen3-4b-Q4_K_M.gguf, ae.safetensors, bin/sd-cli
"""
import random
import shutil
import time
from pathlib import Path

from .gpu import ExclusiveGPU
from .osys import IS_WIN, run, pictures_dir
from .config import DATA

IMG_DIR = DATA / "image"
HF = "https://huggingface.co"
MODELS = {
    "ae.safetensors": f"{HF}/Comfy-Org/z_image_turbo/resolve/main/split_files/vae/ae.safetensors",
    "qwen3-4b-Q4_K_M.gguf": f"{HF}/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
    "z_image_turbo-Q4_0.gguf": f"{HF}/leejet/Z-Image-Turbo-GGUF/resolve/main/z_image_turbo-Q4_0.gguf",
}


def _bin():
    for name in (("sd-cli.exe", "sd.exe") if IS_WIN else ("sd-cli", "sd")):
        for p in (IMG_DIR / "bin" / name, *IMG_DIR.glob(f"bin/**/{name}")):
            if p.exists():
                return p
    found = shutil.which("sd-cli") or shutil.which("sd")
    if found:
        return Path(found)
    raise RuntimeError("stable-diffusion.cpp non è installato (manca sd-cli)")


def available():
    try:
        _bin()
    except RuntimeError:
        return False
    return all((IMG_DIR / f).exists() for f in ("z_image_turbo-Q4_0.gguf", "qwen3-4b-Q4_K_M.gguf", "ae.safetensors"))


def install(progress=print):
    """Windows: scarica stable-diffusion.cpp (Vulkan, va su NVIDIA/AMD/Intel) e i modelli (~6,5 GB)."""
    import json
    import urllib.request
    import zipfile
    (IMG_DIR / "bin").mkdir(parents=True, exist_ok=True)

    def get(url, dest, label):
        tmp = dest.with_suffix(dest.suffix + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": "nexus-assistant"})
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
            total, done, last = int(r.headers.get("Content-Length") or 0), 0, 0
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                done += len(b)
                if total and done * 100 // total >= last + 10:
                    last = done * 100 // total
                    progress(f"{label}: {last}%")
        tmp.replace(dest)
    try:
        _bin()
    except RuntimeError:
        rel = json.loads(urllib.request.urlopen(urllib.request.Request(
            "https://api.github.com/repos/leejet/stable-diffusion.cpp/releases/latest",
            headers={"User-Agent": "nexus-assistant"}), timeout=30).read())
        url = next(a["browser_download_url"] for a in rel["assets"] if a["name"].endswith("bin-win-vulkan-x64.zip"))
        z = IMG_DIR / "sd.zip"
        get(url, z, "Programma")
        with zipfile.ZipFile(z) as zf:
            zf.extractall(IMG_DIR / "bin")
        z.unlink()
    for name, url in MODELS.items():
        if not (IMG_DIR / name).exists():
            get(url, IMG_DIR / name, name.split("-")[0].split(".")[0])
    return available()


def output_dir():
    d = pictures_dir() / "NEXUS"
    d.mkdir(parents=True, exist_ok=True)
    return d


def remote(cfg):
    """Dove chiedere le immagini se non le fa questo PC: (indirizzo, chiave, modello, nome) oppure None."""
    if not cfg:
        return None
    mode = cfg.get("image_mode") or "local"
    if mode == "brain":
        p = cfg.get_provider(cfg.get("image_provider")) if hasattr(cfg, "get_provider") else None
        if not p:
            raise RuntimeError("il provider scelto per le immagini non c'è più: sceglilo in Personalizza → Immagini")
        if p.get("kind") == "ollama":
            raise RuntimeError(f"{p.get('name')} è un Ollama: le immagini le fa questo PC (scegli “Su questo PC”)")
        return p.get("base_url", ""), p.get("api_key", ""), cfg.get("image_model") or "", p.get("name", "")
    if mode == "custom":
        return cfg.get("image_url") or "", cfg.get("image_key") or "", cfg.get("image_model") or "", cfg.get("image_url") or ""
    return None


def describe(cfg):
    """Testo breve per il modello: chi crea le immagini (e quanto ci mette, più o meno)."""
    try:
        r = remote(cfg)
    except RuntimeError:
        r = None
    if not r:
        return "Z-Image-Turbo sul PC (circa un minuto)"
    from . import imageapi
    return f"{r[2] or imageapi.default_model(r[0])} via {r[3]} (qualche secondo)"


def dims(cfg, shape):
    """Larghezza e altezza da Personalizza → Immagini (risoluzione = lato lungo) e dalla forma chiesta."""
    try:
        side = max(512, min(2048, int((cfg or {}).get("image_res") or 1024)))
    except (TypeError, ValueError):
        side = 1024
    short = side * 3 // 4 // 16 * 16
    return {"verticale": (short, side), "orizzontale": (side, short)}.get(shape, (side, side))


def edit(path, prompt, strength=0.6, cfg=None, steps=8):
    """Modifica una foto con l'AI e ritorna il percorso della nuova. Con un servizio (Personalizza → Immagini) la foto va a
    lui (Gemini, OpenAI, un server NEXUS…); su questo PC Z-Image parte dalla foto (img2img: strength = quanto cambiare)."""
    src = Path(path)
    r = remote(cfg)
    if r:
        from . import imageapi
        data = src.read_bytes()
        if src.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp") or len(data) > 8 << 20:
            data = _jpeg(src, 2048)
        return imageapi.save(imageapi.edit(r[0], r[1], r[2], prompt, data, strength), output_dir())
    if not available():
        raise RuntimeError("modello di immagini non installato" + ("" if IS_WIN else ": lancia scripts/install.sh"))
    from PIL import Image
    from .config import CACHE
    img = Image.open(src).convert("RGB")
    k = min(1.0, 1024 / max(img.size))
    w, h = (max(256, int(v * k) // 16 * 16) for v in img.size)
    CACHE.mkdir(parents=True, exist_ok=True)
    init = CACHE / f"modifica-{time.strftime('%H%M%S')}.png"
    img.resize((w, h), Image.LANCZOS).save(init)
    out = output_dir() / f"nexus-{time.strftime('%Y%m%d-%H%M%S')}.png"
    try:
        s = max(0.1, min(1.0, float(strength or 0.6)))
    except (TypeError, ValueError):
        s = 0.6
    cmd = [str(_bin()),
           "--diffusion-model", str(IMG_DIR / "z_image_turbo-Q4_0.gguf"),
           "--llm", str(IMG_DIR / "qwen3-4b-Q4_K_M.gguf"),
           "--vae", str(IMG_DIR / "ae.safetensors"),
           "-p", prompt, "-W", str(w), "-H", str(h), "-i", str(init), "--strength", f"{s:.2f}",
           "--steps", str(steps), "--cfg-scale", "1.0", "--seed", str(random.randint(0, 2**31 - 1)),
           "--offload-to-cpu", "--backend", "te=cpu", "-o", str(out)]
    try:
        with ExclusiveGPU():
            res = run(cmd, capture_output=True, text=True, timeout=900, cwd=str(IMG_DIR))
    finally:
        init.unlink(missing_ok=True)
    if res.returncode != 0 or not out.exists():
        raise RuntimeError(f"modifica non riuscita: {(res.stderr or res.stdout)[-400:]}")
    return out


def _jpeg(src, side):
    """La foto come JPEG (HEIC, BMP, foto enormi…), lato lungo massimo `side`."""
    import io
    from PIL import Image
    img = Image.open(src).convert("RGB")
    img.thumbnail((side, side))
    b = io.BytesIO()
    img.save(b, "JPEG", quality=92)
    return b.getvalue()


def generate(prompt, width=1024, height=1024, steps=8, seed=None, cfg=None, upscale=None):
    """Genera un'immagine e ritorna il percorso del file. Con cfg segue la scelta di Personalizza → Immagini."""
    r = remote(cfg)
    if r:
        from . import imageapi
        up = upscale if upscale is not None else (cfg.get("image_upscale") if cfg else None)
        return imageapi.save(imageapi.generate(r[0], r[1], r[2], prompt, width, height, upscale=up), output_dir())
    if not available():
        raise RuntimeError("modello di immagini non installato" + ("" if IS_WIN else ": lancia scripts/install.sh"))
    width, height = (max(256, min(1280, int(v) // 16 * 16)) for v in (width, height))
    out = output_dir() / f"nexus-{time.strftime('%Y%m%d-%H%M%S')}.png"
    cmd = [str(_bin()),
           "--diffusion-model", str(IMG_DIR / "z_image_turbo-Q4_0.gguf"),
           "--llm", str(IMG_DIR / "qwen3-4b-Q4_K_M.gguf"),
           "--vae", str(IMG_DIR / "ae.safetensors"),
           "-p", prompt, "-W", str(width), "-H", str(height),
           "--steps", str(steps), "--cfg-scale", "1.0",
           "--seed", str(seed if seed is not None else random.randint(0, 2**31 - 1)),
           "--offload-to-cpu", "--backend", "te=cpu",
           "-o", str(out)]
    with ExclusiveGPU():
        r = run(cmd, capture_output=True, text=True, timeout=900, cwd=str(IMG_DIR))
    if r.returncode != 0 or not out.exists():
        tail = (r.stderr or r.stdout)[-400:]
        raise RuntimeError(f"generazione non riuscita: {tail}")
    return out
