"""Terminale: comandi veri (bash su Linux, PowerShell su Windows). In modalità Manuale chiede conferma, in Auto no.
Alcuni comandi distruttivi sono SEMPRE bloccati."""
import os
import re
import signal
import subprocess
import tempfile
from pathlib import Path

from . import tool
from ..osys import IS_WIN, NO_WINDOW

_cwd = {"dir": str(Path.home())}

# mai, nemmeno in automode
DENY = [r"\brm\s+-[a-z]*r[a-z]*f?\s+(/|~|\$HOME)\s*($|;|&)", r"\bmkfs", r"\bdd\s+.*of=/dev/", r":\(\)\s*\{",
        r">\s*/dev/(sd|nvme)", r"\bwipefs\b", r"\bchmod\s+-R\s+0?777\s+/\s*$", r"\bshred\s+/dev/"]
if IS_WIN:
    DENY = [r"(?i)\bformat(\.com)?\s+[a-z]:", r"(?i)\bformat-volume\b", r"(?i)\bclear-disk\b",
            r"(?i)\binitialize-disk\b", r"(?i)\bdiskpart\b", r"(?i)\bbcdedit\b", r"(?i)\bcipher\s+/w",
            r"(?i)\b(remove-item|rm|del|erase|rd|rmdir)\b.*\s['\"]?[a-z]:\\?\*?['\"]?\s*($|;|\s-)",
            r"(?i)\b(remove-item|rm|del|rd|rmdir)\b.*(\$env:(userprofile|systemroot|windir)|c:\\windows)\\?['\"]?\s*($|;|\s)",
            r"(?i)\bvssadmin\s+delete", r"(?i)\breg\s+delete\s+hk(lm|ey_local_machine)\\(system|software)\\?\s*($|/)"]


DESC = ("Esegue comandi in PowerShell (Windows) e ritorna l'output. Usalo spesso: è il modo più veloce per fare "
        "quasi tutto (file, programmi, info di sistema, git, script, installazioni con winget, ecc). "
        "La cartella corrente resta tra un comando e l'altro. Niente comandi interattivi né richieste da amministratore."
        if IS_WIN else
        "Esegue comandi nel terminale Linux (bash) e ritorna l'output. Usalo spesso: è il modo più "
        "veloce per fare quasi tutto (file, programmi, info di sistema, git, script, installazioni flatpak, ecc). "
        "La cartella corrente resta tra un comando e l'altro. Niente comandi interattivi; sudo non è disponibile. "
        "Per aprire un programma usa open_app, non questo.")


@tool("run_shell", DESC,
      {"command": {"type": "string"}, "reason": {"type": "string", "description": "a cosa serve, in breve"}},
      ["command"])
def run_shell(ctx, command, reason=""):
    if any(re.search(p, command) for p in DENY):
        return "Comando bloccato: è troppo pericoloso (potrebbe cancellare il sistema o un disco)."
    safe = any(command.strip().startswith(p) for p in ctx.cfg["safe_shell_prefixes"]) \
        and not any(c in command for c in (";", "&&", "|", ">", "`", "$("))
    ctx.step("💻", command[:80])
    if not safe and not ctx.confirm(f"Posso eseguire il comando: {command}?"):
        return "L'utente non ha dato il permesso."
    # "cd cartella" cambia la cartella per i comandi successivi
    try:
        if IS_WIN:
            d = _cwd["dir"].replace("'", "''")
            wrapped = ("$ProgressPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                       f"Set-Location -LiteralPath '{d}'; {command}\n"
                       "Write-Output \"__NEXUS_PWD__=$((Get-Location).ProviderPath)\"")
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                "-Command", wrapped], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=300, creationflags=NO_WINDOW)
        else:
            wrapped = f"cd {_q(_cwd['dir'])} && {command}\necho __NEXUS_PWD__=$PWD"
            r = _bash(wrapped)
    except subprocess.TimeoutExpired:
        return "Il comando ci ha messo più di 5 minuti ed è stato interrotto."
    out = r.stdout
    m = re.search(r"__NEXUS_PWD__=(.*)\s*$", out)
    if m:
        _cwd["dir"] = m.group(1).strip()
        out = out[:m.start()]
    out = (out + r.stderr).strip()
    return f"exit {r.returncode} (cartella: {_cwd['dir']})\n{out[-3500:] or '(nessun output)'}"


def _bash(script, timeout=300):
    """Aspetta solo la shell, non le app che lancia. Con le pipe, "firefox &" restava appeso finché
    l'app non veniva chiusa (ereditava l'uscita): per questo si scrive su un file."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        p = subprocess.Popen(["bash", "-lc", script], stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                             start_new_session=True, env=dict(os.environ, TERM="dumb", PAGER="cat", GIT_PAGER="cat"))
        try:
            p.wait(timeout)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            raise
        texts = []
        for f in (out, err):
            f.seek(0)
            texts.append(f.read().decode("utf-8", errors="replace"))
    return subprocess.CompletedProcess(p.args, p.returncode, *texts)


def _q(s):
    return "'" + s.replace("'", "'\\''") + "'"


@tool("set_listening", "Come ascoltare: 'continuo' = ogni frase senza parola di attivazione; 'parola' = solo dopo "
      "la parola di attivazione.", {"mode": {"type": "string", "enum": ["continuo", "parola"]}}, ["mode"])
def set_listening(ctx, mode):
    ctx.cfg["continuous"] = mode == "continuo"
    if ctx.cfg["continuous"]:
        ctx.cfg["wake_enabled"] = True
    ctx.cfg.save()
    ctx.n.bus.emit("config", config=ctx.cfg.public())
    ctx.step("🎙️", "Parlato continuo" if ctx.cfg["continuous"] else "Parola di attivazione")
    return ("Parlato continuo attivo: parla pure senza chiamarmi." if ctx.cfg["continuous"]
            else "Parlato continuo spento: chiamami con la parola di attivazione.")


@tool("set_mode", "Cambia modalità: 'auto' = esegui tutto senza chiedere conferma, 'manuale' = chiedi prima "
      "delle azioni importanti. Usalo quando l'utente dice 'mettiti in automode' o 'torna in manuale'.",
      {"mode": {"type": "string", "enum": ["auto", "manuale"]}}, ["mode"])
def set_mode(ctx, mode):
    on = mode == "auto"
    ctx.cfg["auto_mode"] = on
    ctx.cfg.save()
    ctx.n.bus.emit("config", config=ctx.cfg.public())
    ctx.step("⚡" if on else "🛡️", "Automode attivo" if on else "Modalità manuale")
    return "Automode attivo: non chiederò più conferme." if on else "Modalità manuale: chiederò conferma prima delle azioni importanti."
