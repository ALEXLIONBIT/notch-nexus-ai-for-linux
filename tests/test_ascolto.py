"""Parlato continuo: quando una frase è una frase, e cosa se ne fa."""
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from nexus import instant, tasks  # noqa: E402
from nexus.audio import CHUNK, Ears  # noqa: E402
from nexus.main import Nexus  # noqa: E402

LOUD = np.full(CHUNK, 5000, np.int16)
QUIET = np.zeros(CHUNK, np.int16)


class Segmenti(unittest.TestCase):
    def ears(self):
        ears = Ears.__new__(Ears)
        ears.muted, ears._muted_at, ears._floor, ears._talk = False, 0.0, 100.0, None
        ears.preroll, ears.heard = [], []
        ears.vad = mock.Mock(predict=lambda chunk, frame_size: 0.9 if chunk[0] else 0.0)
        ears.on_heard = lambda audio, during: ears.heard.append((len(audio) / 16000, during))
        return ears

    def feed(self, ears, *parts):
        for chunk, n in parts:
            for _ in range(n):
                ears.preroll.append(chunk)
                ears._converse(chunk, float(np.abs(chunk).mean()))

    def test_una_frase_con_pausa_breve_resta_una(self):
        ears = self.ears()
        self.feed(ears, (QUIET, 10), (LOUD, 20), (QUIET, 6), (LOUD, 10), (QUIET, 20))
        self.assertEqual(len(ears.heard), 1)
        self.assertFalse(ears.heard[0][1])

    def test_un_colpo_non_e_una_frase(self):
        ears = self.ears()
        self.feed(ears, (LOUD, 2), (QUIET, 20))
        self.assertEqual(ears.heard, [])

    def test_mentre_parla_lui_e_segnata(self):
        ears = self.ears()
        ears.muted = True
        self.feed(ears, (LOUD, 10), (QUIET, 20))
        self.assertTrue(ears.heard[0][1])


class Frase(unittest.TestCase):
    def nexus(self, said):
        n = object.__new__(Nexus)
        n.cfg = {"agent_name": "Jimmy"}
        n.stt = mock.Mock(transcribe=lambda audio: said)
        n.brain, n._spawn, n.stop_command = mock.Mock(), mock.Mock(), mock.Mock()
        return n

    def test_richiesta(self):
        n = self.nexus("Apri la calcolatrice.")
        n.on_heard(None)
        n._spawn.assert_called_once_with("Apri la calcolatrice.", overheard=True)

    def test_rumore_ignorato(self):
        for said in ("Grazie.", "Grazie a tutti.", "", "Mmm", "..."):
            n = self.nexus(said)
            n.on_heard(None)
            n._spawn.assert_not_called()

    def test_la_sua_voce_non_diventa_un_compito(self):
        n = self.nexus("Apro la calcolatrice")
        n.on_heard(None, during=True)
        n._spawn.assert_not_called()
        n.stop_command.assert_not_called()
        n = self.nexus("basta")
        n.on_heard(None, during=True)
        n.stop_command.assert_called_once()

    def test_non_era_per_lui(self):
        self.assertTrue(tasks.is_ignored("IGNORA."))
        self.assertFalse(tasks.is_ignored("Ignora la mail? Va bene."))

    def test_comandi_a_voce(self):
        for text, mode in (("Parlato continuo", "continuo"), ("attiva il parlato continuo", "continuo"),
                           ("disattiva il parlato continuo", "parola"), ("smetti di ascoltarmi", "parola")):
            m = instant.match(text, "Jimmy", None, lambda n, c: None)
            self.assertEqual(m and m[:2], ("set_listening", {"mode": mode}), text)


if __name__ == "__main__":
    unittest.main()
