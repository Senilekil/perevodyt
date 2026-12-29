"""Best-effort system-wide load measurements during a translation job."""

import json
import math
import shutil
import subprocess
import threading
import time
from pathlib import Path
from tempfile import NamedTemporaryFile

try:
    import psutil
except ImportError:
    psutil = None


INTERVAL = 2.0
METRICS = {
    "cpu_percent": ("Процессор", "%"),
    "ram_gib": ("Занято ОЗУ", "ГиБ"),
    "gpu_percent": ("Видеокарта", "%"),
    "vram_gib": ("Занято видеопамяти", "ГиБ"),
    "gpu_temp_c": ("Температура GPU", "°C"),
}


def _number(field):
    try:
        value = float(field)
    except (TypeError, ValueError):  # nvidia-smi may return [N/A] for individual sensors.
        return None
    return value if math.isfinite(value) else None


def _gpu(executable):
    if not executable:
        return None, None, None
    try:
        proc = subprocess.run(
            [executable, "--id=0", "--query-gpu=utilization.gpu,memory.used,temperature.gpu",
             "--format=csv,noheader,nounits"],
            timeout=1.5, check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), shell=False,
        )
        fields = proc.stdout.decode("ascii", "replace").strip().splitlines()[0].split(",")
        load, memory, temperature = map(_number, fields)
        return load, memory / 1024 if memory is not None else None, temperature
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None, None, None


def _system(interval=None):
    if psutil is None:
        return None, None
    try:
        load = _number(psutil.cpu_percent(interval=interval))
    except (OSError, psutil.Error, RuntimeError):
        load = None
    try:
        ram = psutil.virtual_memory()
        used = _number((ram.total - ram.available) / 1024 ** 3)
    except (OSError, psutil.Error, RuntimeError):
        used = None
    return load, used


def _value(n, unit):
    if n is None:
        return "нет данных"
    number = f"{n:.2f}" if unit != "%" else f"{n:.1f}".removesuffix(".0")
    return number.replace(".", ",") + " " + unit


def _save(path, text):
    """Replace only complete reports, even if a previous run used this folder."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
        try:
            with tmp:
                tmp.write(text)
            Path(tmp.name).replace(path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    except OSError:
        print(f"Не удалось сохранить отчёт о нагрузке {path.name}.")


class LoadMeter:
    """Use once per job. All metrics include other processes on the PC."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._monitor, daemon=True)
        self._smi = None
        self.before = (None,) * len(METRICS)
        self.peak = [None] * len(METRICS)
        self._sums = [0.] * len(METRICS)
        self._counts = [0] * len(METRICS)
        self._samples = 0

    def _record(self, values):
        self._samples += 1
        for i, value in enumerate(values):
            if value is None:
                continue
            self._counts[i] += 1
            self._sums[i] += value
            if self.peak[i] is None or value > self.peak[i]:
                self.peak[i] = value

    def _monitor(self):
        _system()  # psutil tracks the CPU sampling interval separately for each thread.
        delay = INTERVAL
        while not self._stop.wait(delay):
            start = time.monotonic()
            values = _system() + _gpu(self._smi)
            if self._stop.is_set():  # A slow nvidia-smi query crossed the job boundary.
                return
            self._record(values)
            delay = max(0.1, INTERVAL - (time.monotonic() - start))

    def __enter__(self):
        try:
            self._smi = shutil.which("nvidia-smi")
            self.before = _system(0.1) + _gpu(self._smi)
            self._thread.start()
        except Exception:
            pass  # Diagnostics must never prevent translation.
        self._started = time.monotonic()
        return self

    def __exit__(self, exc_type, exc, tb):
        elapsed = time.monotonic() - self._started
        self._stop.set()
        try:
            if self._thread.is_alive():
                self._thread.join(timeout=1.8)
            after = _system(0.1) + _gpu(self._smi)
            self._report(elapsed, after)
        except Exception:
            pass
        return False

    def _report(self, elapsed, after):
        average = [s / n if n else None for s, n in zip(self._sums, self._counts)]
        data = {
            "elapsed_s": round(elapsed, 6),
            "interval_s": INTERVAL,
            "sample_count": self._samples,
            "valid_samples": dict(zip(METRICS, self._counts)),
            "before": dict(zip(METRICS, self.before)),
            "average": dict(zip(METRICS, average)),
            "peak": dict(zip(METRICS, self.peak)),
            "after": dict(zip(METRICS, after)),
        }
        _save(self.path.with_suffix(".json"), json.dumps(data, indent=2, allow_nan=False) + "\n")
        lines = [
            "Нагрузка всего компьютера",
            f"Длительность обработки {elapsed:.1f} с".replace(".", ","),
            f"Замеров за время работы — {self._samples}. Интервал около {INTERVAL:g} с.",
            "Включена работа всех программ. Среднее и пик рассчитаны по доступным",
            "показаниям во время работы. Короткие всплески могут быть пропущены.",
            "Для графики учитывается первая видеокарта NVIDIA.",
            "",
            f"{'Показатель':<24}{'До начала':>14}{'Среднее':>14}{'Пик':>14}{'После':>14}{'Замеров':>10}",
        ]
        short = []
        for i, (label, unit) in enumerate(METRICS.values()):
            initial, mean, peak, end = (_value(values[i], unit)
                                        for values in (self.before, average, self.peak, after))
            lines.append(f"{label:<24}{initial:>14}{mean:>14}{peak:>14}{end:>14}{self._counts[i]:>10}")
            if self.peak[i] is not None:
                short.append(f"{label[0].lower() + label[1:]} {peak}")
        if None in self.before[2:] or None in after[2:] or any(n < self._samples for n in self._counts[2:]):
            lines.extend(["", "Часть данных NVIDIA недоступна. Проверь драйвер и nvidia-smi."])
        if psutil is None:
            lines.append("Для замеров процессора и ОЗУ установи psutil.")
        _save(self.path, "\n".join(lines) + "\n")
        seconds = f"{elapsed:.1f}".replace(".", ",")
        print(f"Пики по системе за {seconds} с — " + (", ".join(short) or "нет данных"))
