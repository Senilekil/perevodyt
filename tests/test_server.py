import os
import hashlib
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import pipeline
import server


ROOT = "/v1/jobs/"
VIDEO = "Ab_-2345678"
ORIGIN = "chrome-extension://" + "a" * 32
HEADER = {"Origin": ORIGIN, "X-Perevod": "1"}
BIN = b"demo" * 100
JOB = """
import sys,time,pathlib,json,hashlib
p = pathlib.Path(sys.argv[1])
print('@@progress [22, "ok"]', flush=True)
if sys.argv[2].startswith('model'):
    print('@@progress [50, "translate"]', flush=True)
    time.sleep(30)
if sys.argv[2].startswith('error'):
    print('@@error "error case"', flush=True)
    sys.exit(1)
time.sleep(30 if sys.argv[2].startswith('slow') else .15)
p.joinpath('ru.json').write_text('{"duration":10}',encoding="utf-8")
p.joinpath('track.m4a').write_bytes(b'demo' * 100)
p.joinpath('done.tmp').write_text(json.dumps({"duration":10,"bytes":400,"sha256":hashlib.sha256(b'demo'*100).hexdigest()}))
p.joinpath('done.tmp').replace(p/'done.json')
if sys.argv[2].startswith('late'):
    time.sleep(2)
"""


class ServerTests(unittest.TestCase):
    def test_stop_refuses_work_and_stale_requests(self):
        marker = self.base / "stop.json"
        pipeline.write_json(marker, {"request": 85})
        self.assertFalse(self.manager.requested_stop(marker, 99, 100))
        job = self.manager.jobs[VIDEO] = server.Job(VIDEO)
        for state in ("queued", "running"):
            job.state = state
            pipeline.write_json(marker, {"request": 100})
            self.assertFalse(self.manager.requested_stop(marker, 99, 101))
            self.assertEqual(pipeline.read_json(marker)["result"], "busy")
            self.assertEqual(job.state, state)
        job.state = "cancelled"
        self.assertFalse(self.manager.requested_stop(marker, 99, 101))
        pipeline.write_json(marker, {"request": 101})
        self.assertTrue(self.manager.requested_stop(marker, 99, 102))
        self.assertEqual(self.manager.dispatch(VIDEO, "POST")["state"], "error")

    def test_eta_only_after_observed_progress(self):
        job = server.Job(VIDEO)
        self.assertIsNone(job.info().get("eta_seconds"))
        with patch.object(server.time, "monotonic", return_value=60):
            job.state = "running"
            job.started_at = 0
            job.progress = 50
            self.assertEqual(job.info()["eta_seconds"], 60)
            job.state = "cancelled"
            self.assertIsNone(job.info().get("eta_seconds"))

    def test_damaged_cache_not_announced_as_ready(self):
        folder = self.base / VIDEO
        folder.mkdir()
        (folder / "track.m4a").write_bytes(b"")
        self.assertEqual(self.manager.dispatch(VIDEO, "GET")["state"], "idle")
        (folder / "track.m4a").write_bytes(BIN)
        pipeline.write_json(folder / "done.json", {"duration": 12, "bytes": len(BIN) + 10})
        self.assertEqual(self.manager.dispatch(VIDEO, "GET")["state"], "idle")
        pipeline.write_json(folder / "ru.json", {"duration": 12})
        (folder / "done.json").write_text("{")
        self.assertEqual(self.manager.dispatch(VIDEO, "GET")["state"], "idle")
        pipeline.write_json(folder / "done.json", {"duration": 12, "bytes": len(BIN),
                                                  "sha256": hashlib.sha256(BIN).hexdigest()})
        ready = self.manager.dispatch(VIDEO, "GET")
        self.assertEqual(ready["state"], "ready")
        (folder / "track.m4a").write_bytes(b"x" * len(BIN))
        self.assertEqual(self.c.get(ready["audio"], headers=HEADER).status_code, 404)
        self.assertEqual(self.manager.dispatch(VIDEO, "GET")["state"], "idle")
        self.assertEqual(self.c.get(ready["audio"], headers=HEADER).status_code, 404)

    def test_video_ids_are_case_sensitive(self):
        self.c.post(ROOT+VIDEO, headers=HEADER)
        first = self.poll(VIDEO, "ready")
        other = VIDEO.swapcase()
        self.assertEqual(self.manager.dispatch(other, "GET")["state"], "idle")
        self.assertEqual(self.manager.dispatch(VIDEO, "GET")["audio"], first["audio"])

    def test_completed_file_wins_race_with_cancel(self):
        vid = "late1234567"
        self.manager.dispatch(vid, "POST")
        until = time.monotonic() + 5
        while not (self.base / vid / "done.json").is_file() and time.monotonic() < until:
            time.sleep(.025)
        self.assertEqual(self.manager.dispatch(vid, "DELETE")["state"], "ready")
        self.assertEqual(self.manager.dispatch(vid, "GET")["state"], "ready")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.calls = []
        def command(vid):
            self.calls.append(vid)
            return [sys.executable, "-u", "-c", JOB, str(self.base / vid), vid]
        self.manager = server.Jobs(self.base, command)
        client = TestClient(server.make_app(self.manager), base_url=f"http://127.0.0.1:{server.PORT}")
        self.c = client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)

    def poll(self, video, state, timeout=6):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            current = self.c.get(ROOT+video, headers=HEADER).json()
            if current["state"] == state:
                return current
            time.sleep(.025)
        self.fail((current, state))

    def test_api_security(self):
        self.assertEqual(self.c.post(ROOT+VIDEO).status_code, 403)
        self.assertEqual(self.c.post(ROOT+VIDEO, headers={**HEADER, "Origin":"https://www.youtube.com"}).status_code, 403)
        self.assertEqual(self.c.get(ROOT+VIDEO, headers={**HEADER, "host":f"other:{server.PORT}"}).status_code, 403)
        self.assertEqual(self.c.get(ROOT+"not-an-id", headers=HEADER).status_code, 400)
        self.assertEqual(self.c.get("/v1/audio/not-a-token.m4a", headers=HEADER).status_code, 404)
        self.assertEqual(self.c.get(ROOT+VIDEO, headers=HEADER).json()["state"], "idle")
        self.assertEqual(self.calls, [])

    def test_ready_cache_and_range(self):
        self.c.post(ROOT+VIDEO, headers=HEADER)
        self.c.post(ROOT+VIDEO, headers=HEADER)
        done = self.poll(VIDEO, "ready")
        self.assertEqual(done["duration"], 10)
        self.assertEqual(self.c.get(done["audio"]).status_code, 403)
        self.assertEqual(self.c.get(done["audio"], headers=HEADER).content, BIN)
        self.assertEqual(self.c.get(done["audio"],headers={**HEADER, "range":"bytes=2-8"}).content, BIN[2:9])
        self.assertEqual(self.c.post(ROOT+VIDEO,headers=HEADER).json(), done)
        self.assertEqual(self.calls, [VIDEO])
        fresh = server.Jobs(self.base).dispatch(VIDEO,"GET")
        self.assertEqual(fresh["duration"], 10)
        self.assertNotEqual(fresh["audio"], done["audio"])
        self.assertTrue((self.base / VIDEO / "load.txt").exists())

    def test_queue_and_cancel(self):
        slow = "slow1234567"
        self.c.post(ROOT+slow, headers=HEADER)
        self.poll(slow,"running")
        self.assertEqual(self.c.post(ROOT+VIDEO,headers=HEADER).json()["state"],"queued")
        self.c.delete(ROOT+VIDEO,headers=HEADER)
        self.c.delete(ROOT+slow,headers=HEADER)
        self.poll(slow,"cancelled")
        self.poll(VIDEO,"cancelled")
        self.c.post(ROOT+VIDEO,headers=HEADER)
        self.poll(VIDEO,"ready")
        self.assertEqual(self.calls.count(VIDEO),1)

    def test_error(self):
        self.c.post(ROOT+"error123456", headers=HEADER)
        self.assertEqual(self.poll("error123456", "error")["message"],"error case")

    def test_cancel_translation_unloads_before_next_job(self):
        order = []
        with patch("local_translate.preflight", return_value="qwen3:8b"), \
                patch.object(pipeline, "unload", side_effect=order.append):
            vid = "model123456"
            self.manager.dispatch(vid, "POST")
            until = time.monotonic() + 6
            while time.monotonic() < until and self.manager.dispatch(vid, "GET")["progress"] != 50:
                time.sleep(.025)
            self.assertEqual(self.manager.dispatch(vid, "GET")["progress"], 50)
            self.manager.dispatch(vid, "DELETE")
            self.manager.dispatch(VIDEO, "POST")
            self.poll(VIDEO, "ready")
            self.assertEqual(order, ["qwen3:8b"])
