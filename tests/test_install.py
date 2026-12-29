import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import launch


class InstallTest(unittest.TestCase):
    def test_asr_verifies_bytes_before_reuse(self):
        digest = hashlib.sha256(b"weights").hexdigest()
        with tempfile.TemporaryDirectory() as tmp, patch.object(launch, "ASR_HASHES", {"model.bin": digest}):
            folder = Path(tmp)
            path = folder / "model.bin"

            def download(*args, **kwargs):
                self.assertEqual(kwargs["revision"], launch.ASR_REVISION)
                self.assertIs(kwargs["token"], False)
                path.write_bytes(b"weights")

            with patch("huggingface_hub.snapshot_download", side_effect=download) as fetch:
                launch.prepare_asr(folder)
                launch.prepare_asr(folder)
                self.assertEqual(fetch.call_count, 1)
            path.write_bytes(b"partial")
            with patch("huggingface_hub.snapshot_download"):
                with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                    launch.prepare_asr(folder)
