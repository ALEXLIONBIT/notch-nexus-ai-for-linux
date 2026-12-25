"""Riprendere il controllo: se muovi il mouse NEXUS aspetta, se premi Esc due volte si ferma.

Legge i mouse, i touchpad e le tastiere VERI (/dev/input, serve il gruppo "input") solo mentre un compito sta
usando il PC. Non salva niente: dei tasti guarda soltanto se è Esc. I dispositivi virtuali di NEXUS sono esclusi,
così i suoi clic non contano come tuoi.
"""
import select
import threading
import time

from .osys import IS_WIN

IDLE = 2.5          # secondi di mouse fermo prima di riprendere
ESC_GAP = 0.8       # due Esc entro questo tempo = stop
MOVE = 40           # spostamento minimo (in 0,4 s): un urto al tavolo non conta


class Detector:
    """La logica, senza dispositivi: gli si danno gli eventi, dice se l'utente si è mosso o ha chiesto lo stop."""
    EV_KEY, EV_REL, EV_ABS = 1, 2, 3
    KEY_ESC, BUTTONS, FINGER = 1, range(0x110, 0x118), 0x145      # BTN_LEFT…BTN_TASK, BTN_TOOL_FINGER

    def __init__(self):
        self.reset()

    def reset(self):
        self.moved_at = float("-inf")
        self._esc_at = float("-inf")
        self._sum, self._since = 0, float("-inf")
        self._abs = {}

    def feed(self, device, etype, code, value, now):
        """Ritorna "stop", "move" o None."""
        if etype == self.EV_KEY:
            if code == self.KEY_ESC and value == 1:
                if now - self._esc_at <= ESC_GAP:
                    self._esc_at = float("-inf")
                    return "stop"
                self._esc_at = now
            elif code in self.BUTTONS and value == 1:
                self.moved_at = now
                return "move"
            elif code == self.FINGER and value == 0:                # dito alzato dal touchpad
                self._abs.pop(device, None)
            return None
        if etype == self.EV_REL and code in (0, 1, 8, 11):          # x, y, rotella
            amount = abs(value) * (MOVE if code in (8, 11) else 1)
        elif etype == self.EV_ABS and code in (0, 1):
            last = self._abs.setdefault(device, {}).get(code)
            self._abs[device][code] = value
            amount = 0 if last is None else abs(value - last)
        else:
            return None
        if now - self._since > 0.4:
            self._sum, self._since = 0, now
        self._sum += amount
        if self._sum >= MOVE:
            self.moved_at = now
            return "move"
        return None


def _real_devices():
    import evdev
    from evdev import ecodes as e
    out = []
    for path in evdev.list_devices():
        try:
            d = evdev.InputDevice(path)
            caps = d.capabilities()
        except OSError:
            continue
        keys = caps.get(e.EV_KEY, [])
        mouse = e.REL_X in caps.get(e.EV_REL, [])
        touchpad = e.BTN_TOOL_FINGER in keys
        keyboard = e.KEY_ESC in keys and e.KEY_A in keys
        if (mouse or touchpad or keyboard) and not d.name.lower().startswith(("nexus", "ydotool")):
            out.append(d)
        else:
            d.close()
    return out


class Watcher:
    def __init__(self, on_stop, devices=None):
        self.on_stop = on_stop
        self.detector = Detector()
        self._devices = devices or _real_devices
        self._lock = threading.Lock()
        self._halt = None

    @property
    def active(self):
        return self._halt is not None

    def start(self):
        """Comincia a guardare (se non lo sta già facendo). Su Windows non fa niente."""
        if IS_WIN:
            return False
        with self._lock:
            if self._halt is not None:
                return True
            try:
                devices = self._devices()
            except (ImportError, OSError) as e:
                print("controllo del mouse non disponibile:", e)
                return False
            if not devices:
                print("controllo del mouse non disponibile: nessun dispositivo leggibile (gruppo input?)")
                return False
            self.detector.reset()
            self._halt = threading.Event()
            threading.Thread(target=self._run, args=(devices, self._halt), daemon=True, name="takeover").start()
            return True

    def stop(self):
        with self._lock:
            if self._halt is not None:
                self._halt.set()
                self._halt = None

    def _run(self, devices, halt):
        alive = {d.fd: d for d in devices}
        try:
            while alive and not halt.is_set():
                ready, _, _ = select.select(list(alive), [], [], 0.2)
                for fd in ready:
                    try:
                        events = list(alive[fd].read())
                    except OSError:                          # scollegato
                        alive.pop(fd).close()
                        continue
                    for ev in events:
                        if self.detector.feed(fd, ev.type, ev.code, ev.value, time.monotonic()) == "stop":
                            if not halt.is_set():
                                threading.Thread(target=self.on_stop, daemon=True).start()
        finally:
            for d in alive.values():
                d.close()

    def busy(self):
        """L'utente sta usando il mouse adesso?"""
        return self.active and time.monotonic() - self.detector.moved_at < IDLE

    def forget(self):
        """Dimentica l'ultimo movimento (es. dopo che l'utente ha cliccato "Sì" a una conferma)."""
        self.detector.moved_at = float("-inf")

    def wait_idle(self, cancelled=lambda: False):
        """Aspetta che il mouse stia fermo. Ritorna True se ha dovuto aspettare."""
        waited = False
        while self.busy() and not cancelled():
            waited = True
            time.sleep(0.1)
        return waited
