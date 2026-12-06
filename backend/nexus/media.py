"""Foto, video e musica con ffmpeg: montaggi a ritmo di musica e modifiche (tagli, velocità, formato, filtri, testo, musica).

Lo usa NEXUS sul PC (tool make_montage ed edit_media) e lo usa il telefono, che manda i file al PC (gateway di NEXUS
o proxy con la API key, stesse strade):
    GET    /nexus/media                         → {"ok": true, "ffmpeg": true}: qui si possono fare montaggi
    POST   /nexus/media/upload?name=clip.mp4    corpo = il file                 → {"ok": true, "file": "<codice>"}
    POST   /nexus/media  {"kind": "montage"|"edit", "files": [codici], "music": codice, "opts": {...}} → {"ok", "job"}
    GET    /nexus/media/<id>                    → {"ok", "job": {"status": queued|running|done|error, "progress", "step"…}}
    GET    /nexus/media/<id>/content            → il risultato (mp4, jpg, png, gif, m4a)
    DELETE /nexus/media/<id>
Usa solo numpy e la libreria standard (il proxy del PC lo importa così com'è). ffmpeg: quello di sistema o imageio-ffmpeg.
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

import numpy as np

VERSION = 1
IS_WIN = sys.platform == "win32"
_NOWIN = {"creationflags": 0x08000000} if IS_WIN else {}

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".heic", ".heif", ".tif", ".tiff", ".avif"}
AUD_EXT = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus", ".wma", ".amr", ".oga"}
VID_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".3gp", ".m4v", ".wmv", ".mts", ".ts", ".gif"}

SHAPES = {"verticale": (1080, 1920), "orizzontale": (1920, 1080), "quadrata": (1080, 1080)}
FPS = 30
SR, HOP, NFFT = 22050, 512, 1024            # analisi della musica: ~23 ms per passo

LOOKS = {
    "naturale": "eq=contrast=1.04:saturation=1.08",
    "vivace": "eq=contrast=1.08:saturation=1.35:gamma=1.02",
    "cinematico": "eq=contrast=1.1:saturation=0.88,colorbalance=rs=-0.04:bs=0.06:rh=0.06:bh=-0.04,vignette=PI/5",
    "bianco e nero": "hue=s=0,eq=contrast=1.15",
    "vintage": "curves=preset=vintage,noise=alls=7:allf=t,vignette=PI/4",
    "caldo": "colorbalance=rs=0.08:gs=0.02:bs=-0.08:rm=0.05:bm=-0.05,eq=saturation=1.1",
    "freddo": "colorbalance=rs=-0.06:bs=0.08:rm=-0.04:bm=0.05",
    "nessuno": "",
}
LOOK_ALIASES = {"bn": "bianco e nero", "b/n": "bianco e nero", "bianconero": "bianco e nero", "black and white": "bianco e nero",
                "bw": "bianco e nero", "grigio": "bianco e nero", "cinema": "cinematico", "film": "cinematico",
                "cinematic": "cinematico", "retro": "vintage", "rétro": "vintage", "anni 80": "vintage", "vivid": "vivace",
                "colorato": "vivace", "saturo": "vivace", "warm": "caldo", "cold": "freddo", "natural": "naturale",
                "normale": "naturale", "none": "nessuno", "originale": "nessuno"}
XFADE = {"dissolvenza": "fade", "zoom": "zoomin", "scorri": "slideleft", "flash": "fadewhite", "nero": "fadeblack",
         "cerchio": "circleopen", "sfoca": "hblur"}


# ---------------------------------------------------------------------------------------------------- ffmpeg
_FF = None
_FILTERS = None


def ffmpeg():
    """Il programma ffmpeg: quello di sistema o quello dentro NEXUS (imageio-ffmpeg)."""
    global _FF
    if _FF and os.path.exists(_FF):
        return _FF
    p = shutil.which("ffmpeg")
    if not p:
        try:
            import imageio_ffmpeg
            p = imageio_ffmpeg.get_ffmpeg_exe()
            if os.name != "nt" and not os.access(p, os.X_OK):     # dentro l'AppImage può perdere il permesso
                import tempfile
                q = os.path.join(tempfile.gettempdir(), "nexus-ffmpeg")
                if not os.access(q, os.X_OK):
                    shutil.copyfile(p, q)
                    os.chmod(q, 0o755)
                p = q
        except Exception:
            p = None
    if not p:
        raise RuntimeError("manca ffmpeg su questo PC: installalo (es. sudo pacman -S ffmpeg / winget install ffmpeg)")
    _FF = p
    return p


def available():
    try:
        ffmpeg()
        return True
    except RuntimeError:
        return False


def _has_filter(name):
    global _FILTERS
    if _FILTERS is None:
        try:
            out = subprocess.run([ffmpeg(), "-hide_banner", "-filters"], capture_output=True, timeout=30, **_NOWIN).stdout
            _FILTERS = set(re.findall(rb"^ [A-Z.|]{2,3} (\w+) ", out, flags=re.M))
        except Exception:
            _FILTERS = set()
    return name.encode() in _FILTERS


def _run(args, timeout=1800, cwd=None):
    r = subprocess.run([ffmpeg(), "-hide_banner", "-nostdin", *map(str, args)], capture_output=True, timeout=timeout,
                       cwd=cwd, **_NOWIN)
    if r.returncode != 0:
        lines = [l for l in r.stderr.decode("utf-8", "replace").strip().splitlines() if l.strip()]
        raise RuntimeError("ffmpeg: " + (lines[-1] if lines else f"errore {r.returncode}")[-300:])
    return r


# ---------------------------------------------------------------------------------------------------- file
def probe(path):
    """Cosa c'è nel file: {"kind": video|image|audio, "duration", "w", "h", "fps", "audio", "hdr", "name", "path"}."""
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"il file {p.name} non c'è")
    r = subprocess.run([ffmpeg(), "-hide_banner", "-nostdin", "-i", str(p)], capture_output=True, timeout=60, **_NOWIN)
    t = r.stderr.decode("utf-8", "replace")
    info = {"path": str(p), "name": p.name, "kind": "", "duration": 0.0, "w": 0, "h": 0, "fps": 0.0, "audio": False,
            "hdr": False}
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", t)
    if m:
        info["duration"] = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    video = None
    for line in t.splitlines():
        if "Stream #" not in line:
            continue
        if ": Audio:" in line:
            info["audio"] = True
        elif ": Video:" in line and "attached pic" not in line and video is None:
            video = line
    ext = p.suffix.lower()
    if video:
        m = re.search(r"[ ,](\d{2,5})x(\d{2,5})[ ,\[]", video + " ")
        if m:
            info["w"], info["h"] = int(m[1]), int(m[2])
        m = re.search(r"([\d.]+) fps", video) or re.search(r"([\d.]+) tbr", video)
        if m:
            info["fps"] = float(m[1])
        rot = re.search(r"rotation of (-?[\d.]+) degrees", t)
        if rot and abs(round(float(rot[1]))) % 180 == 90:
            info["w"], info["h"] = info["h"], info["w"]
        info["hdr"] = bool(re.search(r"smpte2084|arib-std-b67|bt2020", video))
        info["kind"] = "image" if ext in IMG_EXT or (info["duration"] < 0.05 and ext not in VID_EXT) else "video"
    elif info["audio"]:
        info["kind"] = "audio"
    if not info["kind"]:
        raise ValueError(f"{p.name}: non è una foto, un video o un audio che conosco")
    return info


def describe(path):
    """Una riga per il cervello: "video verticale 12.3 s 1080x1920 con audio"."""
    i = probe(path)
    if i["kind"] == "audio":
        m, s = divmod(int(round(i["duration"])), 60)
        return f"audio {m}:{s:02d}"
    shape = "verticale" if i["h"] > i["w"] else "orizzontale" if i["w"] > i["h"] else "quadrata"
    if i["kind"] == "image":
        return f"foto {shape} {i['w']}x{i['h']}"
    return f"video {shape} {i['duration']:.1f} s {i['w']}x{i['h']}" + (" con audio" if i["audio"] else " senza audio")


def _audio(path, start=0.0, dur=None, sr=SR):
    args = ["-v", "error"]
    if start > 0:
        args += ["-ss", f"{start:.3f}"]
    if dur:
        args += ["-t", f"{dur:.3f}"]
    args += ["-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "pipe:1"]
    return np.frombuffer(_run(args, timeout=600).stdout, dtype=np.float32)


# ---------------------------------------------------------------------------------------------------- musica
def analyze_music(path, max_seconds=900):
    """Il ritmo della canzone: {"tempo" (BPM), "beats", "downbeats" (primi battiti delle battute), "energy" (per battito,
    0-1), "duration"}. Forza degli attacchi (flusso spettrale) → velocità con l'autocorrelazione → battiti con la
    programmazione dinamica (Ellis 2007)."""
    y = _audio(path, 0, max_seconds)
    if y.size < SR * 2:
        raise ValueError("la canzone è troppo corta (meno di 2 secondi)")
    fps = SR / HOP
    n = 1 + (y.size - NFFT) // HOP
    win = np.hanning(NFFT).astype(np.float32)
    offs = np.arange(NFFT)
    kbin = max(2, int(150 * NFFT / SR))           # sotto i 150 Hz: cassa e basso
    env = np.zeros(n, np.float32)
    low = np.zeros(n, np.float32)
    rms = np.zeros(n, np.float32)
    prev = None
    for s in range(0, n, 1024):
        idx = np.arange(s, min(n, s + 1024))
        fr = y[idx[:, None] * HOP + offs[None, :]] * win
        mag = np.log1p(100.0 * np.abs(np.fft.rfft(fr, axis=1))).astype(np.float32)
        stack = mag if prev is None else np.vstack([prev, mag])
        d = np.maximum(np.diff(stack, axis=0), 0)
        if prev is None:
            d = np.vstack([np.zeros((1, mag.shape[1]), np.float32), d])
        env[idx] = d.mean(axis=1)
        low[idx] = d[:, :kbin].mean(axis=1)
        rms[idx] = np.sqrt((fr ** 2).mean(axis=1))
        prev = mag[-1:]

    def clean(e):
        k = max(3, int(fps))
        e = np.maximum(e - np.convolve(e, np.ones(k) / k, mode="same"), 0)
        return e / (e.std() + 1e-9)

    env, low = clean(env), clean(low)
    # velocità: autocorrelazione, con una preferenza morbida intorno ai 120 BPM
    e0 = env - env.mean()
    m = 1 << int(np.ceil(np.log2(2 * n)))
    f = np.fft.rfft(e0, m)
    ac = np.fft.irfft(f * np.conj(f), m)[:n]
    lags = np.arange(int(fps * 60 / 200), min(int(fps * 60 / 55), n - 1))
    if lags.size < 3:
        raise ValueError("la canzone è troppo corta per trovare il ritmo")
    bpm = 60 * fps / lags
    sc = ac[lags] * np.exp(-0.5 * (np.log2(bpm / 120.0) / 0.9) ** 2)
    i = int(np.argmax(sc))
    period = float(lags[i])
    if 0 < i < lags.size - 1:
        a, b, c = sc[i - 1], sc[i], sc[i + 1]
        den = a - 2 * b + c
        if den:
            period += float(np.clip(0.5 * (a - c) / den, -0.5, 0.5))
    # battiti: ogni battito vale la forza dell'attacco + il miglior battito precedente a circa un periodo di distanza
    score = env.astype(np.float64).copy()
    back = np.full(n, -1, np.int64)
    lo_w, hi_w = max(1, int(round(period / 2))), int(round(period * 2))
    for t in range(lo_w, n):
        a = max(0, t - hi_w)
        prevs = np.arange(a, t - lo_w + 1)
        tx = score[a:t - lo_w + 1] - 100.0 * np.log((t - prevs) / period) ** 2
        j = int(np.argmax(tx))
        score[t] = env[t] + tx[j]
        back[t] = a + j
    tail = max(0, n - int(2 * period))
    t = tail + int(np.argmax(score[tail:]))
    frames = []
    while t >= 0:
        frames.append(t)
        t = back[t]
    frames = np.array(frames[::-1])
    times = (frames * HOP + NFFT / 2) / SR
    if frames.size >= 8:                          # primo battito della battuta: dove la cassa picchia di più (non il rullante)
        strength = low[frames] - 0.25 * np.maximum(env[frames] - low[frames], 0)
        phase = int(np.argmax([strength[k::4].mean() for k in range(4)]))
    else:
        phase = 0
    edges = np.append(frames, n)
    en = np.array([rms[edges[k]:max(edges[k] + 1, edges[k + 1])].mean() for k in range(frames.size)])
    en = np.clip(en / (np.percentile(en, 95) + 1e-9), 0, 1)
    return {"tempo": round(60 * fps / period, 1), "beats": [round(float(x), 3) for x in times],
            "downbeats": [round(float(x), 3) for x in times[phase::4]], "energy": [round(float(x), 3) for x in en],
            "duration": round(y.size / SR, 3)}


def pick_window(mu, T, start=None):
    """Da dove prendere la musica: (inizio, durata). Senza indicazioni: il pezzo più carico (spesso il ritornello)."""
    L = mu["duration"]
    if start is not None:
        s = max(0.0, min(float(start), max(0.0, L - 1.0)))
        return s, max(1.0, min(T, L - s))
    if L <= T + 0.5:
        return 0.0, min(T, L)
    beats, en = np.array(mu["beats"]), np.array(mu["energy"])
    cands = [d for d in mu["downbeats"] if d + T <= L - 0.2] or [0.0]

    def value(s):
        sel = en[(beats >= s) & (beats < s + T)]
        return (sel.mean() if sel.size else 0) - 0.03 * s / L

    return float(max(cands, key=value)), T


def _cut_grid(mu, m0, T, style):
    """Le durate dei pezzi (somma = T): i tagli cadono sui battiti, più fitti dove la musica è carica."""
    if mu is None:
        step = {"veloce": 1.2, "normale": 2.4, "lento": 4.0}[style]
        k = max(1, round(T / step))
        return [T / k] * k
    beat = 60.0 / mu["tempo"]
    base = {"veloce": 1, "normale": 2, "lento": 4}[style]
    while base * beat < 0.42:                         # mai tagli più fitti di ~0,4 s
        base *= 2
    beats, en = np.array(mu["beats"]), np.array(mu["energy"])
    sel = np.where((beats > m0 + 0.05) & (beats < m0 + T - 0.25))[0]
    times, ens = beats[sel] - m0, en[sel]
    if times.size == 0:
        return [T]
    cuts, j, first = [0.0], -1, True
    while True:
        e = ens[max(0, j)]
        k = base * (2 if first and base < 4 else 1)
        if e < 0.35 and style != "veloce":
            k *= 2
        j += k
        first = False
        if j >= times.size:
            break
        cuts.append(float(times[j]))
    durs = list(np.diff(cuts + [T]))
    if len(durs) > 1 and durs[-1] < 0.6:
        durs[-2] += durs.pop()
    return [float(d) for d in durs]


# ---------------------------------------------------------------------------------------------------- video
def motion(info, step=0.25):
    """Quanto si muove e quanto è leggibile ogni momento del video: (tempi, punteggio 0-1, cambi di scena)."""
    big = info["w"] * info["h"] > 2_100_000 or info["duration"] > 120
    args = ["-v", "error"] + (["-skip_frame", "nokey"] if big else []) + ["-i", info["path"], "-t", "900",
            "-vf", f"fps={1 / step:g},scale=48:27:flags=area,format=gray", "-f", "rawvideo", "pipe:1"]
    try:
        raw = _run(args, timeout=900).stdout
    except Exception:
        raw = b""
    px = 48 * 27
    k = len(raw) // px
    if k < 2:
        return np.array([0.0]), np.array([0.5]), np.zeros(1, bool)
    fr = np.frombuffer(raw[:k * px], np.uint8).reshape(k, 27, 48).astype(np.float32)
    diff = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))
    diff = np.concatenate([[diff[0]], diff])
    bright, contrast = fr.mean(axis=(1, 2)), fr.std(axis=(1, 2))
    mot = np.clip(diff / (np.percentile(diff, 90) + 1e-6), 0, 1.5) / 1.5
    score = 0.6 * mot + 0.4 * np.clip(contrast / 50.0, 0, 1)
    score[bright < 20] *= 0.3                          # quasi nero
    score[contrast < 6] *= 0.5                         # piatto (muro, cielo, dito sull'obiettivo)
    cut = diff > max(40.0, float(np.percentile(diff, 99)))
    return np.arange(k) * step, score, cut


def _best_start(prof, lo, hi, need):
    """Il punto da cui prendere `need` secondi, tra lo e hi: tanto movimento, niente cambi di scena dentro."""
    times, score, cut = prof
    hi = max(lo, hi)
    best, best_v = lo, -1e9
    for s in np.arange(lo, hi + 1e-6, 0.25):
        sel = (times >= s) & (times < s + need)
        if not sel.any():
            v = 0.0
        else:
            inner = sel & (times > s + 0.3)
            v = float(score[sel].mean()) - (0.6 if cut[inner].any() else 0.0)
        if v > best_v + 1e-6:
            best, best_v = float(s), v
    return best


def _assign(clips, durs, td, slowmo=False):
    """Per ogni pezzo del montaggio: (clip, da dove, quanti secondi di girato servono, velocità)."""
    n = len(durs)
    use = list(range(len(clips)))
    if n < len(use):                                    # più clip che pezzi: si tengono le più lunghe, nell'ordine dato
        use = sorted(sorted(use, key=lambda i: -(clips[i]["duration"] if clips[i]["kind"] == "video" else 3))[:n])
    w = np.maximum(np.array([min(clips[i]["duration"], 60.0) if clips[i]["kind"] == "video" else 3.0 for i in use], float), 0.5)
    counts = np.ones(len(use), int)
    extra = n - len(use)
    if extra > 0:
        share = w / w.sum() * n - 1
        add = np.floor(np.maximum(share, 0)).astype(int)
        while add.sum() > extra:
            add[int(np.argmax(add))] -= 1
        for i in np.argsort(-(share - add))[:extra - add.sum()]:
            add[i] += 1
        counts += add
    slots = sorted(((j + 0.5) / counts[u], u, j) for u in range(len(use)) for j in range(counts[u]))
    per = {u: [] for u in range(len(use))}
    for seg, (_, u, _) in enumerate(slots):            # le clip si alternano, ognuna va avanti nel suo tempo
        per[u].append(seg)
    plan = [None] * n
    for u, segs in per.items():
        c = clips[use[u]]
        if c["kind"] == "image":
            for s in segs:
                plan[s] = (c, 0.0, durs[s] + (td if s < n - 1 else 0), 1.0)
            continue
        lens = [durs[s] + (td if s < n - 1 else 0) for s in segs]
        speeds = [0.5 if slowmo and c["fps"] >= 48 and durs[s] >= 1.2 else 1.0 for s in segs]
        need = [L * sp for L, sp in zip(lens, speeds)]
        D = max(0.1, c["duration"] - 0.05)
        prof = motion(c)
        total, acc = sum(need), 0.0
        for s, L, nd, sp in zip(segs, lens, need, speeds):
            if nd > D:                                   # la clip è più corta del pezzo: rallenta (fino a metà) o ripete
                if D >= L * 0.5:
                    plan[s] = (c, 0.0, D, D / L)
                else:
                    plan[s] = (c, 0.0, L, 1.0)
                continue
            if total <= D:
                lo, hi = D * acc / total, D * (acc + nd) / total
                start = _best_start(prof, lo, min(D - nd, max(lo, hi - nd * 0.5)), nd)
            else:                                        # girato scarso: pezzi in fila, anche ripetuti
                start = acc % max(0.01, D - nd)
            acc += nd
            plan[s] = (c, max(0.0, min(start, D - nd)), nd, sp)
    return plan


def _shape(name, infos):
    n = str(name or "").lower().strip()
    if n in SHAPES:
        return SHAPES[n]
    if n in ("9:16", "storia", "storie", "reel", "tiktok", "story", "vertical"):
        return SHAPES["verticale"]
    if n in ("16:9", "youtube", "landscape", "horizontal"):
        return SHAPES["orizzontale"]
    if n in ("1:1", "quadrato", "instagram", "square"):
        return SHAPES["quadrata"]
    vis = [i for i in infos if i["kind"] in ("video", "image") and i["w"] and i["h"]]
    tall = sum((i["h"] > i["w"]) * (i["duration"] if i["kind"] == "video" else 2.5) for i in vis)
    wide = sum((i["w"] > i["h"]) * (i["duration"] if i["kind"] == "video" else 2.5) for i in vis)
    return SHAPES["verticale"] if tall >= wide else SHAPES["orizzontale"]


def _fit(info, W, H, fit):
    """Pezzi che portano l'immagine a W×H: riempi (taglia i bordi), sfocato (sfondo sfocato), intero (bande nere)."""
    fit = str(fit or "auto").lower()
    if fit not in ("riempi", "sfocato", "intero"):
        r = (info["w"] / info["h"]) / (W / H) if info["w"] and info["h"] else 1
        fit = "riempi" if max(r, 1 / r) < 1.45 else "sfocato"
    if fit == "intero":
        return [f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"]
    if fit == "sfocato":
        q, r = W // 4 // 2 * 2, H // 4 // 2 * 2
        return ["split[fa][fb]",
                f"[fa]scale={q}:{r}:force_original_aspect_ratio=increase,crop={q}:{r},boxblur=12:2,"
                f"scale={W}:{H},eq=brightness=-0.05[fbg]",
                f"[fb]scale={W}:{H}:force_original_aspect_ratio=decrease[ffg]",
                "[fbg][ffg]overlay=(W-w)/2:(H-h)/2,setsar=1"]
    return [f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"]


def _graph(chain, src="0:v", out="v"):
    """Da una lista di filtri (anche rami 'split[a][b]', '[a]…[x]') a un filter_complex [src]…[out]."""
    g, state = f"[{src}]", "start"
    for piece in filter(None, chain):
        if piece.startswith("["):                       # catena nuova con le sue etichette d'ingresso
            g += ";" + piece
        else:
            g += ("" if state == "start" else ",") + piece
        state = "closed" if piece.endswith("]") else "open"
    if state == "start":
        g += "null"
    return g + f"[{out}]"


def _look(name):
    n = str(name or "naturale").lower().strip()
    return LOOKS.get(LOOK_ALIASES.get(n, n), LOOKS["naturale"])


def _tonemap(info):
    """Video HDR del telefono → colori normali (se questo ffmpeg ha zscale)."""
    if info.get("hdr") and _has_filter("zscale") and _has_filter("tonemap"):
        return ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
                "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
    return ""


def _font(work):
    """Un carattere grassetto copiato nella cartella di lavoro (così il percorso non va 'scappato' per ffmpeg)."""
    cands = []
    if IS_WIN:
        wd = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        cands = [wd / "segoeuib.ttf", wd / "arialbd.ttf", wd / "arial.ttf"]
    elif sys.platform == "darwin":
        cands = [Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"), Path("/Library/Fonts/Arial Bold.ttf")]
    else:
        try:
            p = subprocess.run(["fc-match", "-f", "%{file}", "sans:bold"], capture_output=True, text=True, timeout=5).stdout
            if p:
                cands.append(Path(p))
        except Exception:
            pass
        cands += [Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
                  Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                  Path("/usr/share/fonts/noto/NotoSans-Bold.ttf")]
    for c in cands:
        if c.is_file() and c.suffix.lower() in (".ttf", ".otf", ".ttc"):
            dst = Path(work) / ("font" + c.suffix.lower())
            if not dst.exists():
                shutil.copy(c, dst)
            return dst.name
    return None


def _text_filter(work, text, W, H, where="centro", t0=0.0, t1=None, offset=0.0, name="testo", fade=0.35):
    """drawtext con il testo in un file (niente problemi di apostrofi) e dissolvenza d'entrata e d'uscita."""
    text = str(text or "").strip()
    if not text:
        return ""
    tf = Path(work) / f"{name}.txt"
    tf.write_text(text, encoding="utf-8")
    longest = max(len(l) for l in text.splitlines())
    size = int(min(min(W, H) / (7 if name == "titolo" else 11), W * 1.6 / max(6, longest)))
    y = {"alto": "h*0.09", "basso": "h*0.86-text_h"}.get(str(where).lower(), "(h-text_h)/2")
    font = _font(work)
    tt = f"(t+{offset:.3f})"
    end = t1 if t1 is not None else 1e6
    alpha = "1" if not fade else (f"if(lt({tt},{t0 + fade:.3f}),max(0,({tt}-{t0:.3f})/{fade}),"
                                  f"if(gt({tt},{end - fade:.3f}),max(0,({end:.3f}-{tt})/{fade}),1))")
    opts = [f"textfile={tf.name}", "fontcolor=white", f"fontsize={size}", "borderw=4", "bordercolor=black@0.55",
            "shadowx=2", "shadowy=2", "shadowcolor=black@0.4", "line_spacing=8", "x=(w-text_w)/2", f"y={y}",
            f"alpha='{alpha}'", f"enable='between({tt},{t0:.3f},{end:.3f})'"]
    if font:
        opts.insert(0, f"fontfile={font}")
    return "drawtext=" + ":".join(opts)


def _atempo(speed):
    """atempo va da 0,5 in su: per rallentare di più se ne mettono in fila due."""
    out, s = [], float(speed)
    while s < 0.5:
        out.append("atempo=0.5")
        s /= 0.5
    out.append(f"atempo={s:.4f}")
    return ",".join(out)


ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS),
       "-video_track_timescale", "15360"]
AENC = ["-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]


def _render_piece(work, i, item, L, W, H, opts, fx, gs, with_audio):
    """Un pezzo del montaggio in un mp4 (tutti uguali: stesse misure, 30 fps, così si uniscono senza ricodificare)."""
    c, start, need, speed = item
    out = Path(work) / f"seg_{i:03d}.mp4"
    inputs, chain = [], []
    if c["kind"] == "image":
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{L:.3f}", "-i", c["path"]]
        N = max(1, int(round(L * FPS)))
        zexpr = f"1+0.1*on/{N}" if i % 2 == 0 else f"1.1-0.1*on/{N}"   # avvicina una foto, allontana la successiva
        chain += _fit(c, W * 2, H * 2, opts.get("fit"))
        chain.append(f"zoompan=z='{zexpr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS}")
    else:
        if need > c["duration"] - 0.05:
            inputs += ["-stream_loop", "-1"]
        inputs += ["-ss", f"{start:.3f}", "-t", f"{need + 0.3:.3f}", "-i", c["path"]]
        tm = _tonemap(c)
        if tm:
            chain.append(tm)
        if abs(speed - 1.0) > 1e-3:
            chain.append(f"setpts=PTS/{speed:.4f}")
        chain += _fit(c, W, H, opts.get("fit"))
        chain.append("tpad=stop_mode=clone:stop_duration=2")   # mai un pezzo più corto del previsto
    chain.append(f"fps={FPS}")
    look = _look(opts.get("look"))
    if look:
        chain.append(look)
    if "flash" in fx:
        chain.append("fade=t=in:st=0:d=0.14:color=white")
    if "shake" in fx:
        chain += [f"scale={int(W * 1.06) // 2 * 2}:{int(H * 1.06) // 2 * 2}",
                  f"crop={W}:{H}:x='(iw-ow)/2+(iw-ow)/2*sin(t*70)*max(0,1-t/0.3)'"
                  f":y='(ih-oh)/2+(ih-oh)/2*cos(t*55)*max(0,1-t/0.3)'"]
    if opts.get("title") and gs < 3.2:
        chain.append(_text_filter(work, opts["title"], W, H, opts.get("title_position", "centro"), 0.15, 3.0, gs, "titolo"))
    chain.append("format=yuv420p")
    g = _graph(chain)
    maps = ["-map", "[v]"]
    if with_audio:
        if c["kind"] == "video" and c["audio"]:
            af = "aresample=48000,aformat=channel_layouts=stereo,apad"
            if abs(speed - 1.0) > 1e-3:
                af = _atempo(speed) + "," + af
            g += f";[0:a:0]{af}[a]"
            maps += ["-map", "[a]"]
        else:
            inputs += ["-f", "lavfi", "-t", f"{L:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            maps += ["-map", "1:a"]
        maps += AENC
    else:
        maps += ["-an"]
    _run(["-y", "-v", "error", *inputs, "-filter_complex", g, *maps, *ENC, "-frames:v", str(max(1, round(L * FPS))),
          "-t", f"{L:.4f}", out.name], cwd=work, timeout=900)
    return out


def _style(s):
    s = str(s or "normale").lower()
    if re.search(r"veloc|dinam|energ|tiktok|rapid|ritm|fast|hype|carico|adrenal", s):
        return "veloce"
    if re.search(r"lent|cinem|roman|calm|tranq|slow|emoz|dolce|ricord", s):
        return "lento"
    return "normale"


def montage(files, music=None, out=None, opts=None, progress=None):
    """Montaggio a ritmo di musica. files = video e foto in ordine (un audio tra i file vale come canzone); music = la
    canzone (facoltativa). opts: style veloce|normale|lento, seconds, shape verticale|orizzontale|quadrata, fit
    riempi|sfocato|intero, look, transition taglio|dissolvenza|flash|zoom|scorri|auto, effects auto|nessuno|flash|scossa|
    entrambi, title, original_audio (0-1: volume dei suoni dei video sotto la musica), music_start, slowmo.
    Ritorna il percorso del video finito."""
    opts = dict(opts or {})
    say = progress or (lambda pct, step: None)
    say(1, "Guardo i file")
    infos = [probe(f) for f in files]
    if music is None:
        music = next((i["path"] for i in infos if i["kind"] == "audio"), None)
    clips = [i for i in infos if i["kind"] in ("video", "image")]
    if not clips:
        raise ValueError("per il montaggio servono almeno un video o una foto")
    style = _style(opts.get("style"))
    W, H = _shape(opts.get("shape"), clips)
    mu = None
    if music:
        say(3, "Ascolto la musica e trovo il ritmo")
        mu = analyze_music(music)
    footage = sum(c["duration"] if c["kind"] == "video" else 3.0 for c in clips)
    T = _num(opts.get("seconds"), 0, 600, 0.0)
    if T <= 0:
        T = min(60.0, max(10.0 if all(c["kind"] == "image" for c in clips) else 6.0, footage))
    T = max(2.0, T)
    m0 = 0.0
    if mu:
        m0, T = pick_window(mu, T, _num(opts.get("music_start"), 0, 86400, None))
    durs = _cut_grid(mu, m0, T, style)
    # tagli contati in fotogrammi sul totale: ogni pezzo dura un numero intero di fotogrammi e l'errore non si somma
    cum = np.round(np.cumsum([0.0] + durs) * FPS).astype(int)
    durs = [int(k) / FPS for k in np.diff(cum) if k > 0]
    T = sum(durs)
    tr = str(opts.get("transition") or "auto").lower()
    if tr == "auto":
        tr = "dissolvenza" if style == "lento" else "taglio"
    td = 0.0
    if tr in XFADE:
        td = min(0.5 if tr == "dissolvenza" else 0.35, min(durs) * 0.4)
        if td < 0.12:
            td, tr = 0.0, "taglio"
    eff = str(opts.get("effects") or "auto").lower()
    if eff == "auto":
        eff = "flash" if style == "veloce" and tr == "taglio" else "nessuno"
    say(6, f"Scelgo i momenti migliori: {len(durs)} pezzi a tempo" + (f" ({mu['tempo']:.0f} BPM)" if mu else ""))
    plan = _assign(clips, durs, td, bool(opts.get("slowmo")))
    ov = _num(opts.get("original_audio"), 0, 2, 0.0 if mu else 1.0)
    with_audio = ov > 0
    bar = 4 * 60 / mu["tempo"] if mu else 0
    down = [d - m0 for d in mu["downbeats"]] if mu else []
    work = Path(tempfile.mkdtemp(prefix="nexus-montaggio-"))
    try:
        segs, gs = [], 0.0
        for i, (item, d) in enumerate(zip(plan, durs)):
            L = d + (td if i < len(durs) - 1 else 0)
            on_down = any(abs(gs - x) < 0.06 for x in down) if mu else i % 4 == 0
            fx = set()
            if i > 0 and on_down and eff in ("flash", "entrambi") and (not mu or round(gs / bar) % 2 == 0):
                fx.add("flash")
            if i > 0 and on_down and eff in ("scossa", "entrambi"):
                fx.add("shake")
            say(10 + int(75 * i / len(durs)), f"Monto il pezzo {i + 1} di {len(durs)}")
            segs.append(_render_piece(work, i, item, L, W, H, opts, fx, gs, with_audio))
            gs += d
        say(86, "Unisco i pezzi")
        joined = work / "unito.mp4"
        if td > 0 and len(segs) > 1:
            args = ["-y", "-v", "error"]
            for s in segs:
                args += ["-i", s.name]
            parts, last, alast, off = [], "0:v", "0:a", 0.0
            for k in range(1, len(segs)):
                off += durs[k - 1]
                parts.append(f"[{last}][{k}:v]xfade=transition={XFADE[tr]}:duration={td:.3f}:offset={off:.3f}[x{k}]")
                last = f"x{k}"
                if with_audio:
                    parts.append(f"[{alast}][{k}:a]acrossfade=d={td:.3f}[y{k}]")
                    alast = f"y{k}"
            args += ["-filter_complex", ";".join(parts), "-map", f"[{last}]"]
            args += (["-map", f"[{alast}]"] + AENC) if with_audio else ["-an"]
            _run(args + ENC + [joined.name], cwd=work, timeout=1800)
        else:
            (work / "lista.txt").write_text("".join(f"file '{s.name}'\n" for s in segs), encoding="utf-8")
            _run(["-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "lista.txt", "-c", "copy", joined.name],
                 cwd=work, timeout=900)
        say(95, "Metto la musica")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        out = Path(out) if out else Path(tempfile.gettempdir()) / f"montaggio-{stamp}.mp4"
        if out.is_dir():
            out = out / f"montaggio-{stamp}.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        args = ["-y", "-v", "error", "-i", joined.name]
        if mu:
            fo = min(2.0, T * 0.2)
            args += ["-ss", f"{m0:.3f}", "-t", f"{T + 0.05:.3f}", "-i", str(Path(music).resolve())]
            fa = (f"[1:a]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:st=0:d={0.05 if m0 < 0.1 else 0.25},"
                  f"afade=t=out:st={max(0.0, T - fo):.3f}:d={fo:.3f},loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000")
            fa += (f"[m];[0:a]volume={ov:.2f}[o];[m][o]amix=inputs=2:duration=first:normalize=0[a]" if with_audio else "[a]")
            args += ["-filter_complex", fa, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                     "-ar", "48000"]
        elif with_audio:
            args += ["-map", "0:v", "-map", "0:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]
        else:
            args += ["-map", "0:v", "-c:v", "copy", "-an"]
        _run(args + ["-t", f"{T:.3f}", "-movflags", "+faststart", str(out.resolve())], cwd=work, timeout=900)
        say(100, "Fatto")
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------------------------------------------- modifiche
def _num(v, lo, hi, default=None):
    """Numero da quello che dice il cervello: 1.5, "1,5", "90%", "1:30" (= 90 s)."""
    try:
        if v is None or v == "" or isinstance(v, bool):
            return default
        if isinstance(v, str):
            v = v.strip().replace(",", ".").rstrip("%x× s")
            if ":" in v:
                sec = 0.0
                for p in v.split(":"):
                    sec = sec * 60 + float(p)
                v = sec
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def _concat_inputs(infos, work, W, H, fit):
    """Più video/foto in fila in un video solo (stesse misure), da modificare poi tutto insieme."""
    segs = []
    for i, c in enumerate(infos):
        L = c["duration"] if c["kind"] == "video" else 3.0
        segs.append(_render_piece(work, i, (c, 0.0, L, 1.0), L, W, H, {"fit": fit, "look": "nessuno"}, set(), 99, True))
    (Path(work) / "lista.txt").write_text("".join(f"file '{s.name}'\n" for s in segs), encoding="utf-8")
    out = Path(work) / "insieme.mp4"
    _run(["-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "lista.txt", "-c", "copy", out.name], cwd=work)
    return probe(out)


def edit(files, out=None, opts=None, progress=None, music=None):
    """Modifica una foto, un video o un audio (più video vengono prima messi in fila). opts: start, end, speed, reverse,
    rotate 90|180|270, flip orizzontale|verticale, shape (verticale|orizzontale|quadrata) con fit, look, brightness /
    contrast / saturation (-100…100), blur, text con text_position alto|centro|basso e text_start/text_end,
    music_volume, original_volume, mute, fade, stabilize, boomerang, loop, resize (lato lungo in px), whatsapp,
    frame_at, output video|foto|gif|audio. music = file audio da mettere sotto. Ritorna il percorso del risultato."""
    opts = dict(opts or {})
    say = progress or (lambda pct, step: None)
    say(2, "Guardo il file")
    infos = [probe(f) for f in files]
    if music is None and len(infos) > 1 and any(i["kind"] == "audio" for i in infos) and any(i["kind"] != "audio" for i in infos):
        music = next(i for i in infos if i["kind"] == "audio")["path"]
        infos = [i for i in infos if i["path"] != music]
    if not infos:
        raise ValueError("manca il file da modificare")
    kinds = {i["kind"] for i in infos}
    outk = str(opts.get("output") or "").lower()
    outk = {"immagine": "foto", "image": "foto", "photo": "foto", "jpg": "foto", "png": "foto", "mp3": "audio",
            "musica": "audio", "suono": "audio", "mp4": "video", "clip": "video"}.get(outk, outk)
    if outk not in ("video", "foto", "gif", "audio"):
        outk = "foto" if kinds == {"image"} else "audio" if kinds == {"audio"} else "video"
    work = Path(tempfile.mkdtemp(prefix="nexus-modifica-"))
    try:
        shape = str(opts.get("shape") or "").lower()
        src = infos[0]
        if len(infos) > 1 and outk in ("video", "gif"):
            W, H = _shape(shape or None, infos)
            say(8, "Metto in fila i file")
            src = _concat_inputs(infos, work, W, H, opts.get("fit"))
            shape = ""
        if outk == "video" and src["kind"] == "image":
            raise ValueError("da una sola foto non faccio un video con una modifica: usa il montaggio (make_montage)")
        is_img = src["kind"] == "image"
        dur = src["duration"]
        start = 0.0 if is_img else _num(opts.get("start"), 0, 86400, 0.0)
        end = None if is_img else _num(opts.get("end"), 0, 86400, None)
        if end is not None and (end <= start or end > dur + 0.5):
            end = None if end <= start else dur
        speed = _num(opts.get("speed"), 0.25, 4.0, 1.0)
        loop = int(_num(opts.get("loop"), 1, 20, 1))
        inputs = []
        if outk == "foto" and src["kind"] == "video":
            t = _num(opts.get("frame_at"), 0, max(0.0, dur - 0.05), min(dur / 2, max(0.0, dur - 0.05)))
            inputs += ["-ss", f"{t:.3f}", "-i", src["path"]]
        else:
            if loop > 1 and not is_img:
                inputs += ["-stream_loop", str(loop - 1)]
            if start > 0:
                inputs += ["-ss", f"{start:.3f}"]
            if end is not None:
                inputs += ["-t", f"{end - start:.3f}"]
            inputs += ["-i", src["path"]]
        length = 0.0 if is_img else max(0.0, ((end if end is not None else dur) - start)) * loop / speed
        boomerang = bool(opts.get("boomerang")) and src["kind"] == "video" and outk in ("video", "gif")
        # ---- immagine
        v, W, H = [], src["w"], src["h"]
        if src["kind"] in ("video", "image") and outk != "audio":
            tm = _tonemap(src)
            if tm:
                v.append(tm)
            if opts.get("reverse") and src["kind"] == "video" and outk in ("video", "gif"):
                if length > 90:
                    raise ValueError("al contrario si girano video fino a 90 secondi: taglialo prima")
                v.append("reverse")
            if abs(speed - 1) > 1e-3 and src["kind"] == "video":
                v.append(f"setpts=PTS/{speed:.4f}")
            rot = int(_num(opts.get("rotate"), -360, 360, 0) or 0) % 360
            rot = min((0, 90, 180, 270), key=lambda r: abs(r - rot))
            v += {90: ["transpose=1"], 180: ["hflip", "vflip"], 270: ["transpose=2"]}.get(rot, [])
            flip = str(opts.get("flip") or "").lower()
            if flip.startswith(("o", "h", "spec", "mirror")):
                v.append("hflip")
            elif flip.startswith("v"):
                v.append("vflip")
            if opts.get("stabilize") and src["kind"] == "video":
                v.append("deshake")
            W, H = (src["h"], src["w"]) if rot in (90, 270) else (src["w"], src["h"])
            if shape and shape not in ("originale", "auto", "uguale"):
                W2, H2 = _shape(shape, [src])
                if is_img:                               # le foto restano grandi quanto erano (lato lungo)
                    k = max(0.5, min(2.0, max(W, H) / max(W2, H2)))
                    W2, H2 = int(W2 * k) // 2 * 2, int(H2 * k) // 2 * 2
                v += _fit(dict(src, w=W, h=H), W2, H2, opts.get("fit"))
                W, H = W2, H2
            rs = _num(opts.get("resize"), 64, 7680, None)
            if opts.get("whatsapp") and outk == "video":
                rs = min(rs or 1280, 1280)
            if outk == "gif":
                rs = min(rs or 540, 540)
            if rs and max(W, H) > rs:
                k = rs / max(W, H)
                W, H = int(W * k) // 2 * 2, int(H * k) // 2 * 2
                v.append(f"scale={W}:{H}:flags=lanczos")
            if opts.get("look"):
                lf = _look(opts.get("look"))
                if lf:
                    v.append(lf)
            b, c, s = (_num(opts.get(k), -100, 100, 0) for k in ("brightness", "contrast", "saturation"))
            if b or c or s:
                v.append(f"eq=brightness={b / 250:.3f}:contrast={1 + c / 100:.3f}:saturation={max(0.0, 1 + s / 100):.3f}")
            if opts.get("blur"):
                v.append("gblur=sigma=12")
            if opts.get("text"):
                t0 = 0.0 if is_img else _num(opts.get("text_start"), 0, 86400, 0.0)
                t1 = None if is_img else _num(opts.get("text_end"), 0, 86400, None)
                v.append(_text_filter(work, opts["text"], W or 1080, H or 1920, opts.get("text_position", "basso"), t0, t1,
                                      fade=0 if is_img or outk == "foto" else 0.35))
            if opts.get("fade") and outk == "video" and length > 1.2:
                v.append(f"fade=t=in:st=0:d=0.5,fade=t=out:st={length - 0.6:.3f}:d=0.6")
            if outk == "gif":
                v.append(f"fps={12 if length > 6 else 15}")
            elif outk == "video":
                v.append("format=yuv420p")
        # ---- suono
        has_a = src["kind"] in ("video", "audio") and src["audio"] and outk in ("video", "audio")
        mute = bool(opts.get("mute")) or boomerang
        a = []
        if has_a and not mute:
            if opts.get("reverse"):
                a.append("areverse")
            if abs(speed - 1) > 1e-3:
                a.append(_atempo(speed))
            ovol = _num(opts.get("original_volume"), 0, 4, 0.35 if music else 1.0)
            if abs(ovol - 1) > 1e-3:
                a.append(f"volume={ovol:.2f}")
            if opts.get("fade") and length > 1.2:
                a.append(f"afade=t=in:st=0:d=0.4,afade=t=out:st={length - 0.8:.3f}:d=0.8")
            a += ["aresample=48000", "aformat=channel_layouts=stereo"]
        say(20, "Modifico")
        ext = {"video": ".mp4", "gif": ".gif", "audio": ".m4a"}.get(outk)
        if outk == "foto":
            ext = ".png" if Path(src["path"]).suffix.lower() == ".png" else ".jpg"
        stamp = time.strftime("%Y%m%d-%H%M%S")
        out = Path(out) if out else Path(tempfile.gettempdir()) / f"modifica-{stamp}{ext}"
        if out.is_dir():
            out = out / f"modifica-{stamp}{ext}"
        out = out.with_suffix(ext)
        out.parent.mkdir(parents=True, exist_ok=True)
        fc, vlab, alab = [], None, None
        if src["kind"] in ("video", "image") and outk != "audio":
            fc.append(_graph(v, "0:v", "v0"))
            vlab = "v0"
            if boomerang:
                fc.append("[v0]split[bf][br];[br]reverse[brr];[bf][brr]concat=n=2:v=1:a=0[v1]")
                vlab = "v1"
                length *= 2
            if outk == "gif":
                fc.append(f"[{vlab}]split[g1][g2];[g1]palettegen=stats_mode=diff[gp];[g2][gp]paletteuse=dither=bayer:bayer_scale=4[vg]")
                vlab = "vg"
        if music and outk in ("video", "audio"):
            inputs += ["-stream_loop", "-1", "-i", str(Path(music).resolve())]
            mlen = length or 30.0
            fo = min(2.0, mlen * 0.15)
            mvol = _num(opts.get("music_volume"), 0, 4, 1.0)
            mus = (f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={mvol:.2f},atrim=0:{mlen:.3f},"
                   f"afade=t=out:st={max(0.0, mlen - fo):.3f}:d={fo:.3f}")
            if has_a and not mute:
                fc += [mus + "[mu]", f"[0:a]{','.join(a)}[oa]", "[mu][oa]amix=inputs=2:duration=first:normalize=0[am]"]
            else:
                fc.append(mus + "[am]")
            alab = "am"
        elif has_a and not mute and len(a) > 2:
            fc.append(f"[0:a]{','.join(a)}[am]")
            alab = "am"
        args = ["-y", "-v", "error", *inputs]
        if fc:
            args += ["-filter_complex", ";".join(fc)]
        if outk == "foto":
            args += ["-map", f"[{vlab}]", "-frames:v", "1", "-update", "1"] + (["-q:v", "2"] if ext == ".jpg" else [])
        elif outk == "gif":
            args += ["-map", f"[{vlab}]", "-loop", "0"]
        elif outk == "audio":
            if not alab and not has_a:
                raise ValueError("in questo file non c'è audio")
            args += ["-vn", "-map", f"[{alab}]" if alab else "0:a:0", "-c:a", "aac", "-b:a", "192k"]
            if length:
                args += ["-t", f"{length:.3f}"]
        else:
            args += ["-map", f"[{vlab}]"]
            if alab:
                args += ["-map", f"[{alab}]"]
            elif has_a and not mute:
                args += ["-map", "0:a:0"]
            if opts.get("whatsapp"):
                kbps = int(max(400, min(4000, 15 * 8 * 1000 / max(1.0, length) - 128)))
                args += ["-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k",
                         "-bufsize", f"{kbps * 2}k"]
            else:
                args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
            args += ["-pix_fmt", "yuv420p"]
            args += ["-c:a", "aac", "-b:a", "160k"] if (alab or (has_a and not mute)) else ["-an"]
            if length:
                args += ["-t", f"{length:.3f}"]
            args += ["-movflags", "+faststart"]
        _run(args + [str(out.resolve())], cwd=work, timeout=3600)
        say(100, "Fatto")
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------------------------------------------- lavori (telefono)
MAX_UPLOAD = 4 << 30
CTYPES = {".mp4": "video/mp4", ".jpg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".m4a": "audio/mp4"}


class Jobs:
    """File caricati dal telefono e lavori in coda (uno alla volta), in una cartella che si pulisce da sola."""

    def __init__(self, root):
        self.root = Path(root)
        (self.root / "in").mkdir(parents=True, exist_ok=True)
        (self.root / "out").mkdir(parents=True, exist_ok=True)
        self.jobs = {}
        self.queue = []
        self.cv = threading.Condition()
        threading.Thread(target=self._worker, daemon=True, name="media-jobs").start()

    def upload(self, name, stream, length):
        if length <= 0:
            raise ValueError("file vuoto")
        if length > MAX_UPLOAD:
            raise ValueError("file troppo grande (massimo 4 GB)")
        if shutil.disk_usage(self.root).free < length + (2 << 30):
            raise ValueError("sul PC c'è poco spazio libero")
        ext = Path(str(name)).suffix.lower()
        ext = ext if re.fullmatch(r"\.[a-z0-9]{1,5}", ext) else ""
        tok = uuid.uuid4().hex[:16]
        dest = self.root / "in" / (tok + ext)
        tmp = dest.with_name(dest.name + ".part")
        left = length
        with open(tmp, "wb") as f:
            while left > 0:
                b = stream.read(min(1 << 20, left))
                if not b:
                    break
                f.write(b)
                left -= len(b)
        if left:
            tmp.unlink(missing_ok=True)
            raise ValueError("caricamento interrotto")
        tmp.rename(dest)
        return tok

    def file(self, tok):
        if not re.fullmatch(r"[0-9a-f]{16}", str(tok or "")):
            raise ValueError("file sconosciuto")
        for p in (self.root / "in").glob(tok + "*"):
            if not p.name.endswith(".part"):
                os.utime(p)                               # usato adesso: la pulizia lo lascia stare
                return p
        raise ValueError("file non trovato sul PC: ricaricalo")

    def create(self, kind, files, music=None, opts=None):
        if kind not in ("montage", "edit"):
            raise ValueError("lavoro sconosciuto")
        paths = [self.file(t) for t in (files or [])][:40]
        if not paths:
            raise ValueError("mancano i file")
        mpath = self.file(music) if music else None
        jid = "m" + uuid.uuid4().hex[:10]
        job = {"id": jid, "kind": kind, "status": "queued", "progress": 0, "step": "In coda", "error": "",
               "created": round(time.time()), "type": "", "name": "", "size": 0,
               "_args": (paths, mpath, dict(opts or {})), "_out": None}
        with self.cv:
            self.jobs[jid] = job
            self.queue.append(jid)
            self.cv.notify_all()
        return self.public(job)

    @staticmethod
    def public(job):
        return {k: v for k, v in job.items() if not k.startswith("_")}

    def get(self, jid):
        job = self.jobs.get(str(jid))
        if not job:
            raise KeyError("lavoro non trovato")
        return self.public(job)

    def content(self, jid):
        job = self.jobs.get(str(jid))
        if not job or job["status"] != "done" or not job["_out"] or not Path(job["_out"]).is_file():
            raise KeyError("risultato non pronto")
        return Path(job["_out"])

    def delete(self, jid):
        job = self.jobs.pop(str(jid), None)
        if job:
            if job["status"] in ("queued", "running"):
                job["status"] = "cancelled"
            if job["_out"]:
                Path(job["_out"]).unlink(missing_ok=True)

    def _worker(self):
        while True:
            with self.cv:
                while not self.queue:
                    self.cv.wait(600)
                    self._cleanup()
                jid = self.queue.pop(0)
                job = self.jobs.get(jid)
            if not job or job["status"] != "queued":
                continue
            job["status"], job["step"] = "running", "Comincio"
            paths, mpath, opts = job["_args"]

            def prog(pct, step, job=job):
                job["progress"], job["step"] = int(pct), str(step)[:120]

            try:
                outdir = self.root / "out"
                if job["kind"] == "montage":
                    res = montage(paths, mpath, outdir / f"{jid}.mp4", opts, prog)
                else:
                    res = edit(paths, outdir / jid, opts, prog, music=mpath)
                job["_out"] = str(res)
                job["name"] = Path(res).name
                job["type"] = CTYPES.get(Path(res).suffix.lower(), "application/octet-stream")
                job["size"] = Path(res).stat().st_size
                job["status"], job["progress"], job["step"] = "done", 100, "Fatto"
            except Exception as e:
                job["status"], job["error"] = "error", str(e)[:400]
            if job["status"] == "cancelled" and job["_out"]:
                Path(job["_out"]).unlink(missing_ok=True)
            self._cleanup()

    def _cleanup(self):
        now = time.time()
        for sub, hours in (("in", 12), ("out", 48)):
            for p in (self.root / sub).glob("*"):
                try:
                    if now - p.stat().st_mtime > hours * 3600:
                        p.unlink()
                except OSError:
                    pass
        for jid, job in list(self.jobs.items()):
            if now - job["created"] > 48 * 3600:
                self.jobs.pop(jid, None)


def _reply(h, code, obj):
    data = json.dumps(obj).encode()
    h.send_response(code)
    h.send_header("Content-Type", "application/json")
    h.send_header("Content-Length", str(len(data)))
    h.end_headers()
    h.wfile.write(data)


def serve(h, jobs, body=None):
    """Risponde a /nexus/media… per un BaseHTTPRequestHandler già autorizzato. body = corpo già letto (se c'è)."""
    from urllib.parse import parse_qsl, urlsplit
    u = urlsplit(h.path)
    parts = [p for p in u.path.split("/") if p][2:]
    q = dict(parse_qsl(u.query))
    method = h.command
    try:
        if method == "GET" and not parts:
            return _reply(h, 200, {"ok": True, "ffmpeg": available(), "version": VERSION, "kinds": ["montage", "edit"]})
        if method == "POST" and parts == ["upload"]:
            if body is not None:
                tok = jobs.upload(q.get("name", "file"), io.BytesIO(body), len(body))
            else:
                try:
                    tok = jobs.upload(q.get("name", "file"), h.rfile, int(h.headers.get("Content-Length") or 0))
                except ValueError:
                    h.close_connection = True            # il corpo forse non è stato letto: la connessione non si riusa
                    raise
            return _reply(h, 200, {"ok": True, "file": tok})
        if method == "POST" and not parts:
            raw = body if body is not None else h.rfile.read(int(h.headers.get("Content-Length") or 0))
            req = json.loads(raw or b"{}")
            job = jobs.create(req.get("kind", ""), req.get("files") or [], req.get("music") or None, req.get("opts") or {})
            return _reply(h, 200, {"ok": True, "job": job})
        if method == "GET" and len(parts) == 1:
            return _reply(h, 200, {"ok": True, "job": jobs.get(parts[0])})
        if method == "GET" and len(parts) == 2 and parts[1] == "content":
            p = jobs.content(parts[0])
            h.send_response(200)
            h.send_header("Content-Type", CTYPES.get(p.suffix.lower(), "application/octet-stream"))
            h.send_header("Content-Length", str(p.stat().st_size))
            h.send_header("Content-Disposition", f'attachment; filename="{p.name}"')
            h.end_headers()
            with open(p, "rb") as f:
                shutil.copyfileobj(f, h.wfile, 1 << 20)
            return
        if method == "DELETE" and len(parts) == 1:
            jobs.delete(parts[0])
            return _reply(h, 200, {"ok": True})
        return _reply(h, 404, {"ok": False, "error": "non c'è"})
    except KeyError as e:
        return _reply(h, 404, {"ok": False, "error": str(e).strip("'\"")[:300]})
    except ValueError as e:
        return _reply(h, 400, {"ok": False, "error": str(e)[:300]})
    except Exception as e:
        return _reply(h, 500, {"ok": False, "error": str(e)[:300]})


if __name__ == "__main__":       # prova a mano: python -m nexus.media montage a.mp4 b.jpg --music c.mp3 --opts '{"style":"veloce"}'
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["montage", "edit", "beats", "probe"])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--music")
    ap.add_argument("--out")
    ap.add_argument("--opts", default="{}", help="JSON con le opzioni")
    a = ap.parse_args()
    o = json.loads(a.opts)

    def pr(p, s):
        print(f"{p:3d}% {s}", flush=True)

    if a.what == "probe":
        for f in a.files:
            print(json.dumps(probe(f)))
    elif a.what == "beats":
        r = analyze_music(a.files[0])
        print(json.dumps({k: (v[:16] if isinstance(v, list) else v) for k, v in r.items()}))
    elif a.what == "montage":
        print(montage(a.files, a.music, a.out, o, pr))
    else:
        print(edit(a.files, a.out, o, pr, music=a.music))
