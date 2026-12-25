"""Il controllo del PC: conferme, pausa e stop, comandi istantanei, correzioni.

    backend/.venv/bin/python -m unittest discover tests
Non muove mouse o tasti e non apre finestre.
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from nexus import guard, instant, tasks, takeover      # noqa: E402
from nexus.brain import Brain                          # noqa: E402
from nexus.tools import REGISTRY, Tools, ToolResult    # noqa: E402
from nexus.tools import uia                            # noqa: E402


class Ctx:
    def __init__(self, answer=False, **cfg):
        self.cfg, self.answer, self.asked = cfg, answer, []

    def confirm(self, question, always=False):
        self.asked.append((question, always))
        return self.answer


class Guardia(unittest.TestCase):
    def test_pulsanti_delicati(self):
        for label, category in (("Invia", guard.SEND), ("Send message", guard.SEND), ("Elimina", guard.DELETE),
                                ("Svuota cestino", guard.DELETE), ("Delete account", guard.DELETE),
                                ("Acquista ora", guard.PAY), ("Conferma l'ordine", guard.PAY),
                                ("Pubblica", guard.PUBLISH), ("Post", guard.PUBLISH)):
            self.assertEqual(guard.risk(label), category, label)

    def test_pulsanti_normali(self):
        for label in ("Annulla", "Cancel", "Apri", "Posta in arrivo", "Ordina per nome", "Elimina filtri", "Salva",
                      "Cancella ricerca", "Payload", "Re: ti mando domani il file che mi avevi chiesto di inviare ieri"):
            self.assertEqual(guard.risk(label), "", label)

    def test_tasti(self):
        with mock.patch.object(uia, "active_title", return_value="Editor di testi"):
            self.assertEqual(guard.question("press_keys", {"combo": "enter"}), "")
            self.assertEqual(guard.question("type_text", {"text": "ciao", "enter": True}), "")
        with mock.patch.object(uia, "active_title", return_value="#generale - Discord"):
            self.assertIn("inviare", guard.question("press_keys", {"combo": "Enter"}))
            self.assertIn("ciao", guard.question("type_text", {"text": "ciao", "enter": True}))
            self.assertIn("ciao", guard.question("type_text", {"text": "ciao\n"}))
        self.assertTrue(guard.question("press_keys", {"combo": "shift+delete"}))
        self.assertTrue(guard.question("press_keys", {"combo": "ctrl+enter"}))
        self.assertTrue(guard.question("type_text", {"text": "ls", "enter": True, "terminal": True}))

    def test_elementi_e_browser(self):
        uia._last = {1: {"id": 1, "role": "button", "name": "Invia"}, 2: {"id": 2, "role": "entry", "name": "Cerca"}}
        with mock.patch.object(uia, "active_title", return_value="Posta"):
            self.assertIn("Invia", guard.question("ui_press", {"id": 1}))
            self.assertEqual(guard.question("ui_press", {"id": 2}), "")
            self.assertEqual(guard.question("ui_write", {"id": 2, "text": "gatti", "enter": True}), "")
        self.assertTrue(guard.question("browser_click", {"element": "Send button"}))
        self.assertEqual(guard.question("browser_click", {"element": "Search submit button"}), "")
        self.assertEqual(guard.question("browser_type", {"element": "Search box", "text": "x", "submit": True}), "")
        self.assertTrue(guard.question("browser_type", {"element": "Comment field", "text": "x", "submit": True}))

    def test_il_tool_non_parte_senza_conferma(self):
        ran = []
        with mock.patch.dict(REGISTRY, {"click_text": (lambda ctx, text: ran.append(text) or "ok", {})}):
            tools = Tools.__new__(Tools)
            no = Ctx(answer=False)
            res = Tools.call(tools, "click_text", {"text": "Elimina"}, no)
            self.assertEqual(ran, [])
            self.assertIn("NON eseguito", res.text)
            self.assertTrue(no.asked[0][1], "deve chiedere anche in Automode")
            Tools.call(tools, "click_text", {"text": "Elimina"}, Ctx(answer=True))
            Tools.call(tools, "click_text", {"text": "Apri"}, no)
            self.assertEqual(ran, ["Elimina", "Apri"])

    def test_automode_non_salta_le_conferme_fisse(self):
        from nexus.main import Nexus
        n = mock.Mock()
        n.cfg = {"auto_mode": True}
        self.assertTrue(Nexus.confirm(n, "apro?"))
        n.bus.emit.reset_mock()
        import threading
        n.confirm_lock, n.pending = threading.Lock(), {}
        n.listen_once = lambda *a, **k: "no"
        self.assertFalse(Nexus.confirm(n, "invio?", always=True))


class Ripresa(unittest.TestCase):
    def test_mouse_e_tremolio(self):
        d = takeover.Detector()
        self.assertIsNone(d.feed(1, d.EV_REL, 0, 3, 10.0))           # un urto
        self.assertIsNone(d.feed(1, d.EV_REL, 0, 3, 11.0))           # un altro, più tardi
        self.assertIsNone(d.feed(1, d.EV_REL, 0, 20, 12.0))
        self.assertEqual(d.feed(1, d.EV_REL, 1, 25, 12.1), "move")
        self.assertEqual(d.moved_at, 12.1)

    def test_touchpad(self):
        d = takeover.Detector()
        self.assertIsNone(d.feed(1, d.EV_ABS, 0, 500, 1.0))          # il primo tocco non è un movimento
        self.assertEqual(d.feed(1, d.EV_ABS, 0, 600, 1.05), "move")
        d.feed(1, d.EV_KEY, d.FINGER, 0, 1.1)
        d.reset()
        self.assertIsNone(d.feed(1, d.EV_ABS, 0, 100, 5.0))          # dito rimesso altrove

    def test_esc_due_volte(self):
        d = takeover.Detector()
        self.assertIsNone(d.feed(1, d.EV_KEY, d.KEY_ESC, 1, 1.0))
        self.assertIsNone(d.feed(1, d.EV_KEY, d.KEY_ESC, 0, 1.1))
        self.assertEqual(d.feed(1, d.EV_KEY, d.KEY_ESC, 1, 1.4), "stop")
        self.assertIsNone(d.feed(1, d.EV_KEY, d.KEY_ESC, 1, 3.0))
        self.assertIsNone(d.feed(1, d.EV_KEY, d.KEY_ESC, 1, 5.0))    # troppo lontani
        self.assertIsNone(d.feed(1, d.EV_KEY, 30, 1, 5.1))           # un tasto qualsiasi non fa niente

    def test_senza_dispositivi_non_parte(self):
        w = takeover.Watcher(lambda: None, devices=lambda: [])
        self.assertFalse(w.start())
        self.assertFalse(w.busy())


class Istantanei(unittest.TestCase):
    @staticmethod
    def find(name, cfg=None):
        return {"firefox": {"name": "Firefox"}, "impostazioni": {"name": "Impostazioni"}}.get(name.lower())

    def match(self, text):
        return instant.match(text, "Robot", {}, find_app=self.find)

    def test_frasi_semplici(self):
        self.assertEqual(self.match("Apri Firefox.")[:2], ("open_app", {"name": "Firefox"}))
        self.assertEqual(self.match("Ehi Robot, apri il Firefox per favore")[0], "open_app")
        self.assertEqual(self.match("Scorri giù")[1], {"direction": "giu"})
        self.assertEqual(self.match("nuova scheda")[1], {"combo": "ctrl+t"})
        self.assertEqual(self.match("volume al 40%")[:2], ("set_volume", {"percent": 40}))

    def test_il_resto_va_al_modello(self):
        for text in ("apri Firefox e cerca gatti", "apri il file della spesa", "apri youtube e metti musica", "scorri giù fino in fondo",
                     "che cosa vedi?", "chiudi Firefox", "copia il file in Documenti", ""):
            self.assertIsNone(self.match(text), text)

    def test_i_tool_citati_esistono(self):
        Tools(None)                                                   # registra tutti i tool
        for _, name, _, _ in instant._RULES:
            self.assertIn(name, REGISTRY, name)
        self.assertIn("set_volume", REGISTRY)
        self.assertIn("open_app", REGISTRY)


class Correzioni(unittest.TestCase):
    def test_riconosce(self):
        for text in ("No, l'altro", "anzi apri Firefox", "aspetta, a destra", "non quello", "volevo dire domani",
                     "invece in blu"):
            self.assertTrue(tasks.is_correction(text), text)
        for text in ("apri Firefox", "no", "che ore sono?", "novità di oggi", "non ho capito come si fa"):
            self.assertFalse(tasks.is_correction(text), text)

    def test_entra_nel_compito_in_corso(self):
        from nexus.main import Nexus
        running, new = tasks.Task("compila il modulo"), tasks.Task("no, l'altro")
        n = mock.Mock()
        n.hands.owner = running
        self.assertTrue(Nexus.correct(n, "no, l'altro", new))
        self.assertEqual(running.take_corrections(), ["no, l'altro"])
        n.hands.owner = None
        self.assertFalse(Nexus.correct(n, "no, l'altro", new))

    def test_il_cervello_la_legge_e_salta_le_azioni_vecchie(self):
        task = tasks.Task("apri la prima")
        seen, ran = [], []

        class Model(Brain):
            def _chat(self, msgs, t, schemas=None):
                seen.append([m.get("content", "") for m in msgs])
                if len(seen) == 1:
                    t.corrections.append("no, la seconda")     # arriva mentre il modello pensa
                    return "", [{"id": "1", "name": "click_text", "arguments": {"text": "prima"}}]
                return "Fatto.", []

        tools = mock.Mock()
        tools.call = lambda name, args, ctx: ran.append(args) or ToolResult("ok")
        cfg = {"max_steps": 4, "memory_minutes": 5, "agent_name": "Robot", "user_name": "", "language": "it",
               "personality": ""}
        ctx = mock.Mock(spec=["step", "confirm"])
        Model(cfg, tools, ctx).run("apri la prima", task, {"history": [], "last": 0})
        self.assertEqual(ran, [])
        self.assertTrue(any("la seconda" in c for c in seen[1]))


class Compito(unittest.TestCase):
    """Il giro completo dentro main.py, con voce, modello e dispositivi finti."""

    def nexus(self):
        import threading
        from nexus.main import Nexus
        Tools(None)                                               # come all'avvio: tutti i tool registrati
        n = object.__new__(Nexus)
        n.cfg = {"agent_name": "Robot", "takeover": True, "instant_commands": True, "memory_minutes": 5,
                 "auto_mode": False}
        n.bus, n.brain, n.takeover = mock.Mock(), mock.Mock(), mock.Mock(active=True)
        n.brain.lock = threading.Lock()
        n.brain.tools.call.return_value = ToolResult("Fatto.")
        n.takeover.busy.return_value = False
        n.hands, n.controlling, n.agents, n.voice, n.ears = tasks.Hands(), False, None, None, None
        n.tasks, n.tasks_lock, n.lanes = {}, threading.RLock(), {}
        n.speech, n.mic = threading.Lock(), threading.Lock()
        n._chat_add, n.log_chat, n.set_state, n._idle_text = mock.Mock(), mock.Mock(), mock.Mock(), lambda: ""
        return n

    def task(self, n, text):
        from nexus.main import Ctx as TaskCtx
        t = tasks.Task(text)
        t.ctx = TaskCtx(n, t)
        n.tasks[t.id] = t
        return t

    def test_comando_istantaneo_senza_modello(self):
        n = self.nexus()
        n.session(self.task(n, "scorri giù"))
        self.assertEqual(n.brain.tools.call.call_args[0][:2], ("scroll", {"direction": "giu"}))
        n.brain.run.assert_not_called()
        n.takeover.start.assert_called_once()
        n.takeover.stop.assert_called_once()                       # finito il compito, non guarda più il mouse
        self.assertIsNone(n.hands.owner)
        self.assertEqual(n.lanes[0]["history"][0]["content"], "scorri giù")
        self.assertIn(mock.call("control", on=False, stop_keys=False), n.bus.emit.call_args_list)

    def test_il_resto_va_al_modello(self):
        n = self.nexus()
        n.brain.run.return_value = "Ecco."
        n.session(self.task(n, "che cosa vedi sullo schermo"))
        n.brain.run.assert_called_once()
        n.takeover.start.assert_not_called()

    def test_mouse_in_uso(self):
        n = self.nexus()
        n.takeover.busy.return_value = True
        t = self.task(n, "clicca")
        self.assertTrue(n.before_tool(t, "click", {}).startswith("SKIP:"))
        n.takeover.wait_idle.assert_called_once()
        self.assertEqual(n.before_tool(t, "ui_press", {}), "")       # per numero resta valido
        n.takeover.wait_idle.reset_mock()
        self.assertEqual(n.before_tool(t, "ui_elements", {}), "")    # leggere non aspetta
        n.takeover.wait_idle.assert_not_called()


class Elenchi(unittest.TestCase):
    def test_resta_solo_l_ultimo(self):
        msgs = [{"role": "tool", "content": "Premuto.\nELEMENTI di “A” (x). dati\n1 button “Uno”"},
                {"role": "tool", "content": "ELEMENTI di “B” (x). dati\n1 button “Due”"}]
        Brain._only_last_listing(msgs)
        self.assertEqual(msgs[0]["content"], "Premuto.\n(elenco precedente rimosso)")
        self.assertIn("Due", msgs[1]["content"])

    def test_formato(self):
        text = uia.render({"ok": True, "app": "gedit", "title": "Note", "truncated": False, "elements": [
            {"id": 1, "role": "button", "name": "Salva"},
            {"id": 2, "role": "entry", "name": "Titolo", "value": "Spesa", "flags": ["attivo"]}]})
        self.assertTrue(text.startswith(uia.HEADER + " di “Note”"))
        self.assertIn("2 entry “Titolo” = “Spesa” (attivo)", text)
        self.assertEqual(uia.describe(1), ("button", "Salva"))
        self.assertEqual(uia.describe("boh"), ("", ""))


class Terminale(unittest.TestCase):
    def test_non_aspetta_le_app_lanciate(self):
        import time
        from nexus.tools import shell
        start = time.time()
        r = shell._bash("sleep 8 & echo lanciata", timeout=30)
        self.assertLess(time.time() - start, 5)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "lanciata"))

    def test_frasi_con_mi(self):
        from nexus import instant
        app = lambda name, cfg: {"name": "Calcolatrice"}
        for text in ("Mi apri la calcolatrice.", "puoi aprirmi la calcolatrice", "Aprimi la calcolatrice"):
            self.assertEqual(instant.match(text, "Jimmy", None, app)[:2], ("open_app", {"name": "calcolatrice"}), text)
    def test_il_sinonimo_di_kde_non_nasconde_il_nome_detto(self):
        from nexus.tools import apps
        calc = {"id": "org.gnome.Calculator", "name": "Calcolatrice", "search": "calcolatrice calculator"}
        with mock.patch.object(apps, "scan_apps", return_value={"c": calc}):
            self.assertEqual(apps.find_app("calcolatrice"), calc)
    def test_chiude_la_finestra_anche_se_il_processo_ha_un_altro_nome(self):
        from nexus.tools import extra
        closed = []
        ws = [{"id": 1, "app": "firefox", "title": "Cloudflare dashboard — Firefox", "active": False},
              {"id": 2, "app": "warp-taskbar", "title": "Cloudflare One Client", "active": False}]
        fake = mock.Mock(windows=lambda: ws, action=lambda i, a: closed.append((i, a)) or True)
        self.assertEqual(extra._close_windows(fake, "Cloudflare One Client"), ["Cloudflare One Client"])
        ws.reverse()                                                    # anche col browser in primo piano
        self.assertEqual(extra._close_windows(fake, "Cloudflare", "Cloudflare One Client"), ["Cloudflare One Client"])
        self.assertEqual(extra._close_windows(fake, "Spotify"), [])
        self.assertEqual(closed, [(2, "close"), (2, "close")])
    def test_un_sito_si_apre_per_nome(self):
        from nexus import instant
        from nexus.tools import apps
        chrome = {"id": "google-chrome", "name": "Google Chrome", "search": "google chrome web browser"}
        zap = {"id": "zapzap", "name": "ZapZap", "search": "zapzap whatsapp client"}
        self.assertEqual(apps.web_app("Google Drive", chrome), "drive.google.com")       # non apre Chrome per somiglianza
        self.assertIsNone(apps.web_app("WhatsApp", zap))                                 # c'è un'app vera
        self.assertIsNone(apps.web_app("Firefox", None))
        m = instant.match("Mi apri Google Calendar.", "Jimmy", None, lambda n, c: None)
        self.assertEqual(m[:2], ("open_app", {"name": "Google Calendar"}))


class Schermo(unittest.TestCase):
    def test_frasi_per_scrivere_disegnare_e_note(self):
        from nexus import instant
        none = lambda n, c: None
        for text, want in (
                ("Scrivi ciao a tutti sullo schermo.", ("write_on_screen", {"text": "ciao a tutti"})),
                ("Jimmy, scrivi sullo schermo: torno subito", ("write_on_screen", {"text": "torno subito"})),
                ("Metti una nota: chiama Marco", ("note_on_screen", {"text": "chiama Marco"})),
                ("Attacca un post-it sullo schermo comprare il latte", ("note_on_screen", {"text": "comprare il latte"})),
                ("Disegna un cuore rosso sullo schermo", ("draw_on_screen", {"shape": "cuore", "color": "rosso"})),
                ("Disegnami un quadrato sullo schermo", ("draw_on_screen", {"shape": "riquadro"})),
                ("Mi disegno un pupazzo di neve sullo schermo.", ("draw_on_screen", {"shape": "pupazzo_di_neve"})),
                ("Fammi un albero di Natale sullo schermo", ("draw_on_screen", {"shape": "albero_di_natale"})),
                ("Disegna Babbo Natale sullo schermo", ("draw_on_screen", {"shape": "babbo_natale"})),
                ("Disegnami un cane sullo schermo", ("draw_on_screen", {"shape": "cane"})),
                ("Prendi appunti Marco.", ("note_on_screen", {"text": "Marco"})),
                ("Cancella le note", ("clear_drawings", {})), ("Pulisci lo schermo", ("clear_drawings", {}))):
            self.assertEqual(instant.match(text, "Jimmy", None, none)[:2], want, text)
        for text in ("Scrivi una nota di ringraziamento a Marco", "Scrivi una mail a Luca", "Disegna un gatto"):
            self.assertIsNone(instant.match(text, "Jimmy", None, none), text)

    def test_metti_sullo_schermo_apre(self):
        from nexus import instant
        app = lambda name, cfg: {"name": "Calcolatrice"}
        for text in ("Metti la calcolatrice sullo schermo.", "Porta la calcolatrice in primo piano"):
            self.assertEqual(instant.match(text, "Jimmy", None, app)[:2], ("open_app", {"name": "calcolatrice"}), text)

    def test_figure(self):
        from nexus.tools import guide
        for shape in guide.DRAWINGS:
            if shape != "percorso":
                self.assertTrue(guide.drawing(shape)["strokes"], shape)
        self.assertEqual(guide.drawing("freccia", 100, 200, x2=500, y2=600),
                         {"kind": "path", "strokes": [[[100, 200], [500, 600]]], "arrow": True})
        self.assertEqual(guide.drawing("percorso", points="(10,20) 30,40; rotto 9999,-5")["strokes"],
                         [[[10, 20], [30, 40], [1000, 0]]])
        self.assertIsNone(guide.drawing("percorso", points="10,10"))
        self.assertIsNone(guide.drawing("gatto"))
        self.assertEqual(guide.drawing("cerchio", "nan", None)["center"], [500, 500])

    def test_evento_in_calendario(self):
        from datetime import datetime
        from urllib.parse import parse_qs, urlparse
        from nexus import instant
        from nexus.tools import events
        none = lambda n, c: None
        for text, args in (
                ("Su Google Calendar crea un evento fra un'ora chiamato Marco.", {"title": "Marco", "in_minutes": 60}),
                ("Jimmy, fai un evento chiamato cena con Luca tra 30 minuti", {"title": "cena con Luca", "in_minutes": 30}),
                ("Metti un appuntamento domani alle 18 e mezza chiamato dentista",
                 {"title": "dentista", "time": "18:30", "date": "domani"}),
                ("Creami un evento chiamato Marco alle 9:15 su Google Calendar", {"title": "Marco", "time": "9:15"})):
            self.assertEqual(instant.match(text, "Jimmy", None, none), ("calendar_event", args, None), text)
        self.assertIsNone(instant.match("Crea un evento per Marco quando puoi", "Jimmy", None, none))
        now = datetime(2026, 12, 25, 23, 30)
        self.assertEqual(events.when(60, now=now), datetime(2026, 12, 26, 0, 30))
        self.assertEqual(events.when(clock="18:00", now=now), datetime(2026, 12, 26, 18, 0))
        self.assertEqual(events.when(clock="23:45", now=now), datetime(2026, 12, 25, 23, 45))
        self.assertEqual(events.when(clock="9", day="2027-01-02", now=now), datetime(2027, 1, 2, 9, 0))
        self.assertIsNone(events.when(now=now))
        url = urlparse(events.template_url("Marco & co", datetime(2026, 12, 25, 22, 10)))
        query = parse_qs(url.query)
        self.assertEqual((url.hostname, query["text"], query["dates"]),
                         ("calendar.google.com", ["Marco & co"], ["20261225T221000/20261225T231000"]))

    def test_calendario_salva_solo_sulla_sua_pagina(self):
        from nexus.tools import events

        def run(*titles):
            seen, pressed = list(titles), []
            title = lambda: seen.pop(0) if len(seen) > 1 else seen[0]
            ok = events._save("Posta", pressed.append, title=title, wait=0.05, settle=0, pause=lambda s: None)
            return ok, pressed

        editor, week = "Google Calendar - Dettagli evento — Firefox", "Google Calendar - Settimana — Firefox"
        self.assertEqual(run("Posta", editor, editor, week), (True, ["ctrl+s"]))
        self.assertEqual(run("Posta", "Accedi: Account Google"), (False, []))       # non ha fatto l'accesso
        self.assertEqual(run(editor, "Terminale"), (False, []))                      # è passato ad altro

    def test_server_di_casa(self):
        from nexus.providers import self_hosted
        for url in ("http://127.0.0.1:11434", "http://192.168.1.10:1234/v1", "http://100.111.169.63:11436/v1"):
            self.assertTrue(self_hosted(url), url)
        for url in ("https://api.openai.com/v1", "https://integrate.api.nvidia.com/v1", ""):
            self.assertFalse(self_hosted(url), url)

    def test_il_ripiego_non_cambia_la_scelta(self):
        from nexus import brain
        remote = {"id": "r", "name": "pc alo", "kind": "openai", "base_url": "http://100.64.0.2:1/v1", "model": "x"}
        local = {"id": "l", "name": "qui", "kind": "ollama", "base_url": "http://127.0.0.1:11434", "model": "y"}

        class Cfg(dict):
            def active_provider(self): return next(p for p in self["providers"] if p["id"] == self["provider"])
        used = []

        def make(p, cfg):
            def chat(*a):
                used.append(p["id"])
                if p["id"] == "r":
                    raise RuntimeError("Request timed out")
                return "ok", []
            return mock.Mock(chat=chat)

        b = object.__new__(brain.Brain)
        b.cfg, b.tools, b.ctx = Cfg(provider="r", providers=[remote, local]), mock.Mock(schemas=[]), None
        task = mock.Mock(cancelled=False, fallback=None, ctx=mock.Mock(confirm=lambda q: True))
        with mock.patch.object(brain, "make_provider", make):
            for _ in range(2):
                self.assertEqual(b._chat([{"role": "user", "content": "ciao"}], task)[0], "ok")
        self.assertEqual((used, b.cfg["provider"]), (["r", "l", "l"], "r"))

    def test_figure_da_svg(self):
        from nexus.tools import pictures
        for name, svg in pictures.PICTURES.items():
            items = pictures.picture(svg)
            points = [p for i in items for s in i["strokes"] for p in s]
            self.assertGreater(len(points), 30, name)
            self.assertLessEqual(max(abs(v) for p in points for v in p), 226, name)     # sta nel formato chiesto
        items = pictures.picture('<svg xmlns="http://www.w3.org/2000/svg"><g stroke="#ff0000"><path d="M0 0 h10 v10 z"/>'
                                 '</g><circle cx="5" cy="5" r="2" fill="white"/></svg>', size=100)
        self.assertEqual([i["color"] for i in items], ["rosso", "bianco"])
        self.assertEqual(items[0]["strokes"][0], [[-50, -50], [50, -50], [50, 50], [-50, -50]])
        # come lo scrive un modello piccolo: un attributo ripetuto, un elemento rotto, tutto nero
        items = pictures.picture('<line x1="0" y1="0" x2="10" y1="10" stroke="black"/><circle cx= r="x"/>', size=100)
        self.assertEqual(items[0]["strokes"], [[[-50, -50], [50, 50]]])
        self.assertEqual(items[0]["color"], "giallo")
        for bad in ("", "un gatto", "<circle r='0'/>", "<text>ciao</text>", "<path d='M 1'/>"):
            self.assertEqual(pictures.picture(bad), [], bad)

    def test_la_finestra_nuova_va_davanti(self):
        from nexus.tools import windows
        old = {"id": 1, "app_id": "a.desktop"}
        new = {"id": 2, "app_id": "org.gnome.Calculator.desktop"}
        done = []
        fake = mock.Mock(windows=lambda: [old, new], action=lambda i, a: done.append((i, a)) or True)
        with mock.patch.object(windows, "gnome", fake):
            self.assertTrue(windows.show_new_window({1}, "org.gnome.Calculator", wait=0))
            self.assertIs(windows.show_new_window({1, 2}, "x", wait=0), False)
            self.assertIsNone(windows.show_new_window(None, "x"))
        self.assertEqual(done, [(2, "activate")])

    def test_ritaglio_attorno_al_mouse(self):
        import tempfile
        from PIL import Image
        from nexus.tools import screen
        with tempfile.TemporaryDirectory() as d, mock.patch.object(screen, "CACHE", Path(d)):
            shot = Path(d) / "shot.png"
            Image.new("RGB", (3840, 2400), "white").save(shot)
            for point in ((0, 0), (960, 600), (1919, 1199)):       # anche agli angoli il ritaglio resta intero
                with Image.open(screen.mouse_crop(shot, *point, 1920, 1200)) as out:
                    self.assertEqual(out.size, (1024, 640), point)

    def test_estensione_vecchia_lo_dice(self):
        from nexus.tools import guide
        ctx = mock.Mock()
        with mock.patch.object(guide, "gnome", mock.Mock(available=lambda: True, can_draw=lambda: False)):
            for name, args in (("draw_on_screen", {"shape": "cuore"}), ("write_on_screen", {"text": "a"}),
                               ("note_on_screen", {"text": "a"})):
                self.assertTrue(REGISTRY[name][0](ctx, **args).startswith("Non posso ancora disegnare"), name)
        ctx.n.bus.emit.assert_not_called()

    def test_disegnare_non_conta_come_usare_il_mouse(self):
        for name in ("draw_on_screen", "draw_picture", "write_on_screen", "note_on_screen"):
            self.assertIn(name, REGISTRY)
            self.assertIn(name, tasks.SCREEN)
            self.assertNotIn(name, tasks.CONTROLS)



class NessunaChiave(unittest.TestCase):
    def test_toglie_la_chiave_salvata(self):
        from nexus import main

        class Cfg(dict):
            def get_provider(self, i):
                return next((p for p in self["providers"] if p["id"] == i), None)
            def save(self): pass
            def public(self): return {}

        def save(**draft):
            old = {"id": "a", "name": "A", "kind": "openai", "api_key": "segreta"}
            app = mock.Mock(cfg=Cfg(providers=[old], provider="a"))
            main.Nexus.provider_command(app, "provider_save", {"provider": {"id": "a", **draft}})
            return old

        self.assertEqual(save(api_key="")["api_key"], "segreta")               # campo vuoto: la tiene
        saved = save(api_key="", no_key=True)
        self.assertEqual(saved["api_key"], "")
        self.assertNotIn("no_key", saved)


if __name__ == "__main__":
    unittest.main()
