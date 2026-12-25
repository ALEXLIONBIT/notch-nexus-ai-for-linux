#!/usr/bin/env python3
"""NEXUS UI: notch in alto + faccia robot a schermo intero (PySide6 di sistema + layer-shell)."""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(os.environ.get("NEXUS_UI_DIR") or Path(__file__).resolve().parent)
LAYER_QML = Path("/usr/lib/qt6/qml/org/kde/layershell")
# GNOME non ha il layer-shell (anche se i file di KDE sono installati) e non lascia piazzare le finestre Wayland
GNOME = "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
if GNOME and os.environ.get("DISPLAY"):
    os.environ["QT_QPA_PLATFORM"] = "xcb"
# nell'AppImage il Qt incluso non può caricare il layer-shell di sistema (versioni diverse): finestre normali
USE_LAYER = os.environ.get("XDG_SESSION_TYPE") == "wayland" and LAYER_QML.exists() and not GNOME \
    and os.environ.get("NEXUS_NO_LAYERSHELL") != "1" and not getattr(sys, "frozen", False)
if USE_LAYER:
    os.environ["QT_WAYLAND_SHELL_INTEGRATION"] = "layer-shell"

os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
from PySide6.QtCore import QObject, Signal, Slot, Property, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication, QFontDatabase  # noqa: E402
from PySide6.QtNetwork import QTcpSocket, QAbstractSocket  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402

PORT = int(os.environ.get("NEXUS_PORT", "8765"))


def shell_notch():
    """Su GNOME, se l'estensione della barra è attiva il notch è lì: la finestra del notch non serve."""
    if not GNOME:
        return False
    try:
        r = subprocess.run(["gnome-extensions", "info", "nexus-notch@nexus"], capture_output=True, text=True,
                           timeout=5, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return False
    return "State: ACTIVE" in r.stdout


class Bridge(QObject):
    event = Signal(str, "QVariant")
    connectedChanged = Signal()

    def __init__(self):
        super().__init__()
        self.sock = QTcpSocket(self)
        self.buf = b""
        self.sock.readyRead.connect(self._read)
        self.sock.stateChanged.connect(lambda *_: self.connectedChanged.emit())
        self.timer = QTimer(self, interval=1500, timeout=self._ensure)
        self.timer.start()
        self._ensure()

    def _ensure(self):
        if self.sock.state() == QAbstractSocket.SocketState.UnconnectedState:
            self.sock.connectToHost("127.0.0.1", PORT)

    def _read(self):
        self.buf += bytes(self.sock.readAll())
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            self.event.emit(msg.pop("type", ""), msg)

    @Property(bool, notify=connectedChanged)
    def connected(self):
        return self.sock.state() == QAbstractSocket.SocketState.ConnectedState

    @Slot()
    def quit(self):
        """Unico modo per chiudere NEXUS: Personalizza → Esci (Alt+F4 viene ignorato)."""
        # exit() e non quit(): su Qt 6 quit() chiede alle finestre di chiudersi e le nostre rifiutano (per Alt+F4)
        QGuiApplication.instance().exit(0)

    @Slot(str, "QVariantMap")
    def send(self, type_, data):
        if self.connected:
            self.sock.write((json.dumps({"type": type_, **(data or {})}) + "\n").encode())


class Tr(QObject):
    """Scritte dell'app nella lingua del sistema: italiano, oppure inglese per tutte le altre lingue.
    Stessa regola del backend (nexus/i18n.py): config "language" ("auto" = quella del sistema)."""

    SPEECH = ("it", "en", "es", "fr", "de", "pt")

    def __init__(self):
        super().__init__()
        self._speech = self._detect()
        self._lang = "it" if self._speech == "it" else "en"
        self._dict = {}
        if self._lang != "it":
            try:
                self._dict = json.loads((HERE / "qml" / "i18n" / "en.json").read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                print("traduzioni non caricate:", e)

    @staticmethod
    def _config_language():
        if getattr(sys, "frozen", False):
            base = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "NEXUS" \
                if sys.platform == "win32" else Path.home() / ".config/nexus"
            f = base / "config.json"
        else:
            f = HERE.parent / "config.json"
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return "auto"
        v = (c.get("language") or "auto").lower()
        return "auto" if v == "it" and not c.get("language_auto") else v

    def _detect(self):
        v = self._config_language()
        if v == "auto":
            from PySide6.QtCore import QLocale
            v = QLocale.system().name()[:2].lower() or "it"
        return v if v in self.SPEECH else "en"

    @Property(str, constant=True)
    def lang(self):
        return self._lang

    @Property(str, constant=True)
    def speech(self):
        return self._speech

    @Slot(str, result=str)
    def t(self, text):
        if self._lang == "it" or not text:
            return text
        return self._dict.get(text, text)


class Clip(QObject):
    """Appunti per la chat: Ctrl+V incolla immagini e file come allegati, Ctrl+C copia le risposte di NEXUS."""

    def __init__(self):
        super().__init__()
        self._n = 0

    @Slot(result="QVariantList")
    def pasteFiles(self):
        """File copiati (dal file manager) o un'immagine (screenshot, "copia immagine"): i percorsi da allegare.
        Lista vuota = negli appunti c'è solo testo, e il campo lo incolla come sempre."""
        cb = QGuiApplication.clipboard()
        md = cb.mimeData()
        if md is None:
            return []
        if md.hasUrls():
            files = [u.toLocalFile() for u in md.urls() if u.isLocalFile() and os.path.isfile(u.toLocalFile())]
            if files:
                return files[:6]
        if md.hasImage() and not (md.hasText() and md.text().strip()):
            img = cb.image()
            if not img.isNull():
                import tempfile
                import time
                d = Path(tempfile.gettempdir()) / "nexus-paste"
                d.mkdir(exist_ok=True)
                for old in d.glob("*.png"):                     # via quelle dei giorni scorsi
                    if time.time() - old.stat().st_mtime > 86400:
                        old.unlink(missing_ok=True)
                self._n += 1
                path = d / f"incollata-{time.strftime('%H%M%S')}-{self._n}.png"
                if img.save(str(path), "PNG"):
                    return [str(path)]
        return []

    @Slot("QVariantList", result="QVariantList")
    def localFiles(self, urls):
        """File trascinati sulla chat (url file://) → percorsi."""
        out = []
        for u in urls:
            q = QUrl(str(u))
            if q.isLocalFile() and os.path.isfile(q.toLocalFile()):
                out.append(q.toLocalFile())
        return out[:6]

    @Slot(str)
    def copy(self, text):
        QGuiApplication.clipboard().setText(text)

    @Slot(str, result=str)
    def url(self, path):
        return QUrl.fromLocalFile(path).toString()


class WindowKeeper(QObject):
    """Rimette il notch quando sparisce: col coperchio chiuso o in sospensione lo schermo del portatile
    "scompare", KDE chiude le superfici del notch e al ritorno nessuno le ricreava (NEXUS rispondeva ma
    non si vedeva più). Si attiva quando cambiano gli schermi, al risveglio e con un controllo ogni 10 s."""

    def __init__(self, app, root, shell_notch=False):
        super().__init__()
        self.app, self.root, self.shell_notch = app, root, shell_notch
        self.misses = 0
        self.last = 0.0
        self.soon = QTimer(self, singleShot=True, interval=2000, timeout=self.revive)
        app.screenAdded.connect(lambda *_: self.soon.start())
        app.screenRemoved.connect(lambda *_: self.soon.start())
        app.primaryScreenChanged.connect(lambda *_: self.soon.start())
        self.watch = QTimer(self, interval=10000, timeout=self.check)
        self.watch.start()
        try:                                             # risveglio dalla sospensione (systemd-logind)
            from PySide6.QtCore import SLOT
            from PySide6.QtDBus import QDBusConnection
            QDBusConnection.systemBus().connect("org.freedesktop.login1", "/org/freedesktop/login1",
                                                "org.freedesktop.login1.Manager", "PrepareForSleep",
                                                self, SLOT("sleeping(bool)"))
        except Exception as e:
            print("sospensione non osservata:", e)

    @Slot(bool)
    def sleeping(self, going):
        if not going:                                    # appena svegliato: lo schermo torna dopo un attimo
            QTimer.singleShot(3000, self.revive)

    def _win(self, name):
        return next((w for w in self.app.topLevelWindows() if w.objectName() == name), None)

    def revive(self):
        prim = self.app.primaryScreen()
        if prim is None or prim not in self.app.screens():
            return                                       # nessuno schermo vero: riprova al prossimo evento
        for name in ("nexusNotch", "nexusFace"):
            w = self._win(name)
            if w is not None and w.screen() is not prim:
                w.setScreen(prim)
        import time
        self.last = time.time()
        print("schermo cambiato: ricreo il notch su", prim.name())
        from PySide6.QtCore import QMetaObject
        QMetaObject.invokeMethod(self.root, "reviveWindows")
        self.misses = 0

    def check(self):
        if self.shell_notch:
            return                                       # il notch è nella barra di GNOME
        notch, face = self._win("nexusNotch"), self._win("nexusFace")
        if notch is None:
            return
        if face is not None and face.isVisible():
            self.misses = 0                              # modalità schermo intero: il notch è nascosto apposta
            return
        scr = notch.screen()
        lost = scr is None or scr not in self.app.screens() or not notch.isVisible() or not notch.isExposed()
        self.misses = self.misses + 1 if lost else 0
        import time
        # due controlli di fila (non un attimo di passaggio) e non più di una volta al minuto
        # (a schermo spento per risparmio energetico il notch non viene disegnato: non serve insistere)
        if self.misses >= 2 and time.time() - self.last > 60:
            self.revive()


def main():
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setOrganizationName("nexus")
    app.setApplicationName("nexus-ui")
    # icona giusta nella barra (AppImage): solo se esiste la voce di menu, altrimenti il portale si lamenta nel journal
    if (Path.home() / ".local/share/applications/nexus-assistant.desktop").exists():
        app.setDesktopFileName("nexus-assistant")
    for f in sorted((HERE / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))
    engine = QQmlApplicationEngine()
    bridge = Bridge()
    engine.rootContext().setContextProperty("nexus", bridge)
    clip = Clip()
    engine.rootContext().setContextProperty("clip", clip)
    tr = Tr()
    engine.rootContext().setContextProperty("tr", tr)
    in_shell = shell_notch()
    engine.rootContext().setContextProperty("shellNotch", in_shell)
    engine.addImportPath(str(HERE / "qml"))
    main_qml = "MainLayer.qml" if USE_LAYER else "MainPlain.qml"
    engine.load(QUrl.fromLocalFile(str(HERE / "qml" / main_qml)))
    if not engine.rootObjects():
        sys.exit(1)
    keeper = WindowKeeper(app, engine.rootObjects()[0], in_shell)   # noqa: F841  (deve restare vivo)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
