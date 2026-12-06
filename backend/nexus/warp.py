"""Cloudflare WARP per chi usa questo PC come exit node Tailscale (spento finché non lo accendi).

Personalizza → Tailscale → WARP (o dal telefono: Configura → WARP). Telefono, portatile e gli altri dispositivi
della tua rete Tailscale che usano questo PC come "exit node" escono su internet attraverso Cloudflare WARP:
il traffico è cifrato fino a Cloudflare e i siti vedono un indirizzo di Cloudflare, non quello di casa.

Linux: WARP gira in una "stanza di rete" tutta sua (network namespace "nexuswarp", servizio nexus-warp).
Ci entra SOLO il traffico che arriva da Tailscale per andare su internet: il PC e Tailscale stesso restano fuori
(il client di WARP acceso sul PC blocca le connessioni dirette di Tailscale: tailscale/tailscale#15288).
Se WARP non è collegato, quel traffico si ferma invece di uscire scoperto.
"Anche il traffico di questo PC": ci entra anche quello che parte dal PC (Tailscale resta comunque fuori).
La prima volta chiede la password (installa WARP e il servizio), poi si accende e spegne senza password.
Si può accendere anche su un altro PC della rete (peers / remote_set, attraverso il suo NEXUS).

Windows: il client ufficiale di WARP acceso su tutto il PC; se Tailscale smette di funzionare lo rispengo subito.
"""
import json
import os
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from .osys import IS_WIN, run

UNIT = "nexus-warp.service"
HELPER = "/usr/local/lib/nexus/nexus-warp"
UNIT_FILE = "/etc/systemd/system/" + UNIT
POLKIT_FILE = "/etc/polkit-1/rules.d/49-nexus-warp.rules"
POLKIT_COPY = "/usr/local/lib/nexus/nexus-warp.rules"   # copia leggibile: rules.d è chiusa a chi non è root
FLAGS = "/var/lib/nexus-warp"                             # cartella tua: "on" = acceso, "self" = anche il PC
TRACE = "/run/nexus-warp/trace"
TRACE_URL = "https://www.cloudflare.com/cdn-cgi/trace"

# lo script che fa il lavoro da root (lo chiama il servizio nexus-warp): se cambia, NEXUS lo reinstalla
HELPER_SH = r'''#!/bin/sh
# NEXUS: Cloudflare WARP per chi usa questo PC come exit node Tailscale.
# WARP gira nella stanza di rete "nexuswarp": ci entra solo il traffico che arriva da Tailscale (tailscale0)
# per andare su internet. Il PC e Tailscale stesso restano fuori. Se WARP non è collegato quel traffico si ferma.
# Lo usa il servizio nexus-warp:  up (prepara) | run (WARP) | connect (collega) | trace | down (rimette com'era)
NS=nexuswarp; H=nxwarp0; N=nxwarp1; T=7781; PREF=5300; SELF=5301
H4=10.233.233.1; N4=10.233.233.2; NET4=10.233.233.0/30
H6=fdc4:7761:7270::1; N6=fdc4:7761:7270::2
STATE=/run/nexus-warp
FLAGS=/var/lib/nexus-warp      # segnali lasciati da NEXUS: "on" (acceso anche dopo il riavvio), "self" (anche il PC)
W="warp-cli --accept-tos"

has() { command -v "$1" >/dev/null 2>&1; }
# regole del firewall: aggiunte in cima solo se mancano, tolte tutte le copie
add() { has "$1" || return 0; t=$1; tb=$2; ch=$3; shift 3
        $t -w -t "$tb" -C "$ch" "$@" 2>/dev/null || $t -w -t "$tb" -I "$ch" 1 "$@"; }
del() { has "$1" || return 0; t=$1; tb=$2; ch=$3; shift 3
        while $t -w -t "$tb" -D "$ch" "$@" 2>/dev/null; do :; done; }
connected() { $W status 2>/dev/null | grep -qE '(^|[^[:alpha:]])Connected'; }

up() {
    down
    set -e
    mkdir -p "/etc/netns/$NS" "$STATE"
    printf 'nameserver 1.1.1.1\nnameserver 1.0.0.1\n' > "/etc/netns/$NS/resolv.conf"
    ip netns add $NS
    ip link add $H type veth peer name $N netns $NS
    ip addr add $H4/30 dev $H
    ip -6 addr add $H6/126 dev $H nodad 2>/dev/null || true
    ip link set $H up
    sysctl -qw "net.ipv4.conf.$H.rp_filter=2" net.ipv4.ip_forward=1
    sysctl -qw net.ipv6.conf.all.forwarding=1 2>/dev/null || true
    ip -n $NS link set lo up
    ip -n $NS addr add $N4/30 dev $N
    ip -n $NS -6 addr add $N6/126 dev $N nodad 2>/dev/null || true
    ip -n $NS link set $N up
    ip -n $NS route add default via $H4
    # le risposte per i dispositivi Tailscale tornano al PC (anche se Tailscale non ha cambiato il mittente)
    ip -n $NS route add 100.64.0.0/10 via $H4
    ip -n $NS -6 route add fd7a:115c:a1e0::/48 via $H6 2>/dev/null || true
    ip netns exec $NS sysctl -qw net.ipv4.ip_forward=1
    ip netns exec $NS sysctl -qw net.ipv6.conf.all.forwarding=1 2>/dev/null || true
    # dentro la stanza: si esce solo da WARP (con il suo indirizzo), altrimenti il traffico si ferma
    ip netns exec $NS nft -f - <<EOF
table inet nexuswarp {
    chain forward {
        type filter hook forward priority filter; policy accept;
        iifname "$N" oifname != "CloudflareWARP" drop
        # il tunnel di WARP è più stretto (1280): pacchetti TCP più piccoli, così i siti non si bloccano a metà
        oifname "CloudflareWARP" tcp flags & syn == syn tcp option maxseg size > 1220 tcp option maxseg size set 1220
        iifname "CloudflareWARP" tcp flags & syn == syn tcp option maxseg size > 1220 tcp option maxseg size set 1220
    }
    chain post {
        type nat hook postrouting priority srcnat; policy accept;
        oifname "CloudflareWARP" masquerade
    }
}
EOF
    # sul PC: quello che arriva da Tailscale per internet va nella stanza (reti private e tailnet no)
    ip route replace default via $N4 dev $H table $T
    for r in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10 224.0.0.0/4 255.255.255.255/32; do
        ip route replace throw $r table $T
    done
    ip rule add iif tailscale0 lookup $T pref $PREF
    V6=0
    if ip -6 route replace default via $N6 dev $H table $T 2>/dev/null; then
        for r in fc00::/7 fe80::/10 ff00::/8; do ip -6 route replace throw $r table $T; done
        ip -6 rule add iif tailscale0 lookup $T pref $PREF
        V6=1
    fi
    # "anche il traffico di questo PC": ci va anche quello che parte dal PC (iif lo). Tailscale resta fuori:
    # i suoi pacchetti hanno il segno 0x80000 e le sue regole (5210-5250) vengono prima di queste
    if [ -e "$FLAGS/self" ]; then
        ip rule add iif lo lookup $T pref $SELF
        [ $V6 = 1 ] && ip -6 rule add iif lo lookup $T pref $SELF
    fi
    # la stanza deve raggiungere Cloudflare e rispondere a Tailscale anche con ufw, docker o firewalld
    if has iptables; then
        add iptables filter FORWARD -i $H -j ACCEPT
        add iptables filter FORWARD -o $H -j ACCEPT
        add iptables nat POSTROUTING -s $NET4 ! -o $H -j MASQUERADE
        add ip6tables filter FORWARD -i $H -j ACCEPT
        add ip6tables filter FORWARD -o $H -j ACCEPT
    else
        nft -f - <<EOF
table inet nexuswarp-host {
    chain forward { type filter hook forward priority filter - 5; policy accept; iifname "$H" accept; oifname "$H" accept; }
    chain post { type nat hook postrouting priority srcnat; policy accept; ip saddr $NET4 oifname != "$H" masquerade; }
}
EOF
    fi
    if has firewall-cmd && firewall-cmd --state >/dev/null 2>&1; then
        firewall-cmd -q --zone=trusted --add-interface=$H || true
    fi
    set +e
}

run() {
    has warp-svc || { echo "manca warp-svc: installa Cloudflare WARP" >&2; exit 1; }
    exec ip netns exec $NS "$(command -v warp-svc)"
}

trace() {
    mkdir -p "$STATE"
    ip netns exec $NS curl -s -m 10 https://www.cloudflare.com/cdn-cgi/trace > "$STATE/trace.new" 2>/dev/null
    mv -f "$STATE/trace.new" "$STATE/trace"
    chmod 644 "$STATE/trace"
}

connect() {
    i=0; until $W status >/dev/null 2>&1 || [ $i -ge 60 ]; do i=$((i+1)); sleep 1; done
    $W registration show >/dev/null 2>&1 || $W registration new
    $W mode tunnel_only >/dev/null 2>&1 || $W mode warp
    $W connect
    i=0; until connected || [ $i -ge 45 ]; do i=$((i+1)); sleep 1; done
    trace
}

down() {
    for p in $PREF $SELF; do
        while ip rule del pref $p 2>/dev/null; do :; done
        while ip -6 rule del pref $p 2>/dev/null; do :; done
    done
    ip route flush table $T 2>/dev/null
    ip -6 route flush table $T 2>/dev/null
    del iptables filter FORWARD -i $H -j ACCEPT
    del iptables filter FORWARD -o $H -j ACCEPT
    del iptables nat POSTROUTING -s $NET4 ! -o $H -j MASQUERADE
    del ip6tables filter FORWARD -i $H -j ACCEPT
    del ip6tables filter FORWARD -o $H -j ACCEPT
    if has nft; then nft delete table inet nexuswarp-host 2>/dev/null; fi
    if has firewall-cmd && firewall-cmd --state >/dev/null 2>&1; then
        firewall-cmd -q --zone=trusted --remove-interface=$H 2>/dev/null
    fi
    ip netns del $NS 2>/dev/null
    ip link del $H 2>/dev/null
    rm -f "$STATE/trace"
    return 0
}

case "$1" in
    up) up ;;
    run) run ;;
    connect) connect ;;
    trace) trace ;;
    down) down ;;
    *) echo "uso: $0 up|run|connect|trace|down" >&2; exit 2 ;;
esac
'''

UNIT_TXT = f'''[Unit]
Description=NEXUS: Cloudflare WARP per chi usa questo PC come exit node Tailscale
After=network-online.target tailscaled.service
Wants=network-online.target
Conflicts=warp-svc.service
# all'avvio del PC parte solo se l'avevi lasciato acceso (anche senza NEXUS aperto)
ConditionPathExists=/var/lib/nexus-warp/on

[Service]
Type=simple
ExecStartPre={HELPER} up
ExecStart={HELPER} run
ExecStartPost=-{HELPER} connect
ExecStopPost=-{HELPER} down
Restart=on-failure
RestartSec=5
TimeoutStartSec=180

[Install]
WantedBy=multi-user.target
'''

# chi ha acceso WARP da NEXUS lo può accendere e spegnere senza password (solo questo servizio)
POLKIT_JS = '''// NEXUS: accendere e spegnere WARP per l'exit node senza password (solo il servizio nexus-warp)
polkit.addRule(function(action, subject) {
    if (action.id == "org.freedesktop.systemd1.manage-units" &&
        action.lookup("unit") == "nexus-warp.service" && subject.user == "@USER@") {
        var verb = action.lookup("verb");
        if (verb == "start" || verb == "stop" || verb == "restart") return polkit.Result.YES;
    }
});
'''


def _user():
    u = os.environ.get("USER") or os.environ.get("LOGNAME") or ""
    if not u:
        import getpass
        u = getpass.getuser()
    return u if re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", u) else ""


def cli():
    exe = shutil.which("warp-cli")
    if exe:
        return exe
    if IS_WIN:
        p = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Cloudflare" / "Cloudflare WARP" / "warp-cli.exe"
        if p.exists():
            return str(p)
    return None


def _warp(*args, timeout=30):
    exe = cli()
    if not exe:
        return 1, ""
    try:
        r = run([exe, "--accept-tos", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def _connected():
    code, out = _warp("status", timeout=10)
    return code == 0 and bool(re.search(r"(^|[^A-Za-z])Connected", out))


def _systemctl(*args, timeout=30):
    try:
        return run(["systemctl", *args], capture_output=True, text=True, timeout=timeout)
    except Exception:
        return None


def _active():
    r = _systemctl("is-active", UNIT, timeout=10)
    return r.stdout.strip() if r else ""


def _same(path, text):
    try:
        return Path(path).read_text(encoding="utf-8") == text
    except OSError:
        return False


def ready():
    """WARP e (su Linux) il servizio di NEXUS sono installati e aggiornati: da qui in poi niente password."""
    if IS_WIN:
        return bool(cli())
    return (bool(cli()) and _same(HELPER, HELPER_SH) and _same(UNIT_FILE, UNIT_TXT)
            and _same(POLKIT_COPY, POLKIT_JS.replace("@USER@", _user())) and os.access(FLAGS, os.W_OK))


def _flag(name, on):
    """Lascia o toglie un segnale per il servizio (file vuoto nella cartella di NEXUS)."""
    p = Path(FLAGS) / name
    if on:
        p.touch()
    else:
        p.unlink(missing_ok=True)


def _self_on():
    return IS_WIN or os.path.exists(os.path.join(FLAGS, "self"))


def _tailscale():
    from . import tailnet
    exe = tailnet.cli()
    out = {"installed": bool(exe), "running": False, "online": False, "name": "", "exit": False, "advertised": False}
    if not exe:
        return out
    try:
        s = json.loads(run([exe, "status", "--json"], capture_output=True, text=True, encoding="utf-8",
                           timeout=10).stdout or "{}")
        me = s.get("Self") or {}
        out.update(running=s.get("BackendState") == "Running", online=bool(me.get("Online")),
                   name=(me.get("DNSName") or "").split(".")[0] or me.get("HostName", ""),
                   exit=bool(me.get("ExitNodeOption")))
        prefs = json.loads(run([exe, "debug", "prefs"], capture_output=True, text=True, encoding="utf-8",
                               timeout=10).stdout or "{}")
        out["advertised"] = "0.0.0.0/0" in (prefs.get("AdvertiseRoutes") or [])
    except Exception:
        pass
    return out


def _trace():
    """Cosa vede Cloudflare: warp (on | plus | off), ip e paese (su Linux: dalla stanza di WARP)."""
    txt = ""
    try:
        if IS_WIN:
            req = urllib.request.Request(TRACE_URL, headers={"User-Agent": "nexus-assistant"})
            with urllib.request.urlopen(req, timeout=8) as r:
                txt = r.read().decode("utf-8", "replace")
        else:
            txt = Path(TRACE).read_text(encoding="utf-8")
    except Exception:
        pass
    d = dict(l.split("=", 1) for l in txt.splitlines() if "=" in l)
    return {"warp": d.get("warp", ""), "ip": d.get("ip", ""), "loc": d.get("loc", "")}


def status():
    ts = _tailscale()
    st = {"os": "windows" if IS_WIN else "linux", "tailscale": ts["running"], "name": ts["name"], "exit": ts["exit"],
          "advertised": ts["advertised"], "installed": bool(cli()), "ready": ready(), "on": False, "connected": False,
          "self": _self_on(), "warp": "", "ip": "", "loc": ""}
    if IS_WIN:
        st["on"] = st["connected"] = st["installed"] and _connected()
    elif os.path.exists(UNIT_FILE):
        st["on"] = _active() in ("active", "activating", "reloading")
        st["connected"] = st["on"] and _connected()
    if st["connected"]:
        st.update(_trace())
    return st


def _advertise(step):
    """Questo PC fa da exit node Tailscale (se non lo fa già)."""
    from . import tailnet
    exe = tailnet.cli()
    if exe and not _tailscale()["advertised"]:
        step("Rendo questo PC un exit node Tailscale…")
        run([exe, "set", "--advertise-exit-node"], capture_output=True, timeout=30)


def _install_cmd():
    """Comando da root che installa il client ufficiale di WARP: "" se c'è già, None se serve l'AUR (terminale)."""
    if cli():
        return ""
    if shutil.which("pacman"):
        r = run(["pacman", "-Si", "cloudflare-warp-bin"], capture_output=True, timeout=60)
        return "pacman -S --needed --noconfirm cloudflare-warp-bin" if r.returncode == 0 else None
    if shutil.which("apt-get"):
        key = "/usr/share/keyrings/cloudflare-warp-archive-keyring.gpg"
        return (". /etc/os-release; C=${UBUNTU_CODENAME:-$VERSION_CODENAME}; "
                f"curl -fsSL https://pkg.cloudflareclient.com/pubkey.gpg | gpg --yes --dearmor -o {key}; "
                f'echo "deb [signed-by={key}] https://pkg.cloudflareclient.com/ $C main" '
                "> /etc/apt/sources.list.d/cloudflare-client.list; "
                "apt-get update; DEBIAN_FRONTEND=noninteractive apt-get install -y cloudflare-warp")
    if shutil.which("dnf"):
        return ("curl -fsSL https://pkg.cloudflareclient.com/cloudflare-warp-ascii.repo "
                "-o /etc/yum.repos.d/cloudflare-warp.repo && dnf install -y cloudflare-warp")
    raise RuntimeError("non so installare Cloudflare WARP su questo sistema: installalo tu "
                       "(pkg.cloudflareclient.com) e riprova")


def _setup(step, self_=False):
    """Prima volta (o script cambiato): installa WARP, lo script, il servizio e il permesso. Una sola password."""
    user = _user()
    if not user:
        raise RuntimeError("non riconosco il tuo nome utente")
    if not shutil.which("pkexec"):
        raise RuntimeError("manca pkexec (polkit): serve per chiederti la password")
    inst = _install_cmd()
    if inst is None:
        from .deps import open_terminal
        aur = next((h for h in ("paru", "yay") if shutil.which(h)), "")
        if not aur:
            raise RuntimeError("Cloudflare WARP è nell'AUR (cloudflare-warp-bin): installalo e premi di nuovo Accendi")
        term = open_terminal(f"{aur} -S cloudflare-warp-bin")
        return f"Ho aperto {term} che installa WARP: scrivi lì la password, poi premi di nuovo Accendi"
    d = Path(tempfile.mkdtemp(prefix="nexus-warp-"))
    (d / "nexus-warp").write_text(HELPER_SH, encoding="utf-8")
    (d / "unit").write_text(UNIT_TXT, encoding="utf-8")
    (d / "polkit").write_text(POLKIT_JS.replace("@USER@", user), encoding="utf-8")
    script = "\n".join([
        "set -e",
        inst,
        f"install -Dm755 '{d}/nexus-warp' {HELPER}",
        f"install -Dm644 '{d}/unit' {UNIT_FILE}",
        f"install -Dm644 '{d}/polkit' {POLKIT_FILE}",
        f"install -Dm644 '{d}/polkit' {POLKIT_COPY}",
        # la cartella dei segnali è tua: da qui in poi NEXUS li cambia senza password
        f"install -d -o {user} -m 755 {FLAGS}",
        f"install -o {user} -m 644 /dev/null {FLAGS}/on",
        f"install -o {user} -m 644 /dev/null {FLAGS}/self" if self_ else f"rm -f {FLAGS}/self",
        # il WARP "normale" acceso sul PC romperebbe Tailscale: lo fa solo nexus-warp, nella sua stanza
        "systemctl disable --now warp-svc.service >/dev/null 2>&1 || true",
        "systemctl mask warp-svc.service >/dev/null 2>&1 || true",
        "systemctl daemon-reload",
        f"systemctl enable {UNIT}",
        f"systemctl restart {UNIT}",
        "tailscale set --advertise-exit-node >/dev/null 2>&1 || true",
    ])
    step("Installo WARP e lo preparo (ti chiedo la password)…" if inst else "Preparo WARP (ti chiedo la password)…")
    try:
        r = run(["pkexec", "sh", "-c", script], capture_output=True, text=True, timeout=1800)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    if r.returncode != 0:
        why = (r.stderr or r.stdout or "").strip()
        if r.returncode in (126, 127) and not why:
            why = "password non inserita"
        raise RuntimeError("non riesco a preparare WARP: " + (why[-200:] or f"errore {r.returncode}"))
    return ""


def _unit(verb):
    """systemctl start/stop del servizio: senza password grazie al permesso, altrimenti la chiede."""
    r = _systemctl("--no-ask-password", verb, UNIT, timeout=240)
    if r is not None and r.returncode == 0:
        return
    why = ((r.stderr or "") if r else "").lower()
    if r is not None and not any(w in why for w in ("authentication", "access denied", "interactive", "autentic")):
        raise RuntimeError(f"il servizio di WARP non risponde: {(r.stderr or '').strip()[-200:]}")
    r = run(["pkexec", "systemctl", verb, UNIT], capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError("password non inserita" if r.returncode in (126, 127) else (r.stderr or "").strip()[-200:])


def turn_on(step, interactive=True, self_=None):
    """Accende WARP per l'exit node. Ritorna (acceso, messaggio). interactive=False: dal telefono, niente password.
    self_: anche il traffico di questo PC passa da WARP (None = come prima). Su Windows WARP copre sempre il PC."""
    if not _tailscale()["running"]:
        raise RuntimeError("prima collega Tailscale (Personalizza → Tailscale)")
    if IS_WIN:
        return _win_on(step, interactive)
    want_self = _self_on() if self_ is None else bool(self_)
    if not ready():
        if not interactive:
            raise RuntimeError("la prima volta WARP si accende dal PC (Personalizza → Tailscale): chiede la password")
        msg = _setup(step, want_self)
        if msg:
            return False, msg
    else:
        changed = want_self != _self_on()
        _flag("on", True)
        _flag("self", want_self)
        if changed and _active() in ("active", "activating", "reloading"):
            step("Cambio cosa passa da WARP…")
            _unit("restart")
        else:
            step("Accendo WARP…")
            _unit("start")
    _advertise(step)
    step("Collego WARP a Cloudflare…")
    for _ in range(45):
        if _connected():
            break
        time.sleep(2)
    else:
        raise RuntimeError("WARP non si collega a Cloudflare: riprova tra poco")
    for _ in range(10):                       # il controllo con Cloudflare lo scrive il servizio appena collegato
        if _trace()["warp"]:
            break
        time.sleep(1)
    return True, "WARP acceso"


def turn_off():
    if IS_WIN:
        _warp("disconnect")
    elif os.path.exists(UNIT_FILE):
        if os.access(FLAGS, os.W_OK):
            _flag("on", False)                # resta spento anche dopo il riavvio del PC
        _unit("stop")
    return "WARP spento"


def _win_on(step, interactive):
    if not cli():
        if not interactive:
            raise RuntimeError("la prima volta WARP si accende dal PC (Personalizza → Tailscale)")
        step("Installo Cloudflare WARP con winget (Windows chiederà il permesso)…")
        run(["winget", "install", "-e", "--id", "Cloudflare.Warp", "--silent", "--accept-package-agreements",
             "--accept-source-agreements", "--disable-interactivity"], capture_output=True, timeout=1800)
        for _ in range(30):                   # il servizio di WARP parte da solo dopo l'installazione
            if cli() and _warp("status", timeout=10)[0] == 0:
                break
            time.sleep(2)
        if not cli():
            raise RuntimeError("installazione di Cloudflare WARP non riuscita")
    step("Collego WARP a Cloudflare…")
    if _warp("registration", "show")[0] != 0:
        _warp("registration", "new", timeout=90)
    if _warp("mode", "tunnel_only")[0] != 0:         # solo il traffico: il DNS (e MagicDNS) resta di Windows
        _warp("mode", "warp")
    _warp("connect")
    for _ in range(30):
        if _connected():
            break
        time.sleep(2)
    else:
        raise RuntimeError("WARP non si collega a Cloudflare: riprova tra poco")
    _advertise(step)
    step("Controllo che Tailscale funzioni ancora…")
    time.sleep(10)
    ts = _tailscale()
    if not (ts["running"] and ts["online"]):
        _warp("disconnect")
        raise RuntimeError("con WARP acceso Tailscale smetteva di funzionare su questo PC: l'ho rispento")
    return True, "WARP acceso"


def sync(want):
    """All'avvio di NEXUS: WARP acceso o spento come l'hai lasciato (solo se è già pronto: niente password)."""
    try:
        if IS_WIN:
            if want and cli() and not _connected() and _tailscale()["running"]:
                _win_on(lambda t: None, False)
            return
        if not ready():
            return
        _flag("on", want)
        on = _active() in ("active", "activating", "reloading")
        if want and not on:
            _unit("start")
        elif not want and on:
            _unit("stop")
    except Exception as e:
        print("WARP:", e)


# ---------- gli altri PC: WARP si può accendere anche su un altro PC della rete (Personalizza → Tailscale → Dove) ----------
GATEWAY_PORT = 11434        # dove gli altri PC mettono NEXUS in Tailscale (tailscale serve --tcp 11434 → gateway)


def _http(url, key="", body=None, timeout=4):
    headers = {"User-Agent": "nexus-assistant", "Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # i PC sono in rete: niente proxy
    try:
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read() or b"{}").get("error") or ""
        except ValueError:
            msg = ""
        raise RuntimeError(msg or f"HTTP {e.code}") from None


def _home(url):
    """Indirizzo di casa (rete Tailscale, rete locale, nome senza dominio): lì può esserci un tuo PC, non un servizio cloud."""
    import ipaddress
    from urllib.parse import urlparse
    h = (urlparse(url).hostname or "").lower()
    if not h or h in ("127.0.0.1", "localhost", "::1"):
        return False
    if "." not in h or h.endswith((".ts.net", ".local", ".lan", ".home")):
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    return ip.is_private or ip in ipaddress.ip_network("100.64.0.0/10")


def peers(providers):
    """Gli altri PC dove si può accendere WARP: i cervelli Ollama in rete (anche con la API key) e i PC della rete
    Tailscale con NEXUS. Ritorna [{id, name, url, key, status}]; il nome è quello in Tailscale (niente doppioni)."""
    import hashlib
    from concurrent.futures import ThreadPoolExecutor
    cands = []
    for p in providers or []:                 # Ollama o compatibili OpenAI (es. la API key del PC su :11436/v1)
        url = (p.get("base_url") or "").strip().rstrip("/")
        url = url[:-3] if url.endswith("/v1") else url
        if url and _home(url):
            cands.append((p.get("name") or url, url, p.get("api_key") or ""))
    me = _tailscale()
    from . import tailnet
    exe = tailnet.cli()
    if exe and me["running"]:
        try:
            s = json.loads(run([exe, "status", "--json"], capture_output=True, text=True, encoding="utf-8",
                               timeout=10).stdout or "{}")
            for peer in (s.get("Peer") or {}).values():
                ips = [i for i in peer.get("TailscaleIPs") or [] if "." in i]
                if peer.get("Online") and ips and (peer.get("OS") or "").lower() in ("linux", "windows", "macos"):
                    name = (peer.get("DNSName") or "").split(".")[0] or peer.get("HostName", "")
                    cands.append((name, f"http://{ips[0]}:{GATEWAY_PORT}", ""))
        except Exception:
            pass

    def probe(c):
        label, url, key = c
        try:
            st = _http(url + "/nexus/warp", key, timeout=4)
        except Exception:
            return None
        if not isinstance(st, dict) or "on" not in st or (st.get("name") and st.get("name") == me["name"]):
            return None
        return {"id": hashlib.sha1(url.encode()).hexdigest()[:10], "name": st.get("name") or label, "url": url,
                "key": key, "status": st}

    out, seen = [], set()
    with ThreadPoolExecutor(max_workers=8) as ex:
        for r in ex.map(probe, cands):
            if r and r["name"] not in seen:
                seen.add(r["name"])
                out.append(r)
    return out


def remote_set(url, key, on, self_=None):
    """Accende o spegne WARP su un altro PC (senza password: la prima volta va fatto su quel PC)."""
    body = {"on": bool(on)}
    if self_ is not None:
        body["self"] = bool(self_)
    r = _http(url.rstrip("/") + "/nexus/warp", key, body=body, timeout=300)
    if not r.get("ok", True):
        raise RuntimeError(r.get("error") or "il PC non risponde")
    r.pop("ok", None)
    return r
