"""Integration with local fixtures. There is no network or access to a YouTube account."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

import numpy as np
import pipeline as p
import voice
import local_translate as tr


VID = "A1b2c3D4e5F"


class TestPipeline(unittest.TestCase):
    def test_real_whisper_decoder_reads_windows_wave(self):
        from faster_whisper.audio import decode_audio
        sound = self.folder / "тест.wav"
        with wave.open(str(sound), "wb") as w:
            w.setparams((1, 2, 22050, 0, "NONE", ""))
            w.writeframes(bytes(44100))
        samples = decode_audio(str(sound))
        self.assertEqual(len(samples), 16000)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        context = patch.multiple(p, DATA=base, MODELS=base / "models", CACHE=base / "cache", INPUT=base / "input")
        context.start()
        self.addCleanup(context.stop)
        p.init_paths()
        self.folder = p.CACHE / VID
        self.folder.mkdir()

    def test_phrase_boundaries(self):
        words = [(0., .5, " Go"), (.6, 2., " wide."), (2., 2.7, " Hello!"), (4., 5., " Again")]
        cues = p.group_words(words, 4.5)
        self.assertEqual([x["text"] for x in cues],["Go wide.", "Hello!", "Again"])
        self.assertEqual(cues[-1]["end"], 4.5)
        self.assertTrue(all(b["start"] >= a["end"] for a,b in zip(cues,cues[1:])))

    def test_download_and_cache(self):
        file = self.folder/"source.webm"
        client = Mock()
        client.extract_info.return_value = {"id": VID, "title":"Test"}
        client.prepare_filename.return_value = str(file)
        dl = Mock()
        dl.YoutubeDL.return_value.__enter__ = Mock(return_value=client)
        dl.YoutubeDL.return_value.__exit__ = Mock(return_value=False)
        file.write_bytes(b"fixture")
        with patch.dict(sys.modules, {"yt_dlp": dl}):
            for _ in range(2):
                result = p.source(VID, self.folder, Mock(), Mock())
                self.assertEqual(result,(file,"Test"))
        client.extract_info.assert_called_once_with("https://www.youtube.com/watch?v="+VID, download=True)
        args = dl.YoutubeDL.call_args[0][0]
        self.assertIsNotNone(args["match_filter"]({"is_live":True}))
        self.assertEqual(args["format"],"bestaudio[acodec!=none]")

    def test_match_exact_local_id_even_with_other_extension(self):
        (p.INPUT / (VID.swapcase() + ".m4a")).write_bytes(b"wrong")
        expected = p.INPUT / (VID + ".wav")
        expected.write_bytes(b"right")
        self.assertEqual(p.source(VID, self.folder, Mock(), Mock()), (expected, VID))

    def test_login_requirement_is_reported_without_reading_cookies(self):
        import yt_dlp
        message = "Sign in to confirm you’re not a bot"
        with patch.object(yt_dlp.YoutubeDL, "extract_info", side_effect=yt_dlp.utils.DownloadError(message)):
            with self.assertRaisesRegex(RuntimeError, "вход") as failure:
                p.source(VID, self.folder, Mock(), Mock())
            self.assertIn(VID, str(failure.exception))

    def test_corrected_local_track_replaces_rejected_russian_transcript(self):
        local = p.INPUT / (VID + ".wav")
        local.write_bytes(b"fixture")
        p.write_json(self.folder / "transcript.json", {"duration": 3, "language": "ru", "title": "wrong",
            "cues": [{"start": 0.1, "end": 1.5, "text": "Уже переведено"}]})
        p.write_json(self.folder / "ru.json", {"duration": 3})
        with patch.object(tr, "preflight", return_value="qwen3:8b"), \
                patch.object(p, "recognize", side_effect=RuntimeError("new asr")) as recognize:
            with self.assertRaisesRegex(RuntimeError, "new asr"):
                p.run(VID, Mock(), Mock())
            self.assertEqual(recognize.call_args.args[1], local)

    def test_cpu_on_cuda_error(self):
        transcript = {"duration": 8., "cues":[]}
        def complete(cmd):
            self.assertEqual(cmd[-2],VID)
            if cmd[-1] == "cpu": p.write_json(self.folder/"transcript.json",transcript)
            return SimpleNamespace(returncode=int(cmd[-1]=="cuda"))
        with patch.dict(p.os.environ,{"PEREVOD_DEVICE":"auto"}), patch.object(p.subprocess,"run",side_effect=complete) as run:
            self.assertEqual(p.recognize(VID, self.folder/"source.wav","Video",Mock(),Mock()),transcript)
        self.assertEqual(run.call_count,2)

    def test_local_recording_to_ready_and_retry(self):
        try:
            import imageio_ffmpeg
            binary = imageio_ffmpeg.get_ffmpeg_exe()
        except ImportError:
            binary = shutil.which("ffmpeg")
        if not binary:
            self.skipTest("ffmpeg required")
        local = p.INPUT / (VID + ".wav")
        local.write_bytes(b"fixture")
        words = [SimpleNamespace(start=0.1, end=1., word=" Good"), SimpleNamespace(start=1.,end=2.,word=" morning.")]
        whisper = Mock()
        whisper.return_value.transcribe.return_value = (
            [SimpleNamespace(words=words,end=2.)], SimpleNamespace(language="en",duration=3.0))
        def recognize(vid, path, title, report, check):
            self.assertEqual(path,local)
            p.write_json(self.folder/"recognize.json",{"title":title,"input":str(local)})
            p.asr_process(vid,"cpu")
            return p.read_json(self.folder/"transcript.json")
        def answer(path, payload, check=None):
            if path=="/api/show": return {"model_info":{"general.architecture":"qwen3"}}
            prompt = json.loads(payload["messages"][-1]["content"])
            self.assertEqual(prompt["cues"]["1"], "Good morning.")
            return '{"1":"Доброе утро."}'
        def tone(text):
            self.assertEqual(text,"Доброе утро.")
            return np.sin(2*np.pi*440*np.arange(voice.RATE)/voice.RATE)
        mocks = {"faster_whisper":SimpleNamespace(WhisperModel=whisper),
                 "imageio_ffmpeg":SimpleNamespace(get_ffmpeg_exe=lambda:binary)}
        values = []
        with patch.dict(sys.modules,mocks), patch.object(p,"unload") as unload, \
                patch.object(p,"recognize",side_effect=recognize) as asr, patch.object(tr,"_request",side_effect=answer), \
                patch.object(voice,"_load",side_effect=[RuntimeError("test interruption"),tone]):
            with self.assertRaisesRegex(RuntimeError,"test interruption"):
                p.run(VID,Mock(),Mock())
            self.assertFalse((self.folder/"track.m4a").exists())
            self.assertTrue((self.folder/"ru.json").exists())
            timings = p.read_json(self.folder / "timings.json")
            self.assertEqual(set(timings["stages_s"]), {"source", "asr", "translation", "tts"})
            self.assertFalse(timings["completed"])
            p.run(VID,lambda pc,msg:values.append(pc),Mock())
            asr.assert_called_once()
            unload.assert_called_once()
            self.assertTrue(local.is_file())
        out = self.folder/"track.m4a"
        timings = p.read_json(self.folder / "timings.json")
        self.assertEqual(set(timings["stages_s"]), {"tts"})
        self.assertTrue(timings["completed"])
        self.assertEqual(timings["duration_s"], 3.0)
        self.assertEqual(p.read_json(self.folder / "done.json")["bytes"], out.stat().st_size)
        data = subprocess.check_output([binary,"-loglevel","error","-i",str(out),"-ac","1","-ar","24000","-f","s16le","-"])
        self.assertAlmostEqual(len(data)/48000,3.,delta=0.05)
        self.assertEqual(values[-1],99.)
        self.assertTrue(any(data[8000:16000]))
        self.assertFalse(any(data[80000:]))
