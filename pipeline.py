"""One local voice-over job. Imports of the large models stay out of the web server."""
from __future__ import annotations

import json
import hashlib
import math
import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

import profiles

BASE = Path(__file__).resolve().parent
DATA = BASE / "data" if profiles.ISOLATED else Path(os.environ.get("PEREVOD_HOME") or BASE / "data").resolve()
MODELS = DATA / "models"
INPUT = DATA / "input"
CACHE = DATA / "cache"
ASR_NAME = "large-v3"
ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
_DLL_HANDLES = []


def emit(pct, text):
    print("@@progress " + json.dumps([round(pct, 1), text], ensure_ascii=True), flush=True)


def write_json(path, obj):
    tmp = path.with_suffix(".writing")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def cache_folder(base, video_id):
    """Keep distinct YouTube IDs apart on case-insensitive Windows volumes."""
    alternate = base / ("id-" + video_id.encode("ascii").hex())
    primary = base / video_id
    if alternate.is_dir() or (primary.exists() and video_id not in os.listdir(base)):
        return alternate
    return primary


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_cues(path):
    data = read_json(path)
    try:
        duration, cues = data["duration"], data["cues"]
        if not math.isfinite(duration) or duration <= 0 or not isinstance(cues, list) or not cues:
            return None
        if path.name == "transcript.json" and (not data["language"] or not isinstance(data["title"], str)):
            return None
        for cue in cues:
            if not (0 <= cue["start"] < cue["end"] <= duration + .001
                    and isinstance(cue["text"], str) and cue["text"].strip()):
                return None
    except (TypeError, KeyError, OverflowError):
        return None
    return data


def init_paths():
    for path in (INPUT, CACHE, MODELS):
        path.mkdir(parents=True, exist_ok=True)


def setup_dlls():
    """Expose the wheel's CUDA 12 runtime to CTranslate2 in this process only."""
    if sys.platform != "win32":
        return
    site = Path(sys.prefix) / "Lib" / "site-packages"
    candidates = [site / "torch" / "lib", *(site / "nvidia").glob("*/bin")]
    for path in candidates:
        if path.is_dir():
            os.environ["PATH"] = str(path) + os.pathsep + os.environ.get("PATH", "")
            _DLL_HANDLES.append(os.add_dll_directory(str(path)))


def group_words(words, duration):
    """Split at pauses and phrase endings, coalescing short interjections."""
    result = []
    buf = []
    length = 0

    def flush():
        nonlocal length
        if not buf:
            return
        text = "".join(w[2] for w in buf).strip()
        start = max(0.0, buf[0][0], result[-1]["end"] if result else 0)
        end = min(duration, max(buf[-1][1], start + 0.1))
        if end > start and any(c.isalnum() for c in text):
            result.append({"start": round(start, 3), "end": round(end, 3), "text": text})
        buf.clear()
        length = 0

    for start, end, word in words:
        if not word.strip():
            continue
        if buf and (start - buf[-1][1] > 0.62 or end - buf[0][0] > 10 or length + len(word) > 160):
            flush()
        buf.append((start, end, word))
        length += len(word)
        elapsed = end - buf[0][0]
        if (elapsed >= 1.7 and re.search(r'[.?!。？！…]["”»\']?$', word.strip())) or (
            elapsed > 5 and word.rstrip().endswith((",", "，", ":", "—", ";"))
        ):
            flush()
    flush()
    return result


def detect_deno():
    import shutil
    candidate = shutil.which("deno")
    if candidate:
        return candidate
    local = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    files = [Path.home()/".deno/bin/deno.exe", local/"Microsoft/WinGet/Links/deno.exe"]
    files.extend((local/"Microsoft/WinGet/Packages").glob("DenoLand.Deno_*/**/deno.exe"))
    return next((str(x) for x in files if x.is_file()), None)


def source(video_id, folder, report, check):
    local_files = {path.suffix.lower(): path for path in INPUT.iterdir()
                   if path.stem == video_id and path.is_file()} if INPUT.is_dir() else {}
    for suffix in (".m4a", ".webm", ".mp3", ".wav", ".mp4", ".mkv", ".ogg", ".opus", ".flac"):
        if suffix in local_files:
            report(10, "Использую локальную запись")
            return local_files[suffix], video_id
    info = read_json(folder / "source.json")
    if (isinstance(info, dict) and isinstance(info.get("title"), str)
            and re.fullmatch(r"source\.[a-z0-9]{2,6}", str(info.get("file", "")))):
        audio = folder / info["file"]
        if audio.is_file() and audio.stat().st_size:
            return audio, info["title"]

    import yt_dlp
    report(2, "Получаю звуковую дорожку YouTube")
    previous = [0.]

    def hook(event):
        check()
        if event.get("status") != "downloading" or time.monotonic() - previous[0] < .6:
            return
        previous[0] = time.monotonic()
        downloaded = event.get("downloaded_bytes") or 0
        total = event.get("total_bytes") or event.get("total_bytes_estimate")
        ratio = min(1., downloaded / total) if total else 0.
        report(2 + 9 * ratio, f"Загружаю звук · {downloaded / 1048576:.1f} МБ")

    def only_recordings(info, *, incomplete=False):
        if info.get("is_live") or info.get("live_status") in {"is_live", "is_upcoming"}:
            return "Для перевода нужна завершённая запись."
        return None

    options = {
        "quiet": True, "noprogress": True, "noplaylist": True,
        "format": "bestaudio[acodec!=none]", "fixup": "never",
        "paths": {"home": str(folder)}, "outtmpl": "source.%(ext)s",
        "socket_timeout": 20, "retries": 3, "fragment_retries": 3,
        "skip_unavailable_fragments": False, "progress_hooks": [hook],
        "match_filter": only_recordings,
    }
    deno = detect_deno()
    if deno:
        options["js_runtimes"] = {"deno": {"path": deno}}
    with yt_dlp.YoutubeDL(options) as dl:
        try:
            meta = dl.extract_info("https://www.youtube.com/watch?v=" + video_id, download=True)
        except yt_dlp.utils.DownloadError as ex:
            if "sign in" in str(ex).lower() or "login_required" in str(ex).lower():
                raise RuntimeError(
                    "YouTube требует вход или подтверждение доступа. Cookies браузера не читаются. "
                    f"Если есть разрешённая копия, положи её в data/input/{video_id}.m4a "
                    "с её настоящим расширением и нажми «Повторить»."
                ) from ex
            raise RuntimeError(f"YouTube не отдал звук. Обнови загрузчик через Update.cmd или положи свою запись {video_id}.m4a в data/input и повтори.") from ex
        if not meta or meta.get("id") != video_id or meta.get("is_live"):
            raise RuntimeError("Нужна доступная запись YouTube. Прямые эфиры не поддерживаются.")
        audio = Path(dl.prepare_filename(meta)).resolve()
    if audio.parent != folder.resolve() or not re.fullmatch(r"source\.[a-z0-9]{2,6}", audio.name) or not audio.is_file():
        raise RuntimeError("Не нашёл загруженную звуковую дорожку. Попробуй Update.cmd.")
    title = str(meta.get("title") or video_id)[:240]
    write_json(folder / "source.json", {"file": audio.name, "title": title})
    return audio, title


def devices():
    mode = os.getenv("PEREVOD_DEVICE", "auto")
    if mode in {"cpu", "cuda"}:
        return [mode]
    return ["cpu"] if profiles.current().cpu_only else ["cuda", "cpu"]


def asr_options(device):
    profile = profiles.current()
    return (profile.cuda_type if device == "cuda" else "int8", profile.beam, profile.threads)


def asr_process(video_id, device):
    setup_dlls()
    from faster_whisper import WhisperModel

    folder = cache_folder(CACHE, video_id)
    config = read_json(folder / "recognize.json")
    audio = Path(config["input"]).resolve()
    if audio.parent not in (folder.resolve(), INPUT.resolve()):
        raise RuntimeError("Неверный путь к локальному аудио.")
    compute, beam, threads = asr_options(device)
    model = WhisperModel(str(MODELS / ASR_NAME), device=device, compute_type=compute,
                         cpu_threads=threads, num_workers=1, local_files_only=True)
    segments, info = model.transcribe(str(audio), beam_size=beam, vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 550}, word_timestamps=True,
        condition_on_previous_text=False, task="transcribe")
    duration = float(info.duration)
    if duration < .2:
        raise RuntimeError("Нет звука в записи.")

    def words():
        last_update = 0.
        for seg in segments:
            if time.monotonic() - last_update > .7:
                last_update = time.monotonic()
                emit(12 + 30 * min(1, seg.end / duration), f"Распознаю речь · {device.upper()} · {info.language.upper()}")
            if seg.words:
                for index, word in enumerate(seg.words):
                    token = word.word
                    if index == 0 and token[:1].isalnum() and info.language not in {"zh", "ja", "th"}:
                        token = " " + token
                    yield word.start, word.end, token
            else:
                yield seg.start, seg.end, " " + seg.text.strip()

    cues = group_words(words(), duration)
    if not cues:
        raise RuntimeError("Не удалось распознать речь в записи.")
    write_json(folder / "transcript.json", {"cues": cues, "duration": duration,
               "language": info.language, "title": config["title"], "device": device})


def recognize(video_id, audio, title, report, check):
    """Isolate CUDA libraries and release ASR VRAM before starting translation."""
    folder = cache_folder(CACHE, video_id)
    write_json(folder / "recognize.json", {"input": str(audio), "title": title})
    for device in devices():
        check()
        report(12, "Загружаю Whisper на видеокарту" if device == "cuda" else
               f"Запускаю Whisper на процессоре · до {profiles.current().threads} потоков")
        # Child stdout is read by the job manager, which also handles cancellation.
        result = subprocess.run([sys.executable, "-u", str(Path(__file__).resolve()), "--asr", video_id, device])
        check()
        if result.returncode == 0:
            return read_json(folder / "transcript.json")
        print(f"Whisper {device}: exit={result.returncode}", file=sys.stderr, flush=True)
    raise RuntimeError("Whisper не смог распознать речь. Проверь звук, драйвер и модели. Подробности в окне Start.cmd.")


def unload(model):
    # Terminal request, never used for inference or for a remote model.
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", profiles.OLLAMA_PORT, timeout=8)
    try:
        conn.request("POST", "/api/generate", json.dumps({"model": model, "keep_alive": 0}),
                     {"Content-Type": "application/json"})
        conn.getresponse().read()
    except (OSError, http.client.HTTPException):
        pass  # The ordinary request sets a one minute idle timeout.
    finally:
        conn.close()


def run(video_id, report: Callable, check: Callable):
    if not ID_RE.fullmatch(video_id):
        raise ValueError("Неверный ID видео.")
    folder = cache_folder(CACHE, video_id)
    folder.mkdir(exist_ok=True, parents=True)
    started = time.monotonic()
    timings = {"completed": False, "stages_s": {}, "profile": profiles.current().name}

    @contextmanager
    def stage(name):
        begin = time.monotonic()
        try:
            yield
        finally:
            timings["stages_s"][name] = round(time.monotonic() - begin, 4)

    try:
        _process(video_id, folder, report, check, stage, timings)
        timings["completed"] = True
    finally:
        timings["elapsed_s"] = round(time.monotonic() - started, 4)
        try:
            write_json(folder / "timings.json", timings)
        except OSError:
            print("Не удалось записать замеры этапов.", file=sys.stderr)


def _process(video_id, folder, report, check, stage, timings):
    import imageio_ffmpeg
    import local_translate
    import voice

    transcript = read_cues(folder / "transcript.json")
    russian = read_cues(folder / "ru.json")
    if not russian:
        report(1, "Проверяю локальную модель перевода")
        model = local_translate.preflight()
        if not transcript or transcript["language"] == "ru":
            with stage("source"):
                audio, title = source(video_id, folder, report, check)
            timings["input"] = "local" if audio.parent == INPUT else "youtube"
            with stage("asr"):
                transcript = recognize(video_id, audio, title, report, check)
            if audio.parent == folder and audio.name.startswith("source."):
                audio.unlink(missing_ok=True)
            (folder / "source.json").unlink(missing_ok=True)
            (folder / "recognize.json").unlink(missing_ok=True)
        check()
        language = transcript["language"]
        if language == "ru":
            raise RuntimeError("Whisper определил русский язык. Проверь, что выбрана оригинальная аудиодорожка.")
        with stage("translation"):
            try:
                translated = local_translate.translate(transcript["cues"], language, transcript["title"],
                                          lambda f, s: report(43 + 34 * f, s), check)
            finally:
                unload(model)
        russian = {"duration": transcript["duration"], "cues": translated, "model": model}
        write_json(folder / "ru.json", russian)
    check()
    report(78, "Загружаю русский голос")
    part = folder / "partial.m4a"
    part.unlink(missing_ok=True)
    timings.update(duration_s=russian["duration"], cues=len(russian["cues"]))
    with stage("tts"):
        timings["speech"] = voice.render(
            russian["cues"], russian["duration"], part, MODELS,
            imageio_ffmpeg.get_ffmpeg_exe(), lambda f, s: report(78 + 21 * f, s), check)
    check()
    if not part.is_file() or part.stat().st_size < 128:
        raise RuntimeError("Не удалось собрать звуковую дорожку.")
    write_json(folder / "done.json", {"duration": russian["duration"], "bytes": part.stat().st_size,
                                      "sha256": digest(part), "video": video_id})
    part.replace(folder / "track.m4a")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--asr" and ID_RE.fullmatch(sys.argv[2]) and sys.argv[3] in ("cpu", "cuda"):
        asr_process(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 2 and ID_RE.fullmatch(sys.argv[1]):
        try:
            run(sys.argv[1], emit, lambda: None)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            message = str(exc) if isinstance(exc, RuntimeError) and re.search("[А-Яа-я]", str(exc)) else "Не удалось закончить обработку. Подробности в окне Start.cmd."
            print("@@error " + json.dumps(message[:360], ensure_ascii=True), flush=True)
            sys.exit(1)
    else:
        sys.exit(2)
