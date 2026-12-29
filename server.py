"""Loopback-only bridge. One process tree at a time, independent of the lifetime of a tab."""
from __future__ import annotations

import json
import math
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
import traceback
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import psutil
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

import pipeline
import profiles
from loadmeter import LoadMeter

PORT = profiles.SERVER_PORT
ORIGIN = re.compile(r"chrome-extension://[a-p]{32}")
AUDIO = re.compile(r"[0-9a-f]{32}")


def verified_track(track, vid):
    manifest = track.with_name("done.json")
    try:
        if not track.is_file() or track.stat().st_size < 128:
            return None
        meta = pipeline.read_json(manifest if manifest.exists() else track.with_name("ru.json"))
        if not isinstance(meta, dict) or meta.get("video", vid) != vid:
            return None
        duration = meta.get("duration")
        if not isinstance(duration, (float, int)) or not math.isfinite(duration) or duration <= 0:
            return None
        size = track.stat().st_size
        if meta.get("bytes", size) != size:
            return None
        if "sha256" not in meta:
            # Validate legacy 0.1.0 output before accepting it for the first time.
            import av
            with track.open("rb") as stream, av.open(stream, format="mov") as container:
                if (not container.streams.audio or not container.duration or
                        abs(container.duration / av.time_base - duration) > .25):
                    return None
            meta = {"duration": duration, "bytes": size, "video": vid, "sha256": pipeline.digest(track)}
            pipeline.write_json(manifest, meta)
        elif pipeline.digest(track) != meta["sha256"]:
            return None
        return duration
    except (OSError, ValueError, OverflowError):
        return None


def stop_process(proc):
    if proc is None or proc.poll() is not None:
        return
    try:
        tree = psutil.Process(proc.pid).children(recursive=True)
    except psutil.Error:
        tree = []
    try:
        proc.terminate()
    except OSError:
        pass
    for child in reversed(tree):
        try:
            child.kill()
        except psutil.Error:
            pass


@dataclass
class Job:
    video: str
    state: str = "queued"
    progress: float = 0.
    message: str = "В очереди"
    proc: subprocess.Popen | None = None
    started_at: float | None = None

    def info(self):
        eta = None
        if self.state == "running" and self.started_at is not None and 12 < self.progress < 100:
            elapsed = time.monotonic() - self.started_at
            if elapsed >= 5:
                eta = max(1, round(elapsed * (100 - self.progress) / self.progress))
        return {"state": self.state, "progress": self.progress, "message": self.message,
                "eta_seconds": eta}


class Jobs:
    def __init__(self, base: Path, command=None):
        self.base = base
        self.command = command or (lambda vid: [sys.executable, "-u", str(pipeline.BASE / "pipeline.py"), vid])
        self.jobs, self.tokens, self.files = {}, {}, {}
        self.lock = threading.RLock()
        self.closing = False
        self.pending = queue.Queue()
        self.thread = threading.Thread(target=self.worker, daemon=True)

    def start(self):
        self.thread.start()

    def requested_stop(self, marker, started, now):
        data = pipeline.read_json(marker)
        stamp = data.get("request") if isinstance(data, dict) else None
        if (not isinstance(stamp, (float, int)) or not started <= stamp <= now
                or now - stamp > 5 or "result" in data):
            return False
        with self.lock:
            if any(j.state in ("running", "queued") for j in self.jobs.values()):
                pipeline.write_json(marker, {"request": stamp, "result": "busy"})
                return False
            self.closing = True
            return stamp

    def close(self):
        with self.lock:
            for job in self.jobs.values():
                if job.state in ("running", "queued"):
                    self.cancel(job)
        self.pending.put(None)
        self.thread.join(timeout=5)

    def cancel(self, job):
        job.state, job.message = "cancelled", "Отменено"
        stop_process(job.proc)

    def dispatch(self, vid, method):
        if not pipeline.ID_RE.fullmatch(vid):
            raise ValueError("ID видео")
        with self.lock:
            if self.closing and method == "POST":
                return {"state": "error", "message": "Служба останавливается", "progress": 0}
            job = self.jobs.get(vid)
            if job and job.state in {"queued", "running"} and method != "DELETE":
                return job.info()
            parent = pipeline.cache_folder(self.base, vid)
            track = parent / "track.m4a"
            duration = verified_track(track, vid)
            if duration is not None:
                if job and method == "DELETE":
                    # The atomic rename already committed the result before cancellation.
                    job.state, job.progress, job.message = "ready", 100, "Готово"
                if vid not in self.tokens:
                    token = secrets.token_hex(16)
                    self.tokens[vid] = token
                    self.files[token] = (track, vid)
                return {"state": "ready", "progress": 100, "message": "Готово", "duration": duration,
                        "audio": f"/v1/audio/{self.tokens[vid]}.m4a"}
            if vid in self.tokens:
                self.files.pop(self.tokens.pop(vid), None)
            if job and job.state in {"queued", "running"}:
                if method == "DELETE":
                    self.cancel(job)
                return job.info()
            if method == "POST":
                job = self.jobs[vid] = Job(vid)
                self.pending.put(job)
            if job and job.state != "ready":
                return job.info()
            return {"state": "idle", "progress": 0, "message": "Перевести"}

    def worker(self):
        while True:
            job = self.pending.get()
            if job is None:
                return
            try:
                self.execute(job)
            except Exception:
                traceback.print_exc()
                with self.lock:
                    stop_process(job.proc)
                    if job.state != "cancelled":
                        job.state, job.message = "error", "Сбой программы. Открой окно Start.cmd для подробностей."

    def execute(self, job):
        folder = pipeline.cache_folder(self.base, job.video)
        folder.mkdir(parents=True, exist_ok=True)
        with self.lock:
            if job.state == "cancelled":
                return
            job.state, job.message = "running", "Начинаю обработку"
            job.started_at = time.monotonic()
        print(f"\nYouTube {job.video}", flush=True)
        error = "Обработка остановлена. Подробности в окне Start.cmd."
        with LoadMeter(folder / "load.txt"):
            with self.lock:
                if job.state == "cancelled":
                    return
                p = job.proc = subprocess.Popen(
                    self.command(job.video), cwd=pipeline.BASE,
                    stdout=subprocess.PIPE, stderr=None, encoding="utf-8", errors="replace",
                    env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                             OMP_NUM_THREADS=str(profiles.current().tts_threads),
                             HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
                )
            last = 0
            with p.stdout:
                for line in p.stdout:
                    if line.startswith("@@error "):
                        error = str(json.loads(line[8:]))[:360]
                    elif line.startswith("@@progress "):
                        pct, text = json.loads(line[11:])
                        with self.lock:
                            if job.state == "running":
                                job.progress = min(99.9, max(job.progress, float(pct)))
                                job.message = str(text)[:240]
                        if time.monotonic() - last > 3:
                            print(f"{job.progress:.0f}%   {job.message}", flush=True)
                            last = time.monotonic()
                    else:
                        print(line.rstrip(), flush=True)
            result = p.wait()
            if job.state == "cancelled" and 43 <= job.progress < 77:
                # Forced termination skips the child's finally block. The independent
                # local Ollama process can otherwise retain VRAM for the next ASR.
                import local_translate
                try:
                    pipeline.unload(local_translate.preflight())
                except RuntimeError:
                    print("Не удалось проверить Ollama после отмены. Таймер простоя модели — 1 мин.")
        with self.lock:
            job.proc = None
            if job.state == "cancelled":
                return
            if result == 0 and verified_track(folder / "track.m4a", job.video) is not None:
                job.state, job.progress, job.message = "ready", 100, "Готово"
            else:
                job.state, job.message = "error", error
            print(job.message, flush=True)


def make_app(manager):
    @asynccontextmanager
    async def life(app):
        manager.start()
        try:
            yield
        finally:
            manager.close()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=life)

    @app.middleware("http")
    async def check_headers(request: Request, call_next):
        origins = request.headers.getlist("origin")
        host = request.headers.get("host")
        if (host != f"127.0.0.1:{PORT}" or
                (origins and (len(origins) != 1 or not ORIGIN.fullmatch(origins[0]))) or
                request.headers.get("x-perevod") != "1"):
            return JSONResponse({"message": "Доступ запрещён"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.api_route("/v1/jobs/{video}", methods=["GET", "POST", "DELETE"])
    def jobs(video: str, request: Request):
        if not pipeline.ID_RE.fullmatch(video):
            return JSONResponse({"message": "Неверный ID видео"}, status_code=400)
        return manager.dispatch(video, request.method)

    @app.get("/v1/audio/{token}.m4a")
    def audio(token: str):
        item = manager.files.get(token) if AUDIO.fullmatch(token) else None
        if not item or verified_track(*item) is None:
            return JSONResponse({"message": "Дорожка не найдена"}, status_code=404)
        return FileResponse(item[0], media_type="audio/mp4")

    return app


if __name__ == "__main__":
    import uvicorn
    pipeline.init_paths()
    print("Perevodyt   /   Русская озвучка YouTube\nНе закрывай это окно во время обработки. Остановить — Ctrl+C.")
    print("Результаты и замеры нагрузки —", pipeline.CACHE)
    uvicorn.run(make_app(Jobs(pipeline.CACHE)), host="127.0.0.1", port=PORT,
                proxy_headers=False, access_log=False, log_level="info")
