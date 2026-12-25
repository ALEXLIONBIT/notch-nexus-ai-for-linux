"""Spazi di lavoro, timer e promemoria."""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from nexus import instant, reminders, gnome  # noqa: E402
from nexus.tools import Tools, windows  # noqa: E402

NO_APP = lambda name, cfg: None


def say(text):
    m = instant.match(text, "Jimmy", None, NO_APP)
    return m and m[:2]


class Frasi(unittest.TestCase):
    def test_portala_qui(self):
        for text in ("Sposta la calcolatrice in questo spazio virtuale.", "sposta calcolatrice qui",
                     "porta la calcolatrice sul mio desktop", "puoi spostare la calcolatrice in questo spazio di lavoro?",
                     "portami qui la calcolatrice".replace("qui la calcolatrice", "la calcolatrice qui")):
            got = say(text)
            self.assertTrue(got, text)
            self.assertEqual((got[1]["app"].lower(), got[1]["action"]), ("calcolatrice", "porta_qui"), text)

    def test_mandala_in_un_altro_spazio(self):
        self.assertEqual(say("sposta Firefox nello spazio due")[1],
                         {"app": "Firefox", "action": "sposta_spazio", "space": 2})

    def test_timer(self):
        self.assertEqual(say("metti un timer di 5 minuti")[1]["minutes"], 5)
        self.assertEqual(say("timer di mezz'ora")[1]["minutes"], 30)
        self.assertEqual(say("Ricordami tra 10 minuti di chiamare Marco.")[1], {"minutes": 10, "text": "chiamare Marco"})
        self.assertEqual(say("ricordami di buttare la pasta tra un'ora".replace("un'ora", "un ora"))[1]["minutes"], 60)
        self.assertEqual(say("quanto manca al timer?")[0], "list_reminders")
        self.assertEqual(say("annulla il timer"), ("cancel_reminder", {"text": ""}))
        self.assertEqual(say("cancella i promemoria"), ("cancel_reminder", {"text": "tutti"}))


class Promemoria(unittest.TestCase):
    def test_restano_dopo_il_riavvio_e_scattano(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "r.json"
            first = reminders.Reminders(lambda *a: None, path)
            first.add(3600, "pasta")
            first.add(3600, "Marco")
            self.assertEqual(first.cancel(""), [])                       # due: non indovina quale
            self.assertEqual([i["text"] for i in first.cancel("marco")], ["Marco"])
            again = reminders.Reminders(lambda *a: None, path)
            self.assertEqual([i["text"] for i in again.pending()], ["pasta"])
            fired, done = [], threading.Event()
            again.fire = lambda item, late: (fired.append(item["text"]), done.set())
            again.add(1, "tè")
            self.assertTrue(done.wait(8))
            self.assertEqual(fired, ["tè"])
            self.assertEqual([i["text"] for i in again.pending()], ["pasta"])


class Scaricare(unittest.TestCase):
    ROWS = [["io.github.qwersyk.Newelle", "Newelle"], ["ai.jan.Jan", "Jan"], ["com.obsproject.Studio", "OBS Studio"],
            ["com.google.Chrome", "Google Chrome"], ["org.videolan.VLC", "VLC"]]

    def test_solo_l_app_giusta(self):
        from nexus.tools import install
        for wanted, got in (("vlc", "VLC"), ("OBS", "OBS Studio"), ("chrome", "Google Chrome")):
            self.assertEqual(install._pick(wanted, self.ROWS)[1], got)
        for wanted in ("ChatGPT", "Spotify", "video"):
            self.assertIsNone(install._pick(wanted, self.ROWS), wanted)

    def test_sito_senza_app_diventa_app_web(self):
        from nexus.tools import install
        with tempfile.TemporaryDirectory() as folder:
            said = install._web_shortcut(mock.Mock(), "chatgpt", "chatgpt.com", Path(folder))
            entry = (Path(folder) / "nexus-web-chatgpt.desktop").read_text()
        self.assertIn("Name=ChatGPT", entry)
        self.assertIn("https://chatgpt.com", entry)
        self.assertIn("app web", said)

    def test_frasi(self):
        for text in ("Alexa, mi scarichi ChatGPT?".replace("Alexa, ", ""), "installa VLC", "puoi scaricarmi Spotify",
                     "scarica l'app di Discord"):
            self.assertEqual(say(text) and say(text)[0], "install_app", text)
        self.assertEqual(say("mi scarichi ChatGPT")[1], {"name": "ChatGPT"})
        for text in ("scarica il video", "scarica il file di ieri", "scarica la musica"):
            self.assertIsNone(say(text), text)


class Spazi(unittest.TestCase):
    WIN = {"id": 7, "title": "Calcolatrice", "app": "org.gnome.Calculator", "app_id": "org.gnome.Calculator.desktop",
           "min": False, "active": False, "ws": 2, "here": False, "cur": 1}

    def patched(self, win=None):
        done = []
        return done, mock.patch.multiple(gnome, available=lambda: True, windows=lambda: [dict(win or self.WIN)],
                                         action=lambda i, a: done.append((i, a)) or True)

    def test_dice_dove_sono(self):
        done, patch = self.patched()
        with patch:
            text = windows.list_windows(mock.Mock())
        self.assertIn("Sei nello spazio di lavoro 1", text)
        self.assertIn("spazio 2", text)

    def test_porta_e_manda(self):
        done, patch = self.patched()
        with patch:
            windows.window_action(mock.Mock(), "calculator", "porta_qui")
            windows.window_action(mock.Mock(), "calcolatrice", "sposta_spazio", 3)
            self.assertTrue(windows.bring_app_here({"id": "org.gnome.Calculator"}))
            self.assertFalse(windows.bring_app_here({"id": "firefox"}))
        self.assertEqual(done, [(7, "activate"), (7, "workspace:3"), (7, "activate")])

    def test_estensione_vecchia(self):
        old = {k: v for k, v in self.WIN.items() if k not in ("ws", "here", "cur", "app_id")}
        done, patch = self.patched(old)
        with patch:
            self.assertIn("rientra", windows.window_action(mock.Mock(), "calcolatrice", "porta_qui"))
        self.assertEqual(done, [])


if __name__ == "__main__":
    unittest.main()
