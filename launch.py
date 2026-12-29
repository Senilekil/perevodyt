"""Small Windows launcher. Use the same interpreter for pip and the service."""
from __future__ import annotations

import http.client
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback

import pipeline
import profiles

os.environ["OLLAMA_HOST"] = f"127.0.0.1:{profiles.OLLAMA_PORT}"
if profiles.ISOLATED:
    os.environ["PEREVOD_MODEL"] = os.environ.get("PEREVOD_ISOLATED_MODEL", "").strip() or "qwen3:8b"
    os.environ["OLLAMA_MODELS"] = str(pipeline.DATA / "ollama")
    os.environ["HF_HOME"] = str(pipeline.DATA / "huggingface")
    os.environ["HF_HUB_CACHE"] = str(pipeline.DATA / "huggingface" / "hub")
    os.environ["HF_XET_CACHE"] = str(pipeline.DATA / "huggingface" / "xet")
os.environ["OLLAMA_NO_CLOUD"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
ASR_REVISION = "edaa852ec7e145841d8ffdb056a99866b5f0a478"
ASR_HASHES = {
    "config.json": "a9306624f5ec14270a014b647e5c316b6e03a662c369758d1b90697a7b0655b9",
    "model.bin": "69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1",
    "preprocessor_config.json": "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711",
    "tokenizer.json": "6d8cbd7cd0d8d5815e478dac67b85a26bbe77c1f5e0c6d76d1ce2abc0e5f21ca",
    "vocabulary.json": "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1",
}


def prepare_asr(folder):
    from huggingface_hub import snapshot_download

    def verified(name):
        path = folder / name
        if not path.is_file():
            return False
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == ASR_HASHES[name]

    missing = [name for name in ASR_HASHES if not verified(name)]
    if not missing:
        return
    snapshot_download("Systran/faster-whisper-large-v3", revision=ASR_REVISION,
                      local_dir=folder, allow_patterns=missing, token=False,
                      endpoint="https://huggingface.co",
                      force_download=any((folder / name).exists() for name in missing))
    for name in missing:
        if not verified(name):
            raise RuntimeError(f"Файл Whisper {name} не прошёл проверку SHA-256.")


def run(*args):
    subprocess.run(args, check=True)


def pip(*args):
    run(sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--retries", "5",
        "--timeout", "120", "--no-cache-dir", *args)


def winget(identifier):
    if not shutil.which("winget"):
        raise RuntimeError(f"Нет WinGet. Установи {identifier} вручную и перезапусти Install.cmd.")
    run("winget", "install", "--id", identifier, "--exact", "--source", "winget")


def ollama_path():
    for path in (shutil.which("ollama"), Path(os.getenv("LOCALAPPDATA", "")) /
                 "Programs/Ollama/ollama.exe", Path(os.getenv("ProgramFiles", "")) / "Ollama/ollama.exe"):
        if path and Path(path).is_file():
            return str(path)
    return None


def online():
    c = http.client.HTTPConnection("127.0.0.1", profiles.OLLAMA_PORT, timeout=1.5)
    try:
        c.request("GET", "/api/version")
        response = c.getresponse()
        return response.status == 200 and bool(json.loads(response.read(1024)).get("version"))
    except (OSError, ValueError, http.client.HTTPException, AttributeError):
        return False
    finally:
        c.close()


def start_ollama():
    if online():
        if profiles.ISOLATED:
            raise RuntimeError("Порт 11435 занят. Перед проверкой остановите службу этой копии через Stop.cmd.")
        return None
    cli = ollama_path()
    if not cli:
        raise RuntimeError("Ollama не найдена. Запусти Install.cmd или установи её с ollama.com.")
    print("Запускаю локальную Ollama…")
    child = subprocess.Popen([cli, "serve"], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
    try:
        for _ in range(45):
            if child.poll() is not None:
                break
            if online() and child.poll() is None:
                return child
            time.sleep(1)
    except BaseException:
        stop_ollama(child)
        raise
    stop_ollama(child)
    raise RuntimeError("Не удалось запустить Ollama. Запусти её из меню «Пуск» и попробуй снова.")


def stop_ollama(child):
    if child is not None and child.poll() is None:
        child.terminate()
        child.wait(timeout=10)


def install():
    print("[1/5] Проверяю Deno и Ollama")
    if not pipeline.detect_deno():
        winget("DenoLand.Deno")
    if not pipeline.detect_deno():
        raise RuntimeError("Открой новое окно терминала после установки Deno и повтори установку.")
    if not ollama_path():
        winget("Ollama.Ollama")
    cli = ollama_path()
    if not cli:
        raise RuntimeError("Проверь, что установлена Ollama для Windows, и повтори запуск Install.cmd.")
    print("[2/5] Устанавливаю библиотеки в .venv")
    pip("--upgrade", "pip")
    cpu = os.environ.get("PEREVOD_DEVICE") == "cpu"
    index = "cpu" if cpu else "cu128"
    pip("torch==2.10.0+" + index, "--index-url", "https://download.pytorch.org/whl/" + index)
    pip("--upgrade", "-r", str(pipeline.BASE / "requirements.txt"))
    run(sys.executable, "-m", "pip", "check")
    pipeline.setup_dlls()
    import torch
    import imageio_ffmpeg
    import voice
    print("FFmpeg", imageio_ffmpeg.get_ffmpeg_version())
    print("PyTorch", torch.__version__, "CUDA", torch.cuda.is_available())
    print("[3/5] Загружаю Whisper large-v3 с Hugging Face · около 3 ГБ")
    prepare_asr(pipeline.MODELS / pipeline.ASR_NAME)
    print("[4/5] Загружаю и проверяю голос Silero")
    voice.prepare(pipeline.MODELS)
    print("[5/5] Загружаю локальную Qwen3 8B · около 5,2 ГБ")
    child = start_ollama()
    try:
        # Always validate the model we actually installed.
        os.environ["PEREVOD_MODEL"] = "qwen3:8b"
        run(cli, "pull", "qwen3:8b")
        import local_translate
        print("Модель готова", local_translate.preflight())
    finally:
        stop_ollama(child)
    print("Установка завершена. Первую проверку можно запустить через Check.cmd.")
    print(f"Адрес службы для этой копии — 127.0.0.1:{profiles.SERVER_PORT}")


def stop_service(marker):
    stamp = time.time()
    pipeline.write_json(marker, {"request": stamp})
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        time.sleep(.2)
        data = pipeline.read_json(marker)
        if not isinstance(data, dict) or data.get("request") != stamp:
            continue
        if data.get("result") == "busy":
            raise RuntimeError("Идёт перевод. Дождись завершения или отмени его в плеере.")
        if data.get("result") == "stopped":
            print("Служба Perevodyt остановлена.")
            return
    raise RuntimeError("Нет подтверждения остановки. Проверь, запущена ли служба из этой папки.")


def serve(marker):
    import server
    import uvicorn

    jobs = server.Jobs(pipeline.CACHE)
    started = time.time()
    accepted = None

    async def control():
        nonlocal accepted
        if not accepted and marker.is_file():
            try:
                accepted = jobs.requested_stop(marker, started, time.time())
                if accepted:
                    instance.should_exit = True
            except OSError as exc:
                print("Не удалось ответить на запрос остановки.", exc)

    instance = uvicorn.Server(uvicorn.Config(
        server.make_app(jobs), host="127.0.0.1", port=server.PORT, access_log=False,
        proxy_headers=False, callback_notify=control, timeout_notify=1))
    instance.run()
    if not instance.started:
        raise RuntimeError("Не удалось запустить службу.")
    if accepted:
        pipeline.write_json(marker, {"request": accepted, "result": "stopped"})


def main(action):
    os.chdir(pipeline.BASE)
    pipeline.init_paths()
    marker = pipeline.DATA / "stop.json"
    if action == "stop":
        return stop_service(marker)
    if action == "install":
        return install()
    if action == "update":
        pip("--upgrade", "yt-dlp[default]")
        print("Загрузчик обновлён. Перезапусти Start.cmd.")
        return
    if action not in ("start", "check"):
        raise RuntimeError("Неизвестная команда")
    if action == "start" and profiles.port_busy(profiles.SERVER_PORT):
        raise RuntimeError(f"Порт {profiles.SERVER_PORT} занят. Проверьте уже запущенные службы.")
    child = start_ollama()
    try:
        if action == "check":
            from check_local import check_setup
            check_setup()
        else:
            print("Perevodyt 0.1.0   /   Локальная озвучка YouTube")
            print("Оставь окно открытым. Для остановки используй Stop.cmd или Ctrl+C.")
            print("Звуковые дорожки и замеры нагрузки —", pipeline.CACHE)
            serve(marker)
    finally:
        stop_ollama(child)


if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv) > 1 else "start")
    except KeyboardInterrupt:
        sys.exit(130)
    except RuntimeError as exc:
        print("Не удалось завершить операцию.", exc)
        sys.exit(1)
    except Exception as exc:
        traceback.print_exc()
        print("\nНе удалось завершить операцию.", exc)
        sys.exit(1)
