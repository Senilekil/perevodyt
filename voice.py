"""Generate an isolated voice track with absolute, sample-based timing."""
from __future__ import annotations

import hashlib
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import textwrap
import urllib.request

import numpy as np
import profiles

# Silero Models, see https://github.com/snakers4/silero-models/blob/master/LICENSE
# https://github.com/snakers4/silero-models/blob/master/models.yml
MODEL = "v5_6_ru.pt"
URL = "https://models.silero.ai/models/tts/ru/" + MODEL
# Torch packages can run Python. Reject unknown bytes before import, including from disk.
SHA256 = "04cc9b1d08ce38bcaa9d02c488d80d3e6806d17f7eaa7c95982f36a3cbf50b2e"
RATE = 24_000
VOICES = ("baya", "aidar", "kseniya", "xenia", "eugene")
_PCM = ["-f", "f32le", "-ac", "1", "-ar", str(RATE)]
_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _verified(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest() == SHA256


def prepare(models: Path) -> None:
    """Download only the official package, never a URL supplied by a video."""
    models.mkdir(exist_ok=True, parents=True)
    target = models / MODEL
    if target.is_file() and _verified(target):
        return
    part = target.with_suffix(".part")
    try:
        with urllib.request.urlopen(URL, timeout=90) as response, part.open("wb") as file:
            shutil.copyfileobj(response, file, 1024 * 1024)
        if not _verified(part):
            raise RuntimeError("У файла Silero не совпала контрольная сумма SHA-256.")
        part.replace(target)
    except OSError as exc:
        raise RuntimeError(f"Не удалось скачать голос Silero. Проверьте доступ к {URL}.") from exc
    finally:
        part.unlink(missing_ok=True)


def _load(models):
    target = models / MODEL
    if not target.is_file() or not _verified(target):
        raise RuntimeError("Голос Silero отсутствует или повреждён. Повтори Install.cmd.")
    import torch
    torch.set_num_threads(min(profiles.current().tts_threads, os.cpu_count() or 2))
    importer = torch.package.PackageImporter(str(target))
    model = importer.load_pickle("tts_models", "model")
    model.to(torch.device("cpu"))
    speaker = os.getenv("PEREVOD_VOICE", "baya").lower().strip()
    if speaker not in VOICES:
        raise ValueError("Укажите один из голосов PEREVOD_VOICE — " + ", ".join(VOICES))

    @torch.no_grad()
    def say(text):
        y = model.apply_tts(text=text, speaker=speaker, sample_rate=RATE,
                            put_accent=True, put_yo=True, put_stress_homo=True, put_yo_homo=True)
        return y.detach().cpu().numpy()

    return say


# Fallback for numbers and loanwords not rendered phonetically by the translator.
_SMALL = ("ноль один два три четыре пять шесть семь восемь девять десять одиннадцать "
          "двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать "
          "восемнадцать девятнадцать").split()
_TENS = "двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто".split()
_HUNDREDS = "сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот".split()
_UNITS = (("", "", ""), ("тысяча", "тысячи", "тысяч"),
          ("миллион", "миллиона", "миллионов"), ("миллиард", "миллиарда", "миллиардов"))
_ALPHA = dict(zip("abcdefghijklmnopqrstuvwxyz", (
    "эй би си ди и эф джи эйч ай джей кей эл эм эн оу пи кью ар эс ти ю ви даблъю икс уай зет"
).split()))
_LATIN = str.maketrans("abcdefghijklmnopqrstuvwxyz", "абкдефгхийклмнопкрстуввхиз")
_NAMES = {"youtube": "ютуб", "windows": "виндовс", "chrome": "хром", "python": "пайтон",
          "nvidia": "энвидиа", "whisper": "виспер", "steam": "стим", "github": "гитхаб",
          "discord": "дискорд", "twitch": "твич", "google": "гугл", "intel": "интел"}


def _number(digits):
    if len(digits) > 12 or digits.startswith("0"):
        return " ".join(_SMALL[int(char)] for char in digits)
    n = int(digits)
    words = []
    for order in range(3, -1, -1):
        block = n // 1000**order % 1000
        if not block:
            continue
        if block >= 100:
            words.append(_HUNDREDS[block // 100 - 1])
        part = block % 100
        if part >= 20:
            words.append(_TENS[part // 10 - 2])
            part %= 10
        if part:
            if order == 1 and block == 1:
                pass  # «тысяча восемьдесят»
            elif order == 1 and part in (1, 2):
                words.append(("одна", "две")[part - 1])
            else:
                words.append(_SMALL[part])
        if order:
            form = 0 if part == 1 else 1 if 2 <= part <= 4 else 2
            words.append(_UNITS[order][form])
    return " ".join(words)


def _english(match):
    word = match.group().lower()
    if word in _NAMES:
        return _NAMES[word]
    if len(word) <= 2 or (match.group().isupper() and len(word) <= 5):
        return " ".join(_ALPHA[ch] for ch in word)
    for source, target in (("sh", "ш"), ("ch", "ч"), ("th", "т"), ("ph", "ф"),
                           ("qu", "кв"), ("ck", "к"), ("ee", "и"), ("oo", "у")):
        word = word.replace(source, target)
    return word.translate(_LATIN)


_MEASURES = {
    "%": ("процент", "процента", "процентов"),
    "₽": ("рубль", "рубля", "рублей"),
    "$": ("доллар", "доллара", "долларов"),
    "€": ("евро", "евро", "евро"),
    "£": ("фунт", "фунта", "фунтов"),
    "ГБ": ("гигабайт", "гигабайта", "гигабайт"),
    "МБ": ("мегабайт", "мегабайта", "мегабайт"),
    "Гбит": ("гигабит", "гигабита", "гигабит"),
    "Мбит": ("мегабит", "мегабита", "мегабит"),
    "ГГц": ("гигагерц", "гигагерца", "гигагерц"),
    "МГц": ("мегагерц", "мегагерца", "мегагерц"),
    "Гц": ("герц", "герца", "герц"),
    "FPS": ("кадр в секунду", "кадра в секунду", "кадров в секунду"),
    "Вт": ("ватт", "ватта", "ватт"),
    "сек": ("секунда", "секунды", "секунд"),
    "°C": ("градус Цельсия", "градуса Цельсия", "градусов Цельсия"),
}
_ALIASES = {"W": "Вт", "GB": "ГБ", "GB/s": "ГБ/с", "Gb/s": "Гбит/с", "Mb/s": "Мбит/с",
            "MB/s": "МБ/с", "MB": "МБ", "GHz": "ГГц", "MHz": "МГц", "Hz": "Гц",
            "fps": "FPS", "°С": "°C"}
_TECH = re.compile(r"(?<!\d)(\d+(?:[.,]\d{1,3})?)\s*"
                   r"((?:ГБ|МБ|Гбит|Мбит)(?:/с)?|(?:GB|MB)(?:/s)?|[GM]b/s|[МГ]?Гц|[GM]?Hz|FPS|fps|°[CС]|Вт|W|сек)(?!\w)")


def _feminine(digits):
    text = _number(digits)
    if text.endswith("один"):
        return text[:-4] + "одна"
    if text.endswith("два"):
        return text[:-3] + "две"
    return text


def _measure(match):
    digits, unit = match.groups()
    unit = _ALIASES.get(unit, unit)
    suffix = " в секунду" if unit.endswith("/с") else ""
    unit = unit.removesuffix("/с")
    if "." in digits or "," in digits:
        whole, frac = re.split("[.,]", digits)
        integer = _feminine(whole)
        count = _feminine(str(int(frac)))
        denom = ("десят", "сот", "тысячн")[len(frac) - 1]
        denom += "ая" if count.endswith("одна") else "ых"
        parts = "целая" if integer.endswith("одна") else "целых"
        return f"{integer} {parts} {count} {denom} {_MEASURES[unit][1]}{suffix} "
    tail = int(digits[-2:])
    last = tail % 10
    form = 2 if 11 <= tail <= 14 else 0 if last == 1 else 1 if 2 <= last <= 4 else 2
    count = _feminine(digits) if unit == "сек" else digits
    return count + " " + _MEASURES[unit][form] + suffix + " "


def _spoken(text):
    text = re.sub(r"(?<!\w)[−-](?=\d)", " минус ", text)
    text = re.sub(r"(?<=\d)\s*[×xх]\s*(?=\d)", " на ", text)
    text = re.sub(r"(?<=[0-9])[ \u00a0\u202f](?=[0-9]{3}(?![0-9]))", "", text)
    text = _TECH.sub(_measure, text)
    text = re.sub(r"([$€£₽])\s*([0-9]+(?:[.,][0-9]+)?)", r"\2\1", text)
    text = re.sub(r"([0-9]+)\s*([%₽$€£])", _measure, text)
    text = re.sub(r"(?<=\d)[.,](?=\d)", " точка ", text)
    text = re.sub("[0-9]+", lambda m: " " + _number(m.group()) + " ", text)
    text = re.sub("[a-zA-Z]+", _english, text)
    text = text.replace("%", " процентов ").replace("+", " плюс ").replace("=", " равно ")
    text = re.sub(r"[^А-Яа-яЁё,.?! -]", " ", text)
    return re.sub(r"\s+([,.?!])", r"\1", " ".join(text.split()))


def _synthesize(say, text, check):
    pieces = []
    for part in textwrap.wrap(text, width=190, break_on_hyphens=False):
        if not re.search("[А-Яа-яЁё]", part):
            continue
        check()
        if part[-1] not in ".,!?":
            part += "."
        sound = np.asarray(say(part), dtype="<f4").ravel()
        if not np.all(np.isfinite(sound)):
            raise RuntimeError("Silero вернул некорректный звук.")
        peak = np.max(np.abs(sound), initial=0)
        if peak < 0.0001:
            raise RuntimeError("Silero вернул пустую реплику.")
        active = np.flatnonzero(np.abs(sound) > peak * 0.003)
        # Keep soft consonants but remove model padding at sentence boundaries.
        sound = sound[max(0, active[0] - RATE // 40):active[-1] + RATE // 25] * (0.90 / peak)
        fade = min(RATE // 200, len(sound) // 2)
        if fade:
            ramp = np.linspace(0, 1, fade)
            sound[:fade] *= ramp
            sound[-fade:] *= ramp[::-1]
        if pieces:
            pieces.append(np.zeros(RATE // 16, dtype="<f4"))
        pieces.append(sound)
    if not pieces:
        raise RuntimeError("Не удалось подготовить текст для озвучки.")
    return np.concatenate(pieces).astype("<f4", copy=False)


def _slots(cues, total):
    merged = []
    for cue in sorted(cues, key=lambda x: float(x["start"])):
        text = _spoken(cue["text"])
        if not re.search("[А-Яа-яЁё]", text):
            if any(c.isalnum() for c in cue["text"]):
                raise RuntimeError("После перевода осталась фраза, которую Silero не умеет прочитать.")
            continue
        start = max(0, round(float(cue["start"]) * RATE))
        end = min(total, max(start, round(float(cue["end"]) * RATE)))
        if start >= total:
            continue
        start = min(start, max(0, total - RATE // 2))
        if merged and start - merged[-1][0] < RATE * 0.55:
            # Merge simultaneous voices and tiny fragments instead of dropping a line.
            merged[-1][1] = max(merged[-1][1], end)
            merged[-1][2] += " " + text
        else:
            merged.append([start, end, text])
    for i, (start, end, text) in enumerate(merged):
        limit = merged[i + 1][0] - RATE // 40 if i + 1 < len(merged) else total
        # Borrow a small amount of silence before accelerating a dense phrase.
        yield start, min(limit, end + int(0.85 * RATE)) - start, text


def _window(slots, index, length, total):
    """Use extra silence only for fast lines. Never delay the next cue."""
    start, target, _ = slots[index]
    stop = slots[index + 1][0] - RATE // 40 if index + 1 < len(slots) else total
    return min(stop - start, max(target, math.ceil(length / 1.5) + RATE // 25))


def _tempo(length, window):
    if length <= window:
        return 1.
    return length / max(1, window - min(window // 10, RATE // 25))


def _fit(batch, ffmpeg):
    """Compress only overlong utterances, using a single FFmpeg graph per batch."""
    long = [(i, n, sound) for i, (_, n, sound) in enumerate(batch) if len(sound) > n]
    if not long:
        return batch
    graph = [f"[0:a]asplit={len(long)}" + "".join(f"[s{i}]" for i, _, _ in long)]
    offset = 0
    for i, n, sound in long:
        ratio = _tempo(len(sound), n)
        # FFmpeg atempo can skip samples above 2x. Chain smaller factors instead.
        count = max(1, math.ceil(math.log2(ratio)))
        tempo = ",".join([f"atempo={ratio**(1 / count):.9f}"] * count)
        graph.append(f"[s{i}]atrim=start_sample={offset}:end_sample={offset+len(sound)},"
                     f"asetpts=PTS-STARTPTS,{tempo},apad=whole_len={n},atrim=end_sample={n},"
                     f"asetpts=N/SR/TB[t{i}]")
        offset += len(sound)
    graph.append("".join(f"[t{i}]" for i, _, _ in long) + f"concat=n={len(long)}:v=0:a=1[out]")
    command = [ffmpeg, "-v", "error", *_PCM, "-i", "pipe:0",
               "-filter_complex_threads", str(profiles.current().tts_threads), "-filter_complex",
               ";".join(graph), "-map", "[out]", *_PCM, "pipe:1"]
    result = subprocess.run(command, input=b"".join(y.tobytes() for _, _, y in long),
                            capture_output=True, creationflags=_FLAGS, timeout=120)
    out = np.frombuffer(result.stdout, dtype="<f4")
    if result.returncode or len(out) != sum(n for _, n, _ in long):
        raise RuntimeError("FFmpeg не смог подогнать длительность речи. " +
                           result.stderr.decode(errors="replace")[-300:])
    offset = 0
    for i, n, _ in long:
        segment = out[offset:offset+n]
        if not np.any(segment):
            raise RuntimeError("Не удалось уместить реплику в доступную паузу.")
        batch[i] = (batch[i][0], n, segment)
        offset += n
    return batch


def _silence(stream, count, check):
    zero = bytes(RATE * 4)
    while count > 0:
        check()
        stream.write(zero[:count * 4])
        count -= RATE


def render(cues: list[dict], duration: float, output: Path, models: Path,
           ffmpeg: str, progress, check) -> dict:
    """Stream mono PCM into one AAC encoder. Never retain a full video in RAM."""
    total = round(duration * RATE)
    slots = list(_slots(cues, total))
    if not slots:
        raise RuntimeError("В переводе нет реплик для озвучки.")
    check()
    progress(0, "Загружаю голос Silero")
    say = _load(models)
    output.parent.mkdir(exist_ok=True, parents=True)
    tmp = output.with_suffix(output.suffix + ".partial")
    profile = profiles.current()
    ratios = []
    cmd = [ffmpeg, "-v", "error", "-y", *_PCM, "-i", "pipe:0", "-threads", str(profile.tts_threads), "-c:a", "aac",
           "-b:a", "80k", "-movflags", "+faststart", "-f", "mp4", str(tmp)]
    try:
        with tempfile.TemporaryFile() as errors:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=errors, creationflags=_FLAGS)
            try:
                written = 0
                batch = []
                samples = 0
                for i, (start, n, text) in enumerate(slots, start=1):
                    y = _synthesize(say, text, check)
                    n = _window(slots, i - 1, len(y), total)
                    ratios.append(_tempo(len(y), n))
                    batch.append((start, n, y))
                    samples += len(y)
                    progress(0.98 * i / len(slots), f"Озвучиваю реплику {i} из {len(slots)}")
                    if len(batch) < (6 if profile.cpu_only else 12) and samples < RATE * 75 and i < len(slots):
                        continue
                    check()
                    for pos, _, sound in _fit(batch, ffmpeg):
                        _silence(proc.stdin, pos - written, check)
                        proc.stdin.write(sound.tobytes())
                        written = pos + len(sound)
                    batch.clear()
                    samples = 0
                progress(0.99, "Сохраняю звуковую дорожку")
                _silence(proc.stdin, total - written, check)
                proc.stdin.close()
                if proc.wait(timeout=120):
                    raise BrokenPipeError()
                check()
            except BrokenPipeError as exc:
                errors.seek(0)
                raise RuntimeError("Ошибка кодирования звука. " +
                                   errors.read().decode(errors="replace")[-300:]) from exc
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                if not proc.stdin.closed:
                    try:
                        proc.stdin.close()
                    except BrokenPipeError:
                        pass
        tmp.replace(output)
    finally:
        tmp.unlink(missing_ok=True)
    progress(1, "Озвучка готова")
    return {"slots": len(ratios), "max_fit_ratio": round(max(ratios), 3),
            "over_1_5": sum(r > 1.5 for r in ratios)}
