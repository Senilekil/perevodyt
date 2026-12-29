"""Offline voice pipeline tests. Never download weights or invoke a real model."""
import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import sys
from unittest.mock import patch

import numpy as np

import voice


def tone(_text):
    x = np.arange(voice.RATE * 2, dtype=np.float64) / voice.RATE
    return np.sin(2 * np.pi * 440 * x).astype(np.float32)


def ffmpeg_binary():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        return shutil.which("ffmpeg")


class VoiceTests(unittest.TestCase):
    def test_missing_voice_never_downloaded_during_inference(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(sys.modules, {"torch": object()}), \
                patch.object(voice.urllib.request, "urlopen", side_effect=OSError()) as net:
            with self.assertRaisesRegex(RuntimeError, "Install.cmd"):
                voice._load(Path(d))
            net.assert_not_called()

    def test_prepare_validates_cache_and_download(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            with patch.object(voice, "SHA256", hashlib.sha256(b"model").hexdigest()), \
                    patch.object(voice.urllib.request, "urlopen") as download:
                download.return_value = io.BytesIO(b"model")
                voice.prepare(folder)
                voice.prepare(folder)
                download.assert_called_once()
                (folder / voice.MODEL).write_bytes(b"corrupted")
                download.return_value = io.BytesIO(b"partial")
                with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                    voice.prepare(folder)
                self.assertFalse(any(folder.glob("*.part")))

    def test_numbers_and_english(self):
        self.assertEqual(voice._number("21012"), "двадцать одна тысяча двенадцать")
        self.assertEqual(voice._number("00006"), "ноль ноль ноль ноль шесть")
        self.assertEqual(voice._spoken("Смотри YouTube на 3 ПК!"), "Смотри ютуб на три ПК!")
        self.assertIn("ар ти икс", voice._spoken("RTX 5060"))
        self.assertEqual(voice._spoken("$21"), "двадцать один доллар")
        self.assertEqual(voice._spoken("5 000 ₽"), "пять тысяч рублей")
        self.assertEqual(voice._spoken("23%"), "двадцать три процента")

    def test_technical_speech(self):
        examples = {
            "16 ГБ": "шестнадцать гигабайт",
            "2,5 ГГц": "две целых пять десятых гигагерца",
            "85 °C": "восемьдесят пять градусов Цельсия",
            "180 Вт": "сто восемьдесят ватт",
            "1 W": "один ватт",
            "0,25 сек": "ноль целых двадцать пять сотых секунды",
            "60 FPS": "шестьдесят кадров в секунду",
            "1920×1080": "тысяча девятьсот двадцать на тысяча восемьдесят",
            "10 Gb/s": "десять гигабит в секунду",
            "10 GB/s": "десять гигабайт в секунду",
            "32 МБ": "тридцать два мегабайта",
            "2 500 000": "два миллиона пятьсот тысяч",
        }
        for sample, expected in examples.items():
            with self.subTest(sample=sample):
                self.assertEqual(voice._spoken(sample), expected)

    def test_dense_line_can_borrow_silence_without_moving_next_start(self):
        slots = list(voice._slots([
            {"start": 0, "end": 0.6, "text": "Первая длинная реплика."},
            {"start": 4, "end": 6, "text": "Вторая."},
        ], 6 * voice.RATE))
        window = voice._window(slots, 0, 3 * voice.RATE, 6 * voice.RATE)
        self.assertGreaterEqual(window, 2 * voice.RATE)
        self.assertLess(window, 4 * voice.RATE)
        self.assertEqual(slots[1][0], 4 * voice.RATE)
        self.assertGreater(voice._tempo(35000, 24000), 1.5)
        self.assertEqual(voice._tempo(24000, 24000), 1)

    def test_fragments_and_timing(self):
        slots = list(voice._slots([
            {"start": 2, "end": 2.4, "text": "Да"},
            {"start": 2.3, "end": 3.2, "text": "Точно."},
            {"start": 3, "end": 9, "text": "Следующая часть"},
            {"start": 8, "end": 9, "text": "Лишнее"},
        ], voice.RATE * 5))
        self.assertEqual(len(slots), 2)
        self.assertEqual(slots[0][2], "Да Точно.")
        self.assertLess(slots[0][0] + slots[0][1], slots[1][0])
        self.assertEqual(slots[1][0] + slots[1][1], 5 * voice.RATE)

    def test_long_lines_are_split(self):
        parts = []

        def say(text):
            parts.append(text)
            return tone(text)

        voice._synthesize(say, "Слово " * 120, lambda: None)
        self.assertGreater(len(parts), 3)
        self.assertTrue(all(len(p) <= 191 for p in parts))

    @unittest.skipUnless(ffmpeg_binary(), "Requires FFmpeg")
    @patch.object(voice, "_load", return_value=tone)
    def test_full_track_is_synced_and_pitch_preserved(self, _fake):
        cues = [
            {"start": 1.0, "end": 1.9, "text": "Привет"},
            {"start": 2.0, "end": 3.1, "text": "Мир"},
            {"start": 5.0, "end": 7.0, "text": "Третий"},
        ]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "голос.m4a"
            ffmpeg = ffmpeg_binary()
            voice.render(cues, 8, out, Path(d), ffmpeg, lambda *_: None, lambda: None)
            raw = subprocess.check_output([ffmpeg, "-v", "error", "-i", str(out), *voice._PCM, "-"])
            x = np.frombuffer(raw, dtype="<f4")
            rate = voice.RATE
            self.assertLess(abs(len(x) - 8 * rate), 1024)
            self.assertLess(np.abs(x[:int(rate * 0.9)]).max(), 0.001)
            self.assertLess(np.abs(x[4 * rate:int(rate * 4.95)]).max(), 0.001)
            for t in (1, 2, 5):
                block = x[rate * t:rate * t + rate // 2]
                self.assertGreater(np.std(block), 0.20)
                peak_hz = np.abs(np.fft.rfft(block)).argmax() * 2
                self.assertAlmostEqual(peak_hz, 440, delta=4)

    @unittest.skipUnless(ffmpeg_binary(), "Requires FFmpeg")
    @patch.object(voice, "_load", return_value=tone)
    def test_cancel_does_not_replace_a_previous_file(self, _fake):
        cues = [{"start": 0.5, "end": 2.5, "text": "Проверка"}]

        def abort(fraction, message):
            if fraction > 0.98:
                raise InterruptedError()

        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "track.m4a"
            out.write_bytes(b"before")
            with self.assertRaises(InterruptedError):
                voice.render(cues, 3, out, Path(d), ffmpeg_binary(), abort, lambda: None)
            self.assertEqual(out.read_bytes(), b"before")
            self.assertEqual(list(Path(d).iterdir()), [out])


if __name__ == "__main__":
    unittest.main()
