"""Offline regression checks for first-run isolation."""
import os
import subprocess
import tempfile
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class InstanceTest(unittest.TestCase):
    def test_isolated_copy_uses_its_own_models_and_ports(self):
        # Use a subprocess so imports cannot modify the test runner's environment.
        code = """
import os, launch, pipeline, profiles
from pathlib import Path
assert os.environ['OLLAMA_HOST'] == '127.0.0.1:11435', os.environ['OLLAMA_HOST']
assert profiles.SERVER_PORT == 17850
assert os.environ.get('PEREVOD_MODEL') == 'qwen3:8b'
assert pipeline.DATA == Path.cwd() / 'data'
assert Path(os.environ['OLLAMA_MODELS']) == pipeline.DATA / 'ollama'
assert Path(os.environ['HF_HOME']) == pipeline.DATA / 'huggingface'
"""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in ('launch.py', 'pipeline.py', 'profiles.py'):
                shutil.copyfile(ROOT / name, base / name)
            (base / 'extension').mkdir()
            (base / 'extension/instance.json').write_text('{"isolated":true}', encoding='utf-8')
            result = subprocess.run([sys.executable, '-B', '-c', code], cwd=base,
                                    env=dict(os.environ, PEREVOD_HOME=str(base / 'existing'),
                                             PEREVOD_MODEL='qwen3:14b', PEREVOD_ISOLATED_MODEL=''),
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_ports_are_fixed_and_bad_config_never_falls_back(self):
        import profiles
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'instance.json'
            for data in ('{}', 'null', '{"isolated":"true"}', '{"isolated":true,"port":80}', 'bad'):
                p.write_text(data, encoding='utf-8')
                with self.assertRaises(RuntimeError):
                    profiles.read_instance(p)
            p.write_text('{"isolated":false}', encoding='utf-8')
            self.assertIs(profiles.read_instance(p), False)

    def test_install_selects_separate_ports_only_for_a_fresh_copy(self):
        import profiles
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / 'extension' / 'instance.json'
            cfg.parent.mkdir()
            cfg.write_text('{"isolated":false}', encoding='utf-8')
            with patch.object(profiles, 'port_busy', return_value=False):
                profiles.configure_install(cfg)
                self.assertFalse(profiles.read_instance(cfg))
            with patch.object(profiles, 'port_busy', side_effect=lambda port: port == 17849):
                profiles.configure_install(cfg)
                self.assertTrue(profiles.read_instance(cfg))
                profiles.configure_install(cfg)
                self.assertTrue(profiles.read_instance(cfg))
                cfg.write_text('{"isolated":false}', encoding='utf-8')
                (Path(tmp) / 'data' / 'models').mkdir(parents=True)
                with self.assertRaisesRegex(RuntimeError, '17849'):
                    profiles.configure_install(cfg)
                self.assertFalse(profiles.read_instance(cfg))

    def test_repeat_install_with_external_data_never_switches_a_running_copy(self):
        import profiles
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / 'extension' / 'instance.json'
            cfg.parent.mkdir()
            cfg.write_text('{"isolated":false}', encoding='utf-8')
            (root / '.venv').mkdir()
            with patch.dict(os.environ, PEREVOD_HOME=str(root / 'external')):
                with patch.object(profiles, 'port_busy', return_value=False):
                    profiles.configure_install(cfg)
                (root / 'external' / 'models').mkdir(parents=True)
                with patch.object(profiles, 'port_busy', side_effect=lambda port: port == 17849):
                    with self.assertRaisesRegex(RuntimeError, '17849'):
                        profiles.configure_install(cfg)
                self.assertFalse(profiles.read_instance(cfg))

    def test_busy_secondary_port_refuses_install_without_switching(self):
        import profiles
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / 'instance.json'
            cfg.write_text('{"isolated":false}', encoding='utf-8')
            for busy in (11435, 17850):
                with patch.object(profiles, 'port_busy', side_effect=lambda port: port in (17849, busy)):
                    with self.assertRaisesRegex(RuntimeError, str(busy)):
                        profiles.configure_install(cfg)
                self.assertFalse(profiles.read_instance(cfg))

    def test_own_ollama_does_not_attach_to_an_existing_server(self):
        import launch
        from unittest.mock import patch
        with patch.object(launch.profiles, 'ISOLATED', True), patch.object(launch, 'online', return_value=True):
            with self.assertRaisesRegex(RuntimeError, 'занят'):
                launch.start_ollama()

    def test_interrupt_returns_failure_instead_of_success(self):
        code = """
import runpy, sys
from unittest.mock import patch
import pipeline
sys.argv = ['launch.py', 'install']
with patch.object(pipeline, 'init_paths', side_effect=KeyboardInterrupt):
    runpy.run_module('launch', run_name='__main__')
"""
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT, capture_output=True)
        self.assertEqual(result.returncode, 130)
