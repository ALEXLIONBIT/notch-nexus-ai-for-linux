"""Provider del "cervello": Ollama (locale, in rete o via Tailscale) oppure API compatibili OpenAI
(OpenAI, OpenRouter, Groq, Gemini, Anthropic, LM Studio, vLLM, llama.cpp…).

Formato interno dei messaggi (neutro):
  {"role": "system"|"user"|"assistant"|"tool", "content": str,
   "images": [path]?,                                   # solo user
   "tool_calls": [{"id", "name", "arguments": dict}]?,  # solo assistant
   "tool_call_id": str?, "name": str?}                  # solo tool
"""
import base64
import ipaddress
import json
import uuid
from urllib.parse import urlparse

# preset mostrati nella UI quando aggiungi un provider
PRESETS = {
    "ollama":     {"label": "Ollama (questo PC, rete o Tailscale)", "kind": "ollama",
                   "base_url": "http://127.0.0.1:11434", "model": "qwen3.5:4b", "needs_key": False},
    "openai":     {"label": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1",
                   "model": "gpt-4.1-mini", "needs_key": True},
    "openrouter": {"label": "OpenRouter", "kind": "openai", "base_url": "https://openrouter.ai/api/v1",
                   "model": "qwen/qwen3-vl-30b-a3b-instruct", "needs_key": True},
    "groq":       {"label": "Groq", "kind": "openai", "base_url": "https://api.groq.com/openai/v1",
                   "model": "meta-llama/llama-4-scout-17b-16e-instruct", "needs_key": True},
    "gemini":     {"label": "Google Gemini", "kind": "openai",
                   "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
                   "model": "gemini-2.5-flash", "needs_key": True},
    "anthropic":  {"label": "Anthropic (Claude)", "kind": "openai", "base_url": "https://api.anthropic.com/v1/",
                   "model": "claude-haiku-5-5", "needs_key": True},
    "lmstudio":   {"label": "LM Studio / server OpenAI in rete", "kind": "openai",
                   "base_url": "http://192.168.1.10:1234/v1", "model": "", "needs_key": False},
    "custom":     {"label": "Personalizzato (compatibile OpenAI)", "kind": "openai",
                   "base_url": "", "model": "", "needs_key": False},
}

DEFAULT_PROVIDER = {"id": "local", "name": "Ollama su questo PC", "preset": "ollama", "kind": "ollama",
                    "base_url": "http://127.0.0.1:11434", "api_key": "", "model": "qwen3.5:4b"}


class Cancelled(Exception):
    pass


def mask(key):
    return "" if not key else (key[:3] + "…" + key[-4:] if len(key) > 10 else "•••")


def public(p):
    """Provider senza la chiave in chiaro (da mandare alla UI)."""
    q = dict(p)
    q["api_key_hint"] = mask(p.get("api_key", ""))
    q.pop("api_key", None)
    return q


def self_hosted(url):
    """Un server dell'utente (questo PC, rete di casa, Tailscale) e non un servizio a pagamento."""
    host = urlparse(url or "").hostname or ""
    if host == "localhost" or host.endswith((".local", ".lan", ".ts.net")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip in ipaddress.ip_network("100.64.0.0/10")


def _no_images(msgs):
    """Per i modelli senza vista: le immagini si tolgono e si dice perché."""
    return [{**{k: v for k, v in m.items() if k != "images"},
             "content": (m.get("content") or "") + " (questo modello non vede le immagini: usa i testi "
                        "letti, e se non bastano dillo all'utente)"} if m.get("images") else m for m in msgs]


def _img_b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


# ---------------------------------------------------------------- Ollama

class OllamaProvider:
    def __init__(self, p, opts):
        import ollama
        self.ollama = ollama
        self.p, self.opts = p, opts
        headers = {"Authorization": f"Bearer {p['api_key']}"} if p.get("api_key") else None
        self.client = ollama.Client(host=p["base_url"].rstrip("/"), timeout=120, headers=headers)

    def _convert(self, msgs):
        out = []
        for m in msgs:
            if m["role"] == "assistant":
                o = {"role": "assistant", "content": m.get("content", "")}
                if m.get("tool_calls"):
                    o["tool_calls"] = [{"function": {"name": c["name"], "arguments": c["arguments"]}}
                                       for c in m["tool_calls"]]
                out.append(o)
            elif m["role"] == "tool":
                out.append({"role": "tool", "content": m["content"], "tool_name": m.get("name", "")})
            else:
                o = {"role": m["role"], "content": m.get("content", "")}
                if m.get("images"):
                    o["images"] = m["images"]
                out.append(o)
        return out

    status = None            # callback(testo) per dire cosa succede (lo imposta il cervello)

    def chat(self, msgs, tools, is_cancelled):
        # Ollama su questo PC: rispetta il vigile della GPU (niente chat mentre si crea un'immagine)
        local = any(h in self.p["base_url"] for h in ("127.0.0.1", "localhost"))
        if not local:
            return self._chat(msgs, tools, is_cancelled)
        from . import gpu, llamacpp
        model = self.p["model"]
        if llamacpp.wants(model, self.opts):           # modello che Ollama non regge: va su llama.cpp
            return llamacpp.chat(model, msgs, tools, is_cancelled, self.opts, self.status)
        if llamacpp.running_model():                   # la scheda video torna a Ollama
            llamacpp.stop()
        gpu.llm_begin()
        try:
            return self._chat(msgs, tools, is_cancelled)
        except Cancelled:
            raise
        except Exception as e:
            if not llamacpp.is_load_error(e):
                raise
            err = e
            if self.opts.get("num_gpu") is not None:       # non ci stava tutto in GPU: lascia decidere a Ollama
                print("il modello non sta tutto sulla scheda video:", str(e)[:150])
                self.opts = {k: v for k, v in dict(self.opts).items() if k != "num_gpu"}
                try:
                    return self._chat(msgs, tools, is_cancelled)
                except Cancelled:
                    raise
                except Exception as e2:
                    err = e2
        finally:
            gpu.llm_end()
        print(f"Ollama non riesce a far girare {model}: {str(err)[:200]} → provo con llama.cpp")
        if self.status:
            self.status(f"Ollama non regge {model}: lo provo con llama.cpp")
        res = llamacpp.chat(model, msgs, tools, is_cancelled, self.opts, self.status)
        llamacpp.remember(model, self.opts)            # funziona: la prossima volta va subito lì
        return res

    _vision = {}             # modello -> vede le immagini?

    def _sees(self):
        model = self.p["model"]
        if model not in self._vision:
            try:
                self._vision[model] = "vision" in (self.client.show(model).capabilities or ["vision"])
            except Exception:
                return True
        return self._vision[model]

    def _options(self):
        opts = {"num_ctx": int(self.opts.get("num_ctx", 16384)), "temperature": 0.3}
        if self.opts.get("num_gpu") is not None:     # es. 99 = tutto sulla scheda video (molto più veloce se ci sta)
            opts["num_gpu"] = int(self.opts["num_gpu"])
        return opts

    def warm(self):
        """Carica il modello prima che serva, con le stesse opzioni della chat (altrimenti lo ricaricherebbe)."""
        self.client.generate(model=self.p["model"], prompt="", options=self._options(), keep_alive="30m")

    def _chat(self, msgs, tools, is_cancelled):
        if any(m.get("images") for m in msgs) and not self._sees():     # es. MiniCPM: solo testo
            msgs = _no_images(msgs)
        kw = dict(model=self.p["model"], messages=self._convert(msgs), tools=tools, options=self._options(),
                  keep_alive="30m", stream=True)
        try:
            stream = self.client.chat(think=False, **kw)
        except (self.ollama.ResponseError, TypeError):
            stream = self.client.chat(**kw)
        content, calls = "", []
        for part in stream:
            if is_cancelled():
                raise Cancelled()
            content += part.message.content or ""
            for c in part.message.tool_calls or []:
                calls.append({"id": "call_" + uuid.uuid4().hex[:8], "name": c.function.name,
                              "arguments": dict(c.function.arguments or {})})
        return content, calls

    def list_models(self):
        return sorted(m.model for m in self.client.list().models)


# ---------------------------------------------------------------- OpenAI-compatibile

class OpenAIProvider:
    def __init__(self, p, opts):
        from openai import OpenAI
        self.p = p
        self.client = OpenAI(base_url=p["base_url"], api_key=p.get("api_key") or "nessuna-chiave", timeout=120)

    def _convert(self, msgs):
        out = []
        for m in msgs:
            if m["role"] == "assistant":
                o = {"role": "assistant", "content": m.get("content") or ""}
                if m.get("tool_calls"):
                    o["tool_calls"] = [{"id": c["id"], "type": "function",
                                        "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])}}
                                       for c in m["tool_calls"]]
                out.append(o)
            elif m["role"] == "tool":
                out.append({"role": "tool", "tool_call_id": m.get("tool_call_id", ""), "content": m["content"]})
            elif m.get("images"):
                parts = [{"type": "text", "text": m.get("content", "")}]
                for path in m["images"]:
                    parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{_img_b64(path)}"}})
                out.append({"role": m["role"], "content": parts})
            else:
                out.append({"role": m["role"], "content": m.get("content", "")})
        return out

    _blind = set()           # (server, modello) che rifiutano le immagini

    def warm(self, msgs, tools):
        """Fa caricare il modello e leggere istruzioni e strumenti, chiedendo una sola parola."""
        self.client.chat.completions.create(model=self.p["model"], messages=self._convert(msgs), tools=tools or None,
                                            temperature=0.3, max_tokens=1)

    def _create(self, msgs, tools):
        return self.client.chat.completions.create(
            model=self.p["model"], messages=self._convert(msgs), tools=tools or None,
            temperature=0.3, stream=True)

    def chat(self, msgs, tools, is_cancelled):
        key = (self.p["base_url"], self.p["model"])
        if key in self._blind:
            msgs = _no_images(msgs)
        try:
            stream = self._create(msgs, tools)
        except Exception as e:
            if "image input is not supported" not in str(e) or key in self._blind:
                raise
            self._blind.add(key)
            stream = self._create(_no_images(msgs), tools)
        content, acc = "", {}
        try:
            for chunk in stream:
                if is_cancelled():
                    raise Cancelled()
                if not chunk.choices:
                    continue
                d = chunk.choices[0].delta
                content += d.content or ""
                for tc in d.tool_calls or []:
                    slot = acc.setdefault(tc.index, {"id": "", "name": "", "args": ""})
                    if tc.id:
                        slot["id"] = tc.id
                    if tc.function and tc.function.name:
                        slot["name"] += tc.function.name
                    if tc.function and tc.function.arguments:
                        slot["args"] += tc.function.arguments
        finally:
            stream.close()
        calls = []
        for i in sorted(acc):
            s = acc[i]
            try:
                args = json.loads(s["args"]) if s["args"].strip() else {}
            except json.JSONDecodeError:
                args = {}
            calls.append({"id": s["id"] or "call_" + uuid.uuid4().hex[:8], "name": s["name"], "arguments": args})
        return content, calls

    def list_models(self):
        return sorted(m.id for m in self.client.models.list().data)

    def transcribe(self, wav_path, model):
        from . import i18n as _i18n
        with open(wav_path, "rb") as f:
            r = self.client.audio.transcriptions.create(model=model, file=f, language=_i18n.lang(_i18n._cfg))
        return r.text


def make(p, opts=None):
    # un indirizzo che finisce con /v1 è un'API in stile OpenAI anche se è stato salvato come "Ollama"
    is_ollama = p.get("kind") == "ollama" and not p.get("base_url", "").rstrip("/").endswith("/v1")
    return (OllamaProvider if is_ollama else OpenAIProvider)(p, opts or {})
