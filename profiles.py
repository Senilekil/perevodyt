"""Параметры нового задания. На чтение готовой дорожки не влияют."""
import json
import os
import socket
from dataclasses import dataclass
from pathlib import Path


def read_instance(path):
    try:
        settings = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise RuntimeError("Проверь файл extension/instance.json.") from exc
    if (not isinstance(settings, dict) or set(settings) != {"isolated"}
            or type(settings["isolated"]) is not bool):
        raise RuntimeError("В extension/instance.json допустим только параметр isolated со значением true или false.")
    return settings["isolated"]


CONFIG = Path(__file__).resolve().parent / "extension" / "instance.json"
ISOLATED = read_instance(CONFIG)
SERVER_PORT = 17850 if ISOLATED else 17849
OLLAMA_PORT = 11435 if ISOLATED else 11434


def port_busy(port):
    # Test the bind locally without sending a request to an existing service.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def configure_install(path=CONFIG):
    """Run before the installer imports the pipeline or creates data folders."""
    isolated = read_instance(path)
    if not isolated:
        root = path.parent.parent
        # The data directory can be external. Remember a prior normal install
        # in this copy even when PEREVOD_HOME changes between invocations.
        marker = root / ".venv" / ".perevodyt"
        if not port_busy(17849):
            if marker.parent.is_dir():
                marker.touch()
            return
        if marker.exists() or (root / "data" / "models").exists():
            raise RuntimeError("Порт 17849 занят. Перед обновлением остановите службу этой копии.")
    for port in (17850, 11435):
        if port_busy(port):
            raise RuntimeError(f"Порт {port} занят. Установка остановлена. Другие службы не изменены.")
    if not isolated:
        tmp = path.with_suffix(".writing")
        tmp.write_text('{"isolated": true}\n', encoding="utf-8")
        tmp.replace(path)
    print("Отдельная установка Perevodyt. Порты 17850 и 11435, модели в data этой папки.")


@dataclass(frozen=True)
class Profile:
    name: str
    beam: int
    cuda_type: str
    threads: int
    tts_threads: int
    cpu_only: bool = False


_PROFILES = {
    p.name: p for p in (
        Profile("quality", 5, "float16", 6, 4),
        Profile("balanced", 3, "int8_float16", 4, 3),
        Profile("eco", 2, "int8_float16", 3, 2, True),
    )
}


def current():
    name = os.getenv("PEREVOD_MODE", "").strip().lower() or "quality"
    if name not in _PROFILES:
        raise RuntimeError("Укажи PEREVOD_MODE — quality, balanced или eco.")
    return _PROFILES[name]


if __name__ == "__main__":
    try:
        configure_install()
    except (OSError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from exc
