"""Attivazione vocale: audio distorto, silenzi e soglie."""
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from nexus import wakevoice  # noqa: E402

RNG = np.random.default_rng(0)


def noise(seconds, level):
    return np.clip(RNG.standard_normal(int(seconds * 16000)) * level, -32768, 32767).astype(np.int16)


class Voce(unittest.TestCase):
    def test_audio_distorto(self):
        self.assertTrue(wakevoice.saturated(noise(1, 30000)))
        self.assertFalse(wakevoice.saturated(noise(1, 8000)))

    def test_taglia_il_silenzio_anche_con_microfono_rumoroso(self):
        clip = np.concatenate([noise(1, 1200), noise(0.8, 9000), noise(1, 1200)])
        self.assertAlmostEqual(len(wakevoice._trim(clip)) / 16000, 0.8, delta=0.1)

    def test_le_registrazioni_distorte_non_contano(self):
        with mock.patch.object(wakevoice, "DIR", mock.MagicMock()) as folder, \
                mock.patch.object(wakevoice.np, "load", side_effect=[noise(1, 30000), noise(1, 6000)]):
            folder.glob.return_value = ["a", "b"]
            self.assertEqual(len(wakevoice.usable()), 1)

    def test_scheda_video_piena_passa_al_processore(self):
        from types import SimpleNamespace
        from nexus.stt import Stt

        def model(error=None):
            def transcribe(*a, **k):
                if error:
                    raise RuntimeError(error)
                return [SimpleNamespace(text=" apri Firefox ", no_speech_prob=0.1)], None
            return SimpleNamespace(transcribe=transcribe)

        stt = Stt.__new__(Stt)
        import threading
        stt.cfg, stt.device, stt.lock = {"language": "it"}, "cuda", threading.Lock()
        stt.model = model("CUDA failed with error out of memory")
        stt._load_cpu = lambda name: setattr(stt, "model", model())
        self.assertEqual(stt.transcribe(noise(1, 3000)), "apri Firefox")


if __name__ == "__main__":
    unittest.main()
