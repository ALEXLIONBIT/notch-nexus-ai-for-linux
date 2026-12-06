"""Porta d'ingresso per gli altri dispositivi (telefono, tablet…), su 127.0.0.1:8766.

Esposta solo ai tuoi dispositivi con:  tailscale serve --bg --tcp 11434 tcp://localhost:8766
- /v1/images/generations  → immagini con Z-Image-Turbo (API compatibile OpenAI)
- /nexus/status            → versione di NEXUS e aggiornamenti attorno (Ollama, modelli, sistema) per il telefono
- /nexus/deps_apply        → il telefono chiede di aggiornare i modelli di Ollama su questo PC
- /nexus/warp {on, self}   → il telefono (o un altro PC) accende/spegne WARP per l'exit node; self = anche il PC
                             (la prima volta si fa dal PC). GET /nexus/warp = stato, GET /nexus/warp/peers = altri PC
- /nexus/agents…           → agenti di programmazione (Claude Code, Codex, Gemini, opencode) dal telefono/orologio:
    GET  /nexus/agents                lavori + agenti disponibili     GET /nexus/agents/wait?since=N  attesa lunga
    GET  /nexus/agents/job?id=c1      dettaglio con registro          GET /nexus/agents/projects      progetti
    POST /nexus/agents/start {agent, folder, task, from}   /send {id, text}   /answer {id, perm, choice}   /stop {id}
- /nexus/media…            → montaggi a ritmo e modifiche di foto/video/audio chiesti dal telefono (vedi media.py)
- /v1/images/edits         → modifica una foto con l'AI (Z-Image sul PC o il servizio di Personalizza → Immagini)
- tutto il resto           → inoltrato a Ollama, ma in coda se la GPU sta facendo un'immagine
"""
import base64
import http.client
import json
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import gpu, imagegen

SIZES = {"1024x1024": (1024, 1024), "768x1024": (768, 1024), "1024x768": (1024, 768), "512x512": (512, 512)}
_MEDIA_LOCK = threading.Lock()


def parse_multipart(ctype, body):
    """multipart/form-data → (campi testo, file in byte)."""
    from email import policy
    from email.parser import BytesParser
    msg = BytesParser(policy=policy.HTTP).parsebytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + (body or b""))
    fields, files = {}, {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        data = part.get_payload(decode=True) or b""
        if part.get_filename() is not None:
            files[name] = data
        else:
            fields[name] = data.decode(errors="replace")
    return fields, files


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    on_image = None          # callback (prompt, path) per mostrare l'immagine anche sul PC
    status_cb = None         # () -> dict: versione e aggiornamenti di questo PC
    apply_cb = None          # (id) -> None: aggiorna una voce (dal telefono solo "models")
    cfg = None               # impostazioni di NEXUS: servono per i modelli che girano su llama.cpp
    agents = None            # agents.Manager: gli agenti di programmazione
    warp_cb = None           # (on, self) -> dict: accende/spegne WARP per l'exit node (dal telefono, senza password)
    warp_info_cb = None      # () -> dict: lo stato di WARP su questo PC
    warp_peers_cb = None     # () -> {"items": [...]}: gli altri PC con NEXUS raggiungibili senza chiave
    media_jobs = None        # media.Jobs: montaggi e modifiche chiesti dal telefono (si crea al primo uso)

    def log_message(self, *a):
        pass

    def _media(self):
        from . import media
        with _MEDIA_LOCK:
            if Handler.media_jobs is None:
                from .config import CACHE
                Handler.media_jobs = media.Jobs(CACHE / "media")
        return media.serve(self, Handler.media_jobs)

    def do_DELETE(self):
        if self.path.startswith("/nexus/media"):
            return self._media()
        self._send(404, {"error": "non c'è"})

    def _image_edit(self):
        """Modifica una foto (multipart: image, prompt, strength) come /v1/images/edits di OpenAI."""
        from .config import CACHE
        tmp = None
        try:
            fields, files = parse_multipart(self.headers.get("Content-Type", ""), self._body())
            img = files.get("image") or files.get("image[]")
            if not img or not fields.get("prompt"):
                return self._send(400, {"error": {"message": "servono image e prompt"}})
            ext = ".jpg" if img[:3] == b"\xff\xd8\xff" else ".webp" if img[8:12] == b"WEBP" else ".png"
            CACHE.mkdir(parents=True, exist_ok=True)
            tmp = CACHE / f"foto-da-modificare-{uuid.uuid4().hex[:8]}{ext}"
            tmp.write_bytes(img)
            try:
                strength = float(fields.get("strength") or 0.6)
            except ValueError:
                strength = 0.6
            path = imagegen.edit(tmp, fields["prompt"], strength=strength, cfg=Handler.cfg)
            if Handler.on_image:
                Handler.on_image(fields["prompt"], str(path))
            self._send(200, {"created": int(time.time()), "data": [{"b64_json": base64.b64encode(path.read_bytes()).decode()}]})
        except Exception as e:
            self._send(500, {"error": {"message": str(e)[:300]}})
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def do_POST(self):
        if self.path.startswith("/nexus/agents"):
            return self._agents("POST")
        if self.path.startswith("/nexus/media"):
            return self._media()
        if self.path.rstrip("/").endswith("/images/generations"):
            return self._image()
        if self.path.rstrip("/").endswith("/images/edits"):
            return self._image_edit()
        if self.path.rstrip("/") == "/nexus/warp":
            if not Handler.warp_cb:
                return self._send(503, {"ok": False, "error": "NEXUS si sta avviando"})
            try:
                req = json.loads(self._body() or b"{}")
                self_ = req.get("self")
                st = Handler.warp_cb(bool(req.get("on")), None if self_ is None else bool(self_))
                return self._send(200, {"ok": True, **st})
            except Exception as e:
                return self._send(400, {"ok": False, "error": str(e)[:200]})
        if self.path.rstrip("/") == "/nexus/deps_apply":
            try:
                what = json.loads(self._body() or b"{}").get("id", "")
            except ValueError:
                what = ""
            if what != "models" or not Handler.apply_cb:      # Ollama e sistema chiedono la password: si fanno dal PC
                return self._send(400, {"ok": False, "error": "dal telefono si possono aggiornare solo i modelli"})
            Handler.apply_cb(what)
            return self._send(200, {"ok": True})
        self._proxy("POST")

    def do_GET(self):
        if self.path.startswith("/nexus/agents"):
            return self._agents("GET")
        if self.path.startswith("/nexus/media"):
            return self._media()
        if self.path.rstrip("/") in ("/nexus/warp", "/nexus/warp/peers"):
            cb = Handler.warp_info_cb if self.path.rstrip("/") == "/nexus/warp" else Handler.warp_peers_cb
            if not cb:
                return self._send(503, {"error": "NEXUS si sta avviando"})
            try:
                return self._send(200, cb())
            except Exception as e:
                return self._send(500, {"error": str(e)[:200]})
        if self.path.rstrip("/") == "/nexus/status":
            if not Handler.status_cb:
                return self._send(404, {"error": "non disponibile"})
            try:
                return self._send(200, Handler.status_cb())
            except Exception as e:
                return self._send(500, {"error": str(e)[:200]})
        self._proxy("GET")

    def _agents(self, method):
        """Agenti dal telefono e dall'orologio (solo i tuoi dispositivi: il gateway è su 127.0.0.1 + tailscale serve)."""
        m = Handler.agents
        if m is None:
            return self._send(503, {"ok": False, "error": "NEXUS si sta avviando"})
        if Handler.cfg is not None and not Handler.cfg.get("agents_remote", True):
            return self._send(403, {"ok": False, "error": "Sul PC gli agenti da telefono sono spenti (Personalizza → Agenti)"})
        from . import agents as A
        u = urllib.parse.urlsplit(self.path)
        code, obj = A.handle(m, Handler.cfg, method, u.path, dict(urllib.parse.parse_qsl(u.query)),
                             self._body() if method == "POST" else b"")
        return self._send(code, obj)

    def _image(self):
        try:
            req = json.loads(self._body() or b"{}")
            w, h = SIZES.get(req.get("size", "1024x1024"), (1024, 1024))
            if str(req.get("size", "")) not in SIZES:              # telefono con la risoluzione scelta: es. 1536x1152
                try:
                    w, h = (max(256, min(2048, int(v) // 16 * 16)) for v in str(req.get("size")).lower().split("x"))
                except ValueError:
                    pass
            path = imagegen.generate(req.get("prompt", ""), w, h, cfg=Handler.cfg, upscale=req.get("upscale"))
            if Handler.on_image:
                Handler.on_image(req.get("prompt", ""), str(path))
            b64 = base64.b64encode(path.read_bytes()).decode()      # PNG, JPEG o WebP: le app li aprono tutti
            self._send(200, {"created": int(time.time()), "data": [{"b64_json": b64}]})
        except Exception as e:
            self._send(500, {"error": {"message": str(e)[:300]}})

    def _llama(self, req):
        """Domanda per un modello che gira su llama.cpp: risposta nel formato di Ollama."""
        from . import llamacpp
        try:
            res = llamacpp.ollama_chat(req, Handler.cfg)
        except Exception as e:
            self._send(500, {"error": f"llama.cpp: {e}"[:400]})
            return False
        if req.get("stream", True):                   # chi chiede lo streaming riceve tutto in un pezzo solo
            self._send(200, (json.dumps(res) + "\n").encode(), "application/x-ndjson")
        else:
            self._send(200, res)
        return True

    def _proxy(self, method):
        body = self._body() if method == "POST" else None
        req = None
        if method == "POST" and self.path.rstrip("/") == "/api/chat" and Handler.cfg is not None:
            from . import llamacpp
            try:
                req = json.loads(body or b"{}")
            except ValueError:
                req = None
            if req and llamacpp.wants(req.get("model", ""), Handler.cfg):
                return self._llama(req)
            if llamacpp.running_model():              # il telefono vuole un modello di Ollama: libera la scheda video
                llamacpp.stop()
        gpu.llm_begin()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=600)
            conn.request(method, self.path, body=body, headers={"Content-Type": self.headers.get("Content-Type", "application/json")})
            r = conn.getresponse()
            data = r.read()
            if r.status >= 400 and req:                # Ollama non regge il modello: si riprova con llama.cpp
                from . import llamacpp
                if llamacpp.is_load_error(data.decode("utf-8", "replace")):
                    print("gateway: Ollama non carica", req.get("model"), "→ llama.cpp")
                    gpu.llm_end()
                    try:
                        if self._llama(req):
                            llamacpp.remember(req.get("model", ""), Handler.cfg)
                    finally:
                        gpu.llm_begin()
                    return
            self._send(r.status, data, r.getheader("Content-Type", "application/json"))
        except Exception as e:
            self._send(502, {"error": f"Ollama non risponde: {e}"})
        finally:
            gpu.llm_end()


def start(on_image=None, port=8766):
    Handler.on_image = on_image
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True, name="gateway").start()
    return srv
