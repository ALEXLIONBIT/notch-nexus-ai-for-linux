"""NEXUS capo degli agenti: Claude Code, Codex, Gemini CLI e opencode lavorano in background, NEXUS li comanda.

Parla con tutti nello stesso modo, con ACP (Agent Client Protocol: JSON-RPC, un messaggio per riga su stdin/stdout).
Gemini e opencode lo sanno già (`gemini --acp`, `opencode acp`); Claude e Codex con gli adattatori ufficiali
(`claude-agent-acp`, `codex-acp`, da npm: se mancano li installa NEXUS la prima volta).

Ogni lavoro = un agente avviato in una cartella (il progetto), con id corto (c1, x2, g3, o4). Più lavori insieme.
Quando un agente chiede un permesso NEXUS decide con la regola scelta (agents_policy) oppure lo chiede a te:
voce e notch sul PC, telefono e orologio dal gateway (/nexus/agents…). I comandi pericolosi non passano mai da soli
e a voce non si approvano: serve il tasto.
"""
import collections
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .osys import IS_WIN

# agente → come avviarlo con ACP
AGENTS = {
    "claude": {"label": "Claude", "cmd": ["claude-agent-acp"], "cli": "claude", "letter": "c",
               "npm": "@agentclientprotocol/claude-agent-acp"},
    "codex": {"label": "Codex", "cmd": ["codex-acp"], "cli": "codex", "letter": "x",
              "npm": "@agentclientprotocol/codex-acp"},
    "gemini": {"label": "Gemini", "cmd": ["gemini", "--acp"], "cli": "gemini", "letter": "g", "npm": None},
    "opencode": {"label": "opencode", "cmd": ["opencode", "acp"], "cli": "opencode", "letter": "o", "npm": None},
}
ALIASES = {"claude code": "claude", "claude": "claude", "cloud": "claude", "clod": "claude", "claud": "claude",
           "codex": "codex", "codice": "codex", "openai": "codex", "chatgpt": "codex", "gpt": "codex",
           "gemini": "gemini", "gemina": "gemini", "google": "gemini", "opencode": "opencode", "open code": "opencode"}
MAX_LIVE = 6                    # agenti accesi insieme (i lavori finiti da più tempo si spengono per fare posto)
IDLE_CLOSE = 3 * 3600           # un agente fermo da 3 ore si spegne (il lavoro resta nella lista)

READ_KINDS = {"read", "search", "think", "fetch"}
# comandi che a voce non si approvano mai e che nessuna regola approva da sola
DANGER = re.compile(
    r"\brm\s+(-[a-z]*[rf]|--recursive|--force)|\bsudo\b|\bdoas\b|\bpkexec\b|\bmkfs|\bdd\s+if=|\bshred\b|"
    r"\bgit\s+(push|reset\s+--hard|clean\s+-[a-z]*f|checkout\s+--\s|branch\s+-D|rebase|filter-branch)|"
    r"\b(curl|wget)\b[^|]*\|\s*(ba|z)?sh|\bchmod\s+-R|\bchown\s+-R|>\s*/dev/sd|\bdel\s+/[sq]|"
    r"\brmdir\s+/s|Remove-Item.*-Recurse|\bnpm\s+publish|\bgh\s+(release|repo\s+delete)|\bkill(all)?\s+-9|"
    r"\bsystemctl\s+(stop|disable|mask)|\bshutdown\b|\breboot\b|:\(\)\s*\{", re.I)

SKIP_DIRS = {"node_modules", "venv", ".venv", "__pycache__", "build", "dist", "target", "go", "snap", "Android",
             "AppData", "Library", "miniconda3", "anaconda3", "Applications"}


def _extra_dirs():
    h = Path.home()
    out = [h / ".local/bin", h / ".local/share/npm-global/bin", h / ".npm-global/bin", h / ".opencode/bin",
           h / ".bun/bin", h / ".volta/bin", Path("/usr/local/bin")]
    if IS_WIN:
        out += [Path(os.environ.get("APPDATA", "")) / "npm", h / "AppData/Roaming/npm"]
    nvm = h / ".nvm/versions/node"
    if nvm.is_dir():
        out += sorted(nvm.glob("*/bin"), reverse=True)
    return [str(d) for d in out if d.is_dir()]


def _env():
    """PATH con le cartelle dove npm/opencode mettono i programmi (il servizio di NEXUS ha un PATH corto)."""
    env = dict(os.environ)
    parts = env.get("PATH", "").split(os.pathsep)
    env["PATH"] = os.pathsep.join(parts + [d for d in _extra_dirs() if d not in parts])
    env.pop("CLAUDECODE", None)               # NEXUS avviato da dentro Claude Code: l'agente non deve crederlo
    return env


def which(name):
    return shutil.which(name, path=_env()["PATH"])


def available():
    """Agenti utilizzabili: {nome: {"label", "ready", "note"}}."""
    out = {}
    for k, a in AGENTS.items():
        cli = which(a["cli"])
        ready = bool(which(a["cmd"][0]))
        note = "" if ready else (f"manca {a['cli']}" if not cli else
                                 "lo preparo al primo uso" if a["npm"] and which("npm") else f"manca {a['cmd'][0]}")
        out[k] = {"label": a["label"], "ready": ready or bool(cli and a["npm"] and which("npm")), "note": note}
    return out


def agent_key(name):
    n = re.sub(r"\s+", " ", (name or "").lower()).strip()
    if n in AGENTS:
        return n
    for alias, k in ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", n):
            return k
    return None


def install(key, progress=None):
    """Installa l'adattatore ACP di Claude o Codex con npm. (ok, messaggio)"""
    a = AGENTS[key]
    if which(a["cmd"][0]):
        return True, "già pronto"
    if not a["npm"]:
        return False, f"installa prima {a['cli']}"
    if not which(a["cli"]):
        return False, f"installa prima {a['label']} ({a['cli']}) e fai il login"
    npm = which("npm")
    if not npm:
        return False, "manca npm (Node.js): serve per collegare " + a["label"]
    if progress:
        progress(f"Preparo il collegamento con {a['label']}…")
    try:
        r = subprocess.run([npm, "install", "-g", a["npm"]], capture_output=True, text=True, timeout=600, env=_env())
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    if r.returncode != 0 or not which(a["cmd"][0]):
        return False, (r.stderr or r.stdout or "npm non è riuscito")[-300:]
    return True, "installato"


# ------------------------------------------------------------------ progetti
_proj_cache = {"t": 0, "list": []}


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def projects(refresh=False):
    """Cartelle con git nella home (fino a 3 livelli), le usate di recente prima: [{"name", "path"}]."""
    if not refresh and time.time() - _proj_cache["t"] < 120:
        return _proj_cache["list"]
    found = []

    def walk(d, depth):
        try:
            entries = list(os.scandir(d))
        except OSError:
            return
        if any(e.name == ".git" for e in entries):
            found.append(Path(d))
            return
        if depth >= 3:
            return
        for e in entries:
            try:
                ok = e.is_dir(follow_symlinks=False)
            except OSError:
                ok = False
            if ok and not e.name.startswith(".") and e.name not in SKIP_DIRS:
                walk(e.path, depth + 1)

    walk(Path.home(), 0)

    def mtime(p):
        try:
            return (p / ".git").stat().st_mtime
        except OSError:
            return 0
    found.sort(key=mtime, reverse=True)
    _proj_cache.update(t=time.time(), list=[{"name": p.name, "path": str(p)} for p in found])
    return _proj_cache["list"]


def find_project(name):
    """Cartella da un nome ("nexus", "dama gpu") o da un percorso. None se non la trova."""
    if not name or not name.strip():
        return None
    p = Path(os.path.expandvars(name.strip())).expanduser()
    if p.is_absolute() and p.is_dir():
        return str(p)
    if (Path.home() / name.strip()).is_dir():
        return str(Path.home() / name.strip())
    q = _norm(name)
    if not q:
        return None
    words = [_norm(w) for w in re.split(r"[\s_\-/]+", name) if len(w) > 2]
    best, score = None, 0
    for pr in projects():
        n = _norm(pr["name"])
        if n == q:
            s = 100
        elif n.startswith(q) or (q.startswith(n) and len(n) > 3):
            s = 80
        elif q in n:
            s = 60
        elif words and all(w in _norm(pr["path"]) for w in words):
            s = 40
        else:
            s = 0
        if s > score:
            best, score = pr["path"], s
    return best


# ------------------------------------------------------------------ ACP
class AcpError(Exception):
    pass


class Acp:
    """Un agente acceso: processo + JSON-RPC su stdio."""

    def __init__(self, cmd, cwd, on_notify, on_request, on_exit):
        self.on_notify, self.on_request, self.on_exit = on_notify, on_request, on_exit
        exe = which(cmd[0]) or cmd[0]
        kw = {"creationflags": 0x08000000} if IS_WIN else {"start_new_session": True}
        self.p = subprocess.Popen([exe, *cmd[1:]], cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=_env(), text=True, encoding="utf-8", errors="replace",
                                  bufsize=1, **kw)
        self.lock = threading.Lock()
        self.n = 0
        self.waiting = {}
        self.err = collections.deque(maxlen=30)
        self.closed = False
        threading.Thread(target=self._read, daemon=True, name="acp-out").start()
        threading.Thread(target=self._read_err, daemon=True, name="acp-err").start()

    def _send(self, obj):
        data = json.dumps(obj, ensure_ascii=False) + "\n"
        with self.lock:
            try:
                self.p.stdin.write(data)
                self.p.stdin.flush()
            except (OSError, ValueError) as e:
                raise AcpError(f"l'agente non risponde ({e})") from None

    def request(self, method, params, timeout=120):
        with self.lock:
            self.n += 1
            rid = self.n
            slot = [threading.Event(), None]
            self.waiting[rid] = slot
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        if not slot[0].wait(timeout):
            self.waiting.pop(rid, None)
            raise AcpError(f"{method}: nessuna risposta")
        msg = slot[1] or {}
        if "error" in msg:
            e = msg["error"] or {}
            raise AcpError(str(e.get("message") or e)[:300])
        return msg.get("result") or {}

    def notify(self, method, params):
        try:
            self._send({"jsonrpc": "2.0", "method": method, "params": params})
        except AcpError:
            pass

    def respond(self, rid, result=None, error=None):
        try:
            self._send({"jsonrpc": "2.0", "id": rid, **({"error": error} if error else {"result": result or {}})})
        except AcpError:
            pass

    def _read(self):
        for line in self.p.stdout:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                m = json.loads(line)
            except ValueError:
                continue
            try:
                if "method" in m and "id" in m:
                    self.on_request(m["id"], m["method"], m.get("params") or {})
                elif "method" in m:
                    self.on_notify(m["method"], m.get("params") or {})
                else:
                    slot = self.waiting.pop(m.get("id"), None)
                    if slot:
                        slot[1] = m
                        slot[0].set()
            except Exception as e:                     # un messaggio strano non deve fermare la lettura
                print("agenti: messaggio non gestito:", e)
        self.closed = True
        for slot in list(self.waiting.values()):
            slot[1] = {"error": {"message": self.last_error() or "l'agente si è chiuso"}}
            slot[0].set()
        self.waiting.clear()
        self.on_exit()

    def _read_err(self):
        for line in self.p.stderr:
            if line.strip():
                self.err.append(line.rstrip()[:300])

    def last_error(self):
        lines = [x for x in self.err if re.search(r"error|errore|fail|denied|not found|login|auth", x, re.I)]
        return (lines or list(self.err) or [""])[-1]

    def close(self):
        if self.p.poll() is not None:
            return
        try:
            self.p.stdin.close()
        except OSError:
            pass
        try:
            self.p.wait(2)
            return
        except subprocess.TimeoutExpired:
            pass
        try:
            if IS_WIN:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.p.pid)], capture_output=True, timeout=10,
                               creationflags=0x08000000)
            else:
                os.killpg(self.p.pid, 15)
                try:
                    self.p.wait(3)
                except subprocess.TimeoutExpired:
                    os.killpg(self.p.pid, 9)
        except (OSError, subprocess.SubprocessError):
            self.p.kill()


# ------------------------------------------------------------------ lavori
def _short(s, n):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n - 1] + "…"


def speakable(text, limit=300):
    """Il messaggio dell'agente detto a voce: niente codice, niente markdown, poche frasi."""
    t = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"https?://\S+", "un link", t)
    t = re.sub(r"[*_#>|]+", " ", t)
    t = re.sub(r"^\s*[-•]\s*", "", t, flags=re.M)
    t = " ".join(t.split())
    if len(t) <= limit:
        return t
    cut = t[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return (cut[:end + 1] if end > limit // 3 else cut.rsplit(" ", 1)[0] + "…").strip()


def asks_question(text):
    t = re.sub(r"```.*?```", "", text or "", flags=re.S).strip().rstrip("*_` \n")
    return t.endswith("?") or bool(re.search(r"\?\s*(\n\s*([-•]|\d+[.)]).*)+$", t))


class Job:
    def __init__(self, jid, key, cwd, task, source):
        a = AGENTS[key]
        self.id, self.key, self.label, self.cwd, self.task, self.source = jid, key, a["label"], cwd, task, source
        self.folder = Path(cwd).name
        self.title = _short(task, 80)
        self.status = "starting"     # starting | idle | working | permission | question | done | error | stopped
        self.created = self.updated = time.time()
        self.log = collections.deque(maxlen=200)
        self.tools = {}                   # toolCallId → voce del registro
        self.buf = []                     # pezzi del messaggio che l'agente sta scrivendo
        self.last = ""                    # ultimo messaggio intero dell'agente
        self.pending = None               # permesso che aspetta una risposta
        self.queue = []                   # messaggi da mandare quando finisce il turno
        self.acp = None
        self.session = None
        self.error = ""
        self.steps = 0
        self.nperm = 0
        self.lock = threading.RLock()

    def add(self, what, text, **extra):
        e = {"t": what, "text": text, "at": round(time.time()), **extra}
        self.log.append(e)
        self.updated = time.time()
        return e

    def flush(self):
        """Il messaggio scritto a pezzi diventa una voce del registro."""
        text = "".join(self.buf).strip()
        self.buf = []
        if text:
            self.last = text
            self.add("agent", text)
        return text

    def live(self):
        return bool(self.acp and not self.acp.closed)

    def public(self, full=False):
        p = self.pending
        d = {"id": self.id, "agent": self.key, "label": self.label, "folder": self.folder, "cwd": self.cwd,
             "title": self.title, "task": _short(self.task, 300), "status": self.status, "source": self.source,
             "last": _short(self.last, 700), "error": self.error, "steps": self.steps,
             "created": round(self.created), "updated": round(self.updated),
             "pending": None if not p else {k: p[k] for k in ("id", "title", "kind", "detail", "danger", "always")}}
        if full:
            d["log"] = list(self.log)[-120:]
            d["last"] = self.last[-6000:]
        return d


class Manager:
    """Tutti i lavori. on_event(job, kind, data) avvisa NEXUS (voce, notch); il gateway legge list() e wait()."""

    def __init__(self, cfg, on_event=None):
        self.cfg = cfg
        self.on_event = on_event
        self.jobs = collections.OrderedDict()
        self.lock = threading.RLock()
        self.seq = 0
        self.cond = threading.Condition()
        self.events = collections.deque(maxlen=300)
        self.count = 0
        threading.Thread(target=self._janitor, daemon=True, name="agents-janitor").start()

    # ---------- eventi
    def _event(self, job, etype, **data):
        with self.cond:
            self.seq += 1
            self.events.append({**data, "seq": self.seq, "job": job.id, "label": job.label, "folder": job.folder,
                                "type": etype, "at": round(time.time())})
            self.cond.notify_all()
        if self.on_event:
            try:
                self.on_event(job, etype, data)
            except Exception as e:
                print("agenti: evento non gestito:", e)

    def wait(self, since, timeout=25.0):
        """Attesa lunga per telefono e orologio: torna appena c'è qualcosa dopo `since` (o allo scadere)."""
        end = time.time() + max(0.0, min(timeout, 55.0))
        with self.cond:
            while self.seq <= since and time.time() < end:
                self.cond.wait(max(0.05, end - time.time()))
            ev = [e for e in self.events if e["seq"] > since]
            seq = self.seq
        return {"seq": seq, "events": ev[-50:], "jobs": self.list()}

    # ---------- lettura
    def list(self):
        with self.lock:
            return [j.public() for j in reversed(self.jobs.values())]

    def get(self, ref):
        """Un lavoro da id ("c1"), da agente ("claude": il più recente) o da cartella. Vuoto: quello che aspetta te."""
        with self.lock:
            jobs = list(reversed(self.jobs.values()))
        if not jobs:
            return None
        r = (ref or "").strip().lower()
        if not r:
            waiting = [j for j in jobs if j.pending] or [j for j in jobs if j.status == "question"]
            return (waiting or jobs)[0]
        for j in jobs:
            if j.id == r:
                return j
        key = agent_key(r)
        cand = [j for j in jobs if (key and j.key == key) or (_norm(r) and _norm(r) in _norm(j.folder))]
        cand.sort(key=lambda j: (j.pending is None, j.status != "question"))
        live = [j for j in cand if j.status not in ("stopped", "error")]
        return (live or cand or [None])[0]

    def summary(self):
        """Per il cervello: i lavori aperti in una riga ciascuno (vuoto se non ce ne sono)."""
        rows = []
        for j in self.list()[:8]:
            if j["status"] in ("stopped", "error") and time.time() - j["updated"] > 900:
                continue
            what = {"starting": "si avvia", "idle": "pronto", "working": "lavora", "question": "ti ha fatto una domanda",
                    "done": "ha finito", "error": "errore: " + j["error"], "stopped": "fermato"}.get(j["status"], j["status"])
            if j["pending"]:
                what = "aspetta il permesso per: " + j["pending"]["title"]
            rows.append(f"- {j['id']} {j['label']} in {j['folder']} ({_short(j['title'], 60)}): {what}")
        return "\n".join(rows)

    # ---------- azioni
    def start(self, agent, folder, task, source="pc", progress=None):
        key = agent_key(agent)
        if not key:
            raise ValueError(f"Non conosco l'agente '{agent}': scegli tra Claude, Codex, Gemini, opencode")
        if not (task or "").strip():
            raise ValueError("Manca cosa deve fare l'agente")
        cwd = find_project(folder) if folder else None
        if not cwd:
            near = ", ".join(p["name"] for p in projects()[:10])
            raise ValueError(f"Non trovo il progetto '{folder}'. Progetti che conosco: {near}")
        if not which(AGENTS[key]["cmd"][0]):
            ok, msg = install(key, progress)
            if not ok:
                raise ValueError(f"{AGENTS[key]['label']} non è pronto: {msg}")
        with self.lock:
            self.count += 1
            job = Job(f"{AGENTS[key]['letter']}{self.count}", key, cwd, task.strip(), source)
            self.jobs[job.id] = job
            for old in list(self.jobs.values()):          # la lista tiene gli ultimi 30 lavori
                if len(self.jobs) <= 30:
                    break
                if not old.live():
                    self.jobs.pop(old.id, None)
        self._make_room(job)
        job.add("you", job.task)
        self._event(job, "start")
        threading.Thread(target=self._boot, args=(job,), daemon=True, name=f"agent-{job.id}").start()
        return job

    def _make_room(self, job):
        with self.lock:
            live = [j for j in self.jobs.values() if j is not job and j.live()]
        idle = sorted((j for j in live if j.status in ("done", "question", "error", "stopped")), key=lambda j: j.updated)
        while len(live) >= MAX_LIVE and idle:
            j = idle.pop(0)
            live.remove(j)
            j.acp.close()

    def _boot(self, job):
        a = AGENTS[job.key]
        try:
            job.acp = Acp(a["cmd"], job.cwd, lambda m, p: self._notify(job, m, p),
                          lambda rid, m, p: self._request(job, rid, m, p), lambda: self._exited(job))
            job.acp.request("initialize", {
                "protocolVersion": 1,
                "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False},
                "clientInfo": {"name": "nexus", "title": "NEXUS", "version": _version()}}, timeout=90)
            res = job.acp.request("session/new", {"cwd": job.cwd, "mcpServers": []}, timeout=180)
            job.session = res.get("sessionId")
            modes = [m.get("id") for m in (res.get("modes") or {}).get("availableModes", [])]
            # Claude e Gemini: modalità in cui ogni permesso passa da NEXUS (poi decide la regola agents_policy)
            if job.key in ("claude", "gemini") and "default" in modes:
                try:
                    job.acp.request("session/set_mode", {"sessionId": job.session, "modeId": "default"}, timeout=30)
                except AcpError as e:
                    print("agenti: modalità non cambiata:", e)
        except Exception as e:
            err = str(e)
            if job.acp:
                err = job.acp.last_error() or err
                job.acp.close()
            if re.search(r"auth|login|log in|credential|api key|unauthor", err, re.I):
                err = f"{job.label} vuole il login: apri '{a['cli']}' nel terminale una volta e accedi"
            if job.status != "stopped":
                self._fail(job, err)
            return
        with job.lock:
            if job.status == "stopped":
                job.acp.close()
                return
            job.status = "idle"
        self._prompt(job, job.task)

    def _prompt(self, job, text):
        with job.lock:
            if job.status in ("working", "permission", "starting"):
                job.queue.append(text)
                return
            job.status = "working"
            job.error = ""
            job.updated = time.time()
        self._event(job, "working")
        threading.Thread(target=self._turn, args=(job, text), daemon=True, name=f"turn-{job.id}").start()

    def _turn(self, job, text):
        try:
            res = job.acp.request("session/prompt", {"sessionId": job.session,
                                                     "prompt": [{"type": "text", "text": text}]}, timeout=8 * 3600)
            reason = res.get("stopReason", "end_turn")
        except AcpError as e:
            with job.lock:
                job.flush()
                stopped = job.status in ("stopped", "error")
            if not stopped:
                self._fail(job, str(e))
            return
        with job.lock:
            msg = job.flush()
            if job.status == "stopped":
                return
            job.pending = None
            if reason == "cancelled":
                job.status = "stopped"
            elif reason == "refusal":
                job.status, job.error = "error", f"{job.label} si è rifiutato"
            else:
                job.status = "question" if asks_question(msg or job.last) else "done"
            if reason == "max_tokens":
                job.add("info", "risposta tagliata (troppo lunga)")
            nxt = job.queue.pop(0) if job.queue and job.status in ("done", "question") else None
            last, status = job.last, job.status
        self._event(job, "turn_end", status=status, text=_short(last, 1500), queued=bool(nxt))
        if nxt:
            self._prompt(job, nxt)

    def _fail(self, job, err):
        with job.lock:
            job.status, job.error = "error", _short(err, 400)
            job.pending = None
            job.add("info", job.error)
        self._event(job, "error", text=job.error)

    def _exited(self, job):
        with job.lock:
            ev = job.status in ("working", "permission")
            if ev:
                err = (job.acp.last_error() if job.acp else "") or f"{job.label} si è chiuso"
                job.status, job.error, job.pending = "error", _short(err, 400), None
                job.add("info", job.error)
        if ev:
            self._event(job, "error", text=job.error)

    def _find(self, ref):
        job = ref if isinstance(ref, Job) else self.get(ref)
        if not job:
            raise ValueError("Non c'è nessun agente con quel nome")
        return job

    def send(self, ref, text, source="pc"):
        """Un messaggio all'agente (risposta a una domanda o nuove istruzioni). Se lavora, va in coda."""
        job = self._find(ref)
        if not (text or "").strip():
            raise ValueError("Messaggio vuoto")
        text = text.strip()
        if not job.live() and job.status != "starting":      # l'agente era spento: riparte nella stessa cartella
            return self.start(job.key, job.cwd, f"(Riprendo un lavoro di prima: {job.title})\n\n{text}", source)
        with job.lock:
            if job.pending:                            # scrivere mentre chiede un permesso = "no, fai così"
                self._reply(job, "no")
            job.add("you", text)
            busy = job.status in ("working", "permission", "starting")
            if busy:
                job.queue.append(text)
        if busy:
            self._event(job, "queued", text=_short(text, 200))
        else:
            self._prompt(job, text)
        return job

    def stop(self, ref):
        job = self._find(ref)
        with job.lock:
            pend, job.pending = job.pending, None
            job.status = "stopped"
            job.queue.clear()
            job.add("info", "fermato")
        if job.live():
            if pend:
                job.acp.respond(pend["rid"], {"outcome": {"outcome": "cancelled"}})
            if job.session:
                job.acp.notify("session/cancel", {"sessionId": job.session})
            threading.Timer(5, job.acp.close).start()
        self._event(job, "stopped")
        return job

    def stop_all(self):
        for j in list(self.jobs.values()):
            if j.status not in ("stopped", "error"):
                self.stop(j)

    def answer(self, ref, choice, source="pc", perm_id=None):
        """choice: yes | always | no. A voce i comandi pericolosi non si approvano (serve il tasto)."""
        if choice not in ("yes", "always", "no"):
            raise ValueError("Risposta: yes, always o no")
        job = self._find(ref)
        with job.lock:
            p = job.pending
            if not p or (perm_id and p["id"] != perm_id):
                raise ValueError(f"{job.label} non sta aspettando un permesso")
            if choice != "no" and p["danger"] and source == "voice":
                raise PermissionError("È un comando pericoloso: si conferma solo col tasto (notch, telefono o orologio)")
            self._reply(job, choice)
        self._event(job, "answered", choice=choice, source=source)
        return job

    def _reply(self, job, choice):
        p = job.pending
        if not p:
            return
        want = {"yes": ["allow_once"], "always": ["allow_always", "allow_once"],
                "no": ["reject_once", "reject_always"]}[choice]
        opt = next((o for k in want for o in p["options"] if o.get("kind") == k), None)
        result = {"outcome": {"outcome": "selected", "optionId": opt["optionId"]}} if opt \
            else {"outcome": {"outcome": "cancelled"}}
        job.pending = None
        job.status = "working"
        job.add("perm", f"{p['title']}: " + {"yes": "sì", "always": "sì, sempre", "no": "no"}[choice])
        job.acp.respond(p["rid"], result)

    # ---------- messaggi dall'agente
    def _notify(self, job, method, params):
        if method != "session/update":
            return
        u = params.get("update") or {}
        kind = u.get("sessionUpdate")
        ev = None
        with job.lock:
            if kind == "agent_message_chunk":
                c = u.get("content") or {}
                if c.get("type") == "text":
                    job.buf.append(c.get("text", ""))
                return
            if kind == "session_info_update" and u.get("title"):
                job.title = _short(u["title"], 80)
                ev = ("title", {})
            elif kind == "plan":
                entries = u.get("entries") or []
                done = sum(1 for e in entries if e.get("status") == "completed")
                job.add("plan", f"piano: {done}/{len(entries)}",
                        entries=[_short(e.get("content"), 120) for e in entries][:12])
                ev = ("step", {"text": f"piano {done}/{len(entries)}"})
            elif kind in ("tool_call", "tool_call_update"):
                tid = u.get("toolCallId") or ""
                e = job.tools.get(tid)
                if e is None:
                    job.flush()
                    e = job.add("tool", "", kind=u.get("kind") or "other", status="pending")
                    job.tools[tid] = e
                    if len(job.tools) > 400:
                        job.tools.pop(next(iter(job.tools)))
                    job.steps += 1
                title = u.get("title")
                raw = u.get("rawInput") if isinstance(u.get("rawInput"), dict) else {}
                if raw.get("command") and (not title or title in ("Terminal", "Bash")):
                    c = raw["command"]
                    title = c if isinstance(c, str) else " ".join(map(str, c))
                if title and (title != "Terminal" or not e["text"]):
                    e["text"] = _short(title, 160)
                if not e["text"]:
                    e["text"] = u.get("kind") or "strumento"
                if u.get("kind"):
                    e["kind"] = u["kind"]
                if u.get("status"):
                    e["status"] = u["status"]
                job.updated = time.time()
                if kind == "tool_call" or u.get("status") in ("in_progress", "completed", "failed"):
                    ev = ("step", {"text": e["text"], "status": e["status"]})
        if ev:
            self._event(job, ev[0], **ev[1])

    def _request(self, job, rid, method, params):
        if method != "session/request_permission":
            job.acp.respond(rid, error={"code": -32601, "message": f"NEXUS non gestisce {method}"})
            return
        tc = params.get("toolCall") or {}
        raw = tc.get("rawInput") if isinstance(tc.get("rawInput"), dict) else {}
        kind = tc.get("kind") or "other"
        cmd = raw.get("command") or raw.get("cmd") or ""
        if isinstance(cmd, list):
            cmd = " ".join(map(str, cmd))
        paths = [loc.get("path") for loc in tc.get("locations") or [] if loc.get("path")]
        for k in ("file_path", "path", "notebook_path"):
            if isinstance(raw.get(k), str):
                paths.append(raw[k])
        for c in tc.get("content") or []:
            if c.get("type") == "diff" and c.get("path"):
                paths.append(c["path"])
        title = tc.get("title") or tc.get("name") or kind
        if cmd and title in ("Terminal", "Bash", kind):
            title = cmd
        detail = cmd or ", ".join(dict.fromkeys(self._rel(job, p) for p in paths))
        danger = bool(DANGER.search(f"{cmd} {title}"))
        options = params.get("options") or []
        auto = self._policy(job, kind, paths, danger)
        with job.lock:
            job.flush()
            if auto:
                opt = next((o for o in options if o.get("kind") == "allow_once"), None) or \
                    next((o for o in options if o.get("kind") == "allow_always"), None)
                if opt:
                    job.acp.respond(rid, {"outcome": {"outcome": "selected", "optionId": opt["optionId"]}})
                    job.add("perm", f"{_short(title, 120)}: sì (regola)", auto=True)
                    return
            if job.status == "stopped":
                job.acp.respond(rid, {"outcome": {"outcome": "cancelled"}})
                return
            if job.pending:                            # due richieste insieme: la vecchia resta senza risposta → no
                self._reply(job, "no")
            job.nperm += 1
            job.pending = {"id": f"{job.id}p{job.nperm}", "rid": rid, "title": _short(title, 200), "kind": kind,
                           "detail": _short(detail, 400), "danger": danger, "options": options,
                           "always": any(o.get("kind") == "allow_always" for o in options)}
            job.status = "permission"
            job.updated = time.time()
            pub = {k: job.pending[k] for k in ("id", "title", "kind", "detail", "danger", "always")}
        self._event(job, "permission", **pub)

    @staticmethod
    def _rel(job, p):
        try:
            return str(Path(p).resolve().relative_to(Path(job.cwd).resolve()))
        except (ValueError, OSError):
            return p

    @staticmethod
    def _inside(job, paths):
        if not paths:
            return False
        root = Path(job.cwd).resolve()
        for p in paths:
            try:
                q = Path(p) if Path(p).is_absolute() else Path(job.cwd) / p
                rel = q.resolve().relative_to(root)
            except (ValueError, OSError):
                return False
            if ".git" in rel.parts:
                return False
        return True

    def _policy(self, job, kind, paths, danger):
        """True = la regola approva da sola. I comandi pericolosi mai."""
        if danger:
            return False
        if kind in READ_KINDS:
            return True
        policy = self.cfg.get("agents_policy", "edits")
        if policy == "all":
            return True
        return policy == "edits" and kind == "edit" and self._inside(job, paths)

    def _janitor(self):
        while True:
            time.sleep(300)
            now = time.time()
            for j in list(self.jobs.values()):
                if j.live() and j.status in ("done", "question", "error", "stopped") and now - j.updated > IDLE_CLOSE:
                    j.acp.close()


def handle(m, cfg, method, path, query, body=b""):
    """Le richieste /nexus/agents… di telefono e orologio → (codice HTTP, risposta JSON).
    La usano il gateway di NEXUS e il proxy della API key (PC senza NEXUS). body = byte del POST."""
    path = path.rstrip("/")
    try:
        if method == "GET":
            if path == "/nexus/agents":
                return 200, {"ok": True, "agents": available(), "jobs": m.list(), "seq": m.seq,
                             "policy": (cfg or {}).get("agents_policy", "edits")}
            if path == "/nexus/agents/wait":
                return 200, {"ok": True, **m.wait(int(query.get("since") or 0), float(query.get("timeout") or 25))}
            if path == "/nexus/agents/job":
                job = m.get(query.get("id", ""))
                if not job:
                    return 404, {"ok": False, "error": "lavoro non trovato"}
                return 200, {"ok": True, "job": job.public(full=True)}
            if path == "/nexus/agents/projects":
                return 200, {"ok": True, "projects": projects()[:60]}
            return 404, {"ok": False, "error": "non c'è"}
        try:
            req = json.loads(body or b"{}")
        except ValueError:
            req = {}
        src = str(req.get("from") or "phone")[:10]
        if path == "/nexus/agents/start":
            job = m.start(req.get("agent", ""), req.get("folder", ""), req.get("task", ""), src)
        elif path == "/nexus/agents/send":
            job = m.send(req.get("id", ""), req.get("text", ""), src)
        elif path == "/nexus/agents/answer":
            job = m.answer(req.get("id", ""), req.get("choice", "no"), source="voice" if req.get("voice") else "button",
                           perm_id=req.get("perm") or None)
        elif path == "/nexus/agents/stop":
            job = m.stop(req.get("id", ""))
        else:
            return 404, {"ok": False, "error": "non c'è"}
        return 200, {"ok": True, "job": job.public()}
    except (ValueError, PermissionError) as e:
        return 400, {"ok": False, "error": str(e)[:400]}
    except Exception as e:
        return 500, {"ok": False, "error": str(e)[:400]}


def _version():
    try:
        from . import __version__
        return __version__
    except ImportError:
        return "0"
