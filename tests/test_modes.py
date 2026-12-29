import os
from unittest import TestCase
from unittest.mock import patch
import local_translate
import pipeline


class ProfileTests(TestCase):
    def test_quality_default_and_device_override(self):
        with patch.dict(os.environ, {"PEREVOD_MODE": "", "PEREVOD_DEVICE": "auto"}):
            self.assertEqual(pipeline.devices(), ["cuda", "cpu"])
            self.assertEqual(pipeline.asr_options("cuda"), ("float16", 5, 6))
            os.environ["PEREVOD_MODE"] = "balanced"
            self.assertEqual(pipeline.asr_options("cuda"), ("int8_float16", 3, 4))
            os.environ["PEREVOD_MODE"] = "eco"
            self.assertEqual(pipeline.devices(), ["cpu"])
            self.assertEqual(pipeline.asr_options("cpu"), ("int8", 2, 3))
            os.environ["PEREVOD_DEVICE"] = "cuda"
            self.assertEqual(pipeline.devices(), ["cuda"])
            os.environ["PEREVOD_MODE"] = "bad-mode"
            with self.assertRaisesRegex(RuntimeError, "PEREVOD_MODE"):
                pipeline.asr_options("cuda")

    def test_eco_asks_ollama_for_cpu(self):
        with patch.dict(os.environ, {"PEREVOD_MODE": "eco"}), patch.object(
            local_translate, "_request", side_effect=[{"model_info": {"name": "local"}}, '{"1":"Привет"}']
        ) as request:
            local_translate.translate([dict(start=0, end=1, text="Hello")], "en", "", lambda *_: None, lambda: None)
            options = request.call_args.args[1]["options"]
            self.assertEqual((options["num_thread"], options["num_gpu"]), (3, 0))
