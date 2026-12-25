"""Timer e promemoria: salvati su disco, così restano anche se NEXUS o il PC si riavviano."""
import json
import threading
import time
import uuid
from datetime import datetime

from .config import DATA

FILE = DATA / "reminders.json"
_service = None
_lock = threading.Lock()


class Reminders:
    def __init__(self, fire, path=FILE):
        self.fire, self.path = fire, path
        self.cv = threading.Condition()
        try:
            self.items = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.items = []
        threading.Thread(target=self._loop, daemon=True, name="reminders").start()

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def add(self, seconds, text):
        item = {"id": uuid.uuid4().hex[:8], "at": time.time() + max(1.0, seconds), "text": text}
        with self.cv:
            self.items.append(item)
            self._save()
            self.cv.notify_all()
        return item

    def pending(self):
        with self.cv:
            return sorted(self.items, key=lambda i: i["at"])

    def cancel(self, query=""):
        """Senza testo annulla l'unico che c'è; "tutti" li annulla tutti; altrimenti quelli che contengono il testo."""
        q = (query or "").strip().lower()
        with self.cv:
            if q in ("tutti", "tutto", "all"):
                gone = list(self.items)
            elif not q:
                gone = list(self.items) if len(self.items) == 1 else []
            else:
                gone = [i for i in self.items if q in i["text"].lower()]
            if gone:
                self.items = [i for i in self.items if i not in gone]
                self._save()
                self.cv.notify_all()
        return gone

    def _loop(self):
        while True:
            with self.cv:
                now = time.time()
                due = [i for i in self.items if i["at"] <= now]
                if not due:
                    wait = min((i["at"] - now for i in self.items), default=3600)
                    self.cv.wait(min(wait, 5))           # a piccoli passi: dopo la sospensione il tempo salta
                    continue
                self.items = [i for i in self.items if i not in due]
                self._save()
            for item in due:
                try:
                    self.fire(item, time.time() - item["at"] > 90)
                except Exception as e:
                    print("promemoria:", e)


def describe(item):
    left = max(0, int(item["at"] - time.time()))
    if left >= 3600:
        togo = f"{left // 3600} ore e {left % 3600 // 60} minuti"
    elif left >= 60:
        togo = f"{left // 60} minuti" + (f" e {left % 60} secondi" if left < 300 and left % 60 else "")
    else:
        togo = f"{left} secondi"
    return f"{item['text']} (alle {datetime.fromtimestamp(item['at']):%H:%M}, tra {togo})"


def service(nexus):
    """Uno solo per tutto NEXUS; alla prima chiamata riprende quelli salvati."""
    global _service

    def fire(item, late):
        from .tools.extra import notify
        text = ("Mentre ero spento è scaduto: " if late else "Promemoria: ") + item["text"]
        notify("Promemoria", text)
        nexus.bus.emit("reply", text=text)
        if nexus.voice is not None:
            nexus.voice.beep("wake")
        nexus.say(None, text)                            # in coda alle altre risposte, non sopra

    with _lock:
        if _service is None:
            _service = Reminders(fire)
        return _service
