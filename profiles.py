"""Параметры нового задания. На чтение готовой дорожки не влияют."""
import os
from dataclasses import dataclass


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
