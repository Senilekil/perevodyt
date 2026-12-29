import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import loadmeter as lm


class MeterTest(unittest.TestCase):
    @patch.object(lm, "psutil")
    def test_bad_sensor_does_not_hide_other_system_readings(self, sensors):
        sensors.Error = OSError
        sensors.virtual_memory.return_value = SimpleNamespace(total=8 * 2**30, available=3 * 2**30)
        sensors.cpu_percent.side_effect = OSError()
        self.assertEqual(lm._system(), (None, 5))
        sensors.cpu_percent.side_effect = None
        sensors.cpu_percent.return_value = float("nan")
        self.assertEqual(lm._system(), (None, 5))
        sensors.cpu_percent.return_value = 15
        sensors.virtual_memory.side_effect = OSError()
        self.assertEqual(lm._system(), (15, None))

    @patch.object(lm.subprocess, "run")
    def test_gpu(self, run):
        self.assertEqual(lm._gpu(None), (None, None, None))
        run.assert_not_called()
        run.return_value.stdout = b"52, 6144, 32.81\n10, 123, 51\n"
        self.assertEqual(lm._gpu("nvidia-smi"), (52, 6, 32.81))
        self.assertIn("--query-gpu=utilization.gpu,memory.used,temperature.gpu",
                      run.call_args.args[0])
        self.assertFalse(run.call_args.kwargs["shell"])
        run.return_value.stdout = b"[N/A], 8192, 45\n"
        self.assertEqual(lm._gpu("nvidia-smi"), (None, 8, 45))
        run.return_value.stdout = b"0, [N/A], nan\n"
        self.assertEqual(lm._gpu("nvidia-smi"), (0, None, None))
        run.side_effect = subprocess.TimeoutExpired("smi", 1.5)
        self.assertEqual(lm._gpu("nvidia-smi"), (None, None, None))

    @patch.object(lm, "INTERVAL", 0.1)
    @patch.object(lm, "_system")
    @patch.object(lm, "_gpu")
    def test_during_stats_exclude_before_and_after(self, gpu, system):
        endpoints = iter([(8, 3.5), (95, 31)])
        periodic = iter([(0, 0), (55, 6), (25, 8), (100, 32)])  # Prime, two samples, late query.
        system.side_effect = lambda interval=None: next(endpoints if interval else periodic)
        readings = iter([(99, 14, 35), (90, 5, 50.5), (None, 2, 60), None, (98, 15, 75)])
        in_flight = Event()

        def gpu_reading(_):
            reading = next(readings)
            if reading is None:
                in_flight.set()
                meter._stop.wait(timeout=2)
                return 100, 16, 85
            return reading

        gpu.side_effect = gpu_reading
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "load.txt"
            meter = lm.LoadMeter(path)
            with meter:
                self.assertTrue(in_flight.wait(timeout=3))
            self.assertFalse(meter._thread.is_alive())
            self.assertTrue(path.with_suffix(".json").is_file())
            data = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
            self.assertGreater(data["elapsed_s"], 0)
            self.assertEqual(data["interval_s"], 0.1)
            self.assertEqual(data["sample_count"], 2)
            self.assertEqual(data["before"]["ram_gib"], 3.5)
            self.assertEqual(data["after"]["cpu_percent"], 95)
            self.assertEqual(data["after"]["gpu_temp_c"], 75)
            self.assertEqual(data["average"], {
                "cpu_percent": 40, "ram_gib": 7, "gpu_percent": 90,
                "vram_gib": 3.5, "gpu_temp_c": 55.25,
            })
            self.assertEqual(data["peak"], {
                "cpu_percent": 55, "ram_gib": 8, "gpu_percent": 90,
                "vram_gib": 5, "gpu_temp_c": 60,
            })
            self.assertEqual(data["valid_samples"]["gpu_percent"], 1)
            self.assertEqual(data["valid_samples"]["gpu_temp_c"], 2)
            report = path.read_text(encoding="utf-8")
            for part in ["всего компьютера", "До начала", "Среднее", "Пик", "После",
                         "3,50 ГиБ", "90 %", "8,00 ГиБ", "55,25 °C", "Замеров за время работы — 2"]:
                self.assertIn(part, report)

    @patch.object(lm, "_system", return_value=(50, 8))
    @patch.object(lm, "_gpu", return_value=(60, 10, 55))
    def test_no_interval_sample_does_not_invent_peak(self, gpu, system):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "load.txt"
            with lm.LoadMeter(path) as meter:
                pass
            self.assertTrue(all(x is None for x in meter.peak))
            data = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
            self.assertEqual(data["interval_s"], 2)
            self.assertEqual(data["sample_count"], 0)
            self.assertIsNone(data["average"]["gpu_percent"])
            self.assertEqual(data["valid_samples"]["gpu_percent"], 0)
            self.assertEqual(data["after"]["gpu_percent"], 60)

    @patch.object(lm.shutil, "which", return_value=None)
    def test_missing_gpu_and_job_exception(self, which):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "load.txt"
            with self.assertRaisesRegex(ValueError, "cancel"):
                with lm.LoadMeter(path):
                    raise ValueError("cancel")
            self.assertIn("нет данных", path.read_text(encoding="utf-8"))
            self.assertTrue(path.with_suffix(".json").is_file())
            data = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
            self.assertIsNone(data["before"]["vram_gib"])
            self.assertIsNone(data["after"]["gpu_temp_c"])

    @patch.object(lm, "psutil", None)
    @patch.object(lm.shutil, "which", return_value=None)
    def test_write_failures_are_independent_and_preserve_job_error(self, which):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "load.txt"
            path.mkdir()
            with self.assertRaisesRegex(ValueError, "cancel"):
                with lm.LoadMeter(path):
                    raise ValueError("cancel")
            self.assertTrue(path.with_suffix(".json").is_file())
            other = path.with_name("other.txt")
            other.with_suffix(".json").mkdir()
            with lm.LoadMeter(other):
                pass
            self.assertTrue(other.is_file())
            self.assertEqual(len(list(Path(directory).iterdir())), 4)
