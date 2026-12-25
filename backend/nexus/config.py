"""Configurazione di NEXUS: valori di default + config.json modificabile dalla UI."""
import json
import threading
from pathlib import Path

import os

from .osys import IS_WIN

import sys

# ~/nexus; nell'app Windows impacchettata: la cartella dei file inclusi (voci, interfaccia)
ROOT = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
if IS_WIN:
    # la cartella del programma non è scrivibile: dati in %LOCALAPPDATA%, impostazioni in %APPDATA%
    DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "NEXUS"
    CACHE = DATA / "cache"
    CONFIG_FILE = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "NEXUS" / "config.json"
else:
    DATA = Path.home() / ".local/share/nexus"
    CACHE = Path.home() / ".cache/nexus"
    # AppImage: la cartella del programma è in sola lettura, le impostazioni vanno in ~/.config
    CONFIG_FILE = (Path.home() / ".config/nexus/config.json") if getattr(sys, "frozen", False) else ROOT / "config.json"
VOICES_DIR = DATA / "voices"

DEFAULTS = {
    "host": "127.0.0.1",
    "port": 8765,
    "user_name": "",
    "auto_mode": False,                  # True = niente conferme (resta il blocco dei comandi distruttivi)
    "browser": "",                       # id .desktop del browser ("" = quello di sistema)                     # come ti chiama il robot (opzionale)
    # cervello
    "ollama_host": "http://127.0.0.1:11434",
    "model": "qwen3.5:4b",               # entra tutto in una GPU da 6 GB
    "num_ctx": 16384,
    "light_tools": True,            # modello su questo PC: solo gli strumenti che servono alla richiesta (toolset.py)
    # llama.cpp: modelli che Ollama non sa far girare (li sposta qui da solo, vedi llamacpp.py)
    "llamacpp_models": [],
    "llamacpp_bin": "",                  # un llama-server tuo (vuoto = quello scaricato da NEXUS)
    "max_steps": 12,
    "screen_max_steps": 30,              # quando usa un'app passo per passo ne servono di più
    # controllo del PC
    "confirm_sensitive": True,           # inviare, cancellare, pagare, pubblicare si chiedono anche in Automode
    "takeover": True,                    # mouse mosso = aspetta, Esc due volte = stop
    "instant_commands": True,            # "apri Firefox", "scorri giù"… senza passare dal modello
    "memory_minutes": 5,
    # provider: dove gira il cervello (vedi providers.py). Vuoto = Ollama locale con "model".
    "providers": [],
    "provider": "local",
    # trascrizione: "local" (Whisper su questo PC) oppure "remote" (API del provider scelto)
    "stt_mode": "local",
    "stt_provider": "",
    "stt_remote_model": "whisper-1",
    # immagini: "local" = Z-Image-Turbo su questo PC, "brain" = un provider di Cervello, "custom" = indirizzo/modello a scelta
    "image_mode": "local",
    "image_provider": "",
    "image_service": "openai",
    "image_url": "",
    "image_key": "",
    "image_model": "",
    "image_res": 1024,                   # lato lungo dell'immagine: 1024 | 1536 | 2048
    "image_upscale": "none",             # none | 1080p | 1440p | 4k: upscaler AI (lo fa un server NEXUS, es. il PC con la API key)
    # video: "brain" = un provider di Cervello, "custom" = indirizzo/chiave/modello (es. il PC con LTX dietro la API key)
    "video_mode": "custom",
    "video_provider": "",
    "video_service": "nexus",
    "video_url": "",
    "video_key": "",
    "video_model": "",
    "video_res": "576",                  # 576 = 1024x576 (normale) | 448 = 768x448 (veloce)
    "video_upscale": "none",             # none | 1080p | 1440p
    "video_upscaler": "realesrgan",      # realesrgan (veloce) | seedvr2 (più bello, molto più lento)
    "video_transition": "cut",           # cut = parti attaccate | fade = dissolvenza fra le parti
    "video_fade": False,                 # dissolvenza dal nero all'inizio e verso il nero alla fine
    "video_format": "mp4",               # mp4 | whatsapp (720p leggero)
    # agenti di programmazione (agents.py): Claude Code, Codex, Gemini, opencode comandati da NEXUS
    "agents_policy": "edits",            # ask = chiede tutto | edits = modifiche nel progetto da sole | all = tutto tranne i pericolosi
    "agents_voice": True,                # NEXUS legge a voce permessi, domande e risultati degli agenti
    "agents_remote": True,               # telefono e orologio possono comandare gli agenti (gateway, solo i tuoi dispositivi)
    "warp_exit": False,                  # chi usa questo PC come exit node Tailscale esce da Cloudflare WARP (warp.py)
    "warp_self": False,                  # …e anche il traffico di questo PC (su Windows sempre)
    # orecchie
    "wake_word": "hey_jarvis",          # hey_jarvis | alexa | hey_mycroft | name (= chiamalo col suo nome)
    "agent_name": "Nexus",               # come si chiama l'agente (e, con wake_word "name", come lo svegli: "Ehi <nome>")
    "personality": "",
    "browser_mcp": True,                 # Playwright MCP: usa davvero il browser (serve Node.js)                   # come parla (testo libero, Personalizza → Personalità)
    "wake_sensitivity": "normal",        # normal | high: quanto può essere diversa la voce dalle tue registrazioni
    "wake_model": "base",                # Whisper per sentire il nome: tiny (veloce) | base | small (preciso)
    "wake_threshold": 0.5,
    "wake_enabled": True,
    "continuous": False,             # parlato continuo: ogni frase va a NEXUS, senza parola di attivazione
    "stt_model": "large-v3-turbo",
    "stt_device": "auto",            # auto | cuda | cpu
    "language": "auto",                  # auto = lingua del sistema operativo (vedi i18n.py)
    # voce
    "voice": "it_IT-paola-medium",
    "voice_speed": 1.0,                  # >1 più veloce
    "robot_strength": 0.45,              # 0 = voce normale, 1 = robot pieno
    # schermo / input
    "screen_scale": 1.0,                 # scala di KDE (es. 1.25) per i click
    "safe_shell_prefixes": ["ls", "df", "free", "uptime", "whoami", "date", "cat ", "pwd",
                            "nvidia-smi", "uname", "ps ", "du "],
}
if IS_WIN:
    DEFAULTS["safe_shell_prefixes"] = ["Get-", "dir", "ls", "whoami", "hostname", "systeminfo", "ipconfig",
                                       "nvidia-smi", "pwd", "type ", "cat ", "echo "]
if IS_WIN or getattr(sys, "frozen", False):
    DEFAULTS["setup_done"] = False       # primo avvio (Windows e AppImage): scegliere dove gira il cervello

_lock = threading.Lock()


class Config(dict):
    def __init__(self):
        super().__init__(DEFAULTS)
        if CONFIG_FILE.exists():
            try:
                self.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
            except Exception as e:  # file rotto → default
                print("config.json non valido:", e)
        for d in (DATA, CACHE, VOICES_DIR, CONFIG_FILE.parent):
            d.mkdir(parents=True, exist_ok=True)
        if not self.get("language_auto"):              # prima della 0.9 "it" era scritto da solo: ora segue il sistema
            if self.get("language") == "it":
                self["language"] = "auto"
            self["language_auto"] = True
        if not self["providers"]:                      # migrazione: il vecchio setup diventa il provider "local"
            from .providers import DEFAULT_PROVIDER
            p = dict(DEFAULT_PROVIDER, base_url=self["ollama_host"], model=self["model"])
            self["providers"] = [p]
            self["provider"] = "local"

    def active_provider(self):
        for p in self["providers"]:
            if p["id"] == self["provider"]:
                return p
        return self["providers"][0]

    def get_provider(self, pid):
        return next((p for p in self["providers"] if p["id"] == pid), None)

    def save(self):
        with _lock:
            CONFIG_FILE.write_text(json.dumps(dict(self), indent=2, ensure_ascii=False), encoding="utf-8")

    def public(self):
        keys = ["model", "wake_word", "agent_name", "personality", "browser_mcp", "wake_model", "wake_sensitivity", "wake_threshold", "wake_enabled", "continuous", "voice", "voice_speed",
                "robot_strength", "language", "screen_scale", "browser", "auto_mode", "provider", "stt_mode", "stt_provider",
                "stt_remote_model", "stt_model", "image_mode", "image_provider", "image_service", "image_url", "image_model", "image_res", "image_upscale",
                "video_mode", "video_provider", "video_service", "video_url", "video_model", "video_res", "video_upscale",
                "video_upscaler", "video_transition", "video_fade", "video_format", "agents_policy", "agents_voice", "agents_remote"] + (["setup_done"] if IS_WIN or getattr(sys, "frozen", False) else [])
        from .providers import public as pub
        out = {k: self[k] for k in keys}
        out["providers"] = [pub(p) for p in self["providers"]]
        out["model"] = self.active_provider().get("model", "")
        k = self.get("image_key") or ""
        out["image_key_hint"] = ("…" + k[-4:]) if k else ""        # la chiave non esce mai intera
        k = self.get("video_key") or ""
        out["video_key_hint"] = ("…" + k[-4:]) if k else ""
        return out
