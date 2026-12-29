"""python tests/compare_translation.py -- ID1 ID2 ID3

Сначала контрольные фразы, затем по 1–8 реплик в порядке ID. Первый перевод
включает загрузку при холодном старте. Время каждого вызова включает preflight.
number_recall учитывает вхождения чисел в той же реплике, записанные цифрами.
Числа прописью не учитываются. Дубли и сохранение цифр не оценивают смысл.
Все тексты остаются на диске. В stdout попадают только показатели и перевод
синтетического примера. Нагрузка в load.json относится ко всему компьютеру.
"""
import argparse
from collections import Counter
from contextlib import closing, redirect_stdout
import http.client
import io
import json
import os
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_translate
from loadmeter import LoadMeter
import pipeline
import profiles


CONTROLS = [
    "I'm Emily, the first woman to coach this team.",
    "Yesterday I was ready to resign, but I changed my mind.",
    "We won the match by two goals.",
    "Our goalkeeper saved a penalty in the final minute.",
    "We were on the ropes, but we pulled it off.",
    "Don't sell the striker even for 25 million euros.",
    "The GPU has 16 GB of VRAM and draws 180 W.",
    "The patch cuts reload time from 2.5 seconds to 1.8 seconds.",
    "Don't merge this branch until all 12 tests pass.",
]


def running():
    with closing(http.client.HTTPConnection("127.0.0.1", profiles.OLLAMA_PORT, timeout=5)) as conn:
        conn.request("GET", "/api/ps")
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Ошибка проверки Ollama HTTP {response.status}")
        return {m["name"]: m for m in json.loads(response.read(2**20))["models"]}


def metrics(source, ru):
    def digits(cues):
        return Counter((i, n.replace(",", ".")) for i, c in enumerate(cues)
                       for n in re.findall(r"\d+(?:[.,]\d+)?", c["text"]))

    def normalized(cues):
        return [" ".join(re.findall(r"\w+", c["text"].casefold())) for c in cues]

    left, right = normalized(source), normalized(ru)
    original, translated = digits(source), digits(ru)
    retained = (original & translated).total()
    return {
        "cues": len(right), "duplicates": len(right) - len(set(right)),
        "source_duplicates": len(left) - len(set(left)),
        "unchanged": sum(a == b for a, b in zip(left, right, strict=True)),
        "no_cyrillic": sum(not re.search("[а-яё]", s) for s in right),
        "source_numbers": original.total(), "matched_numbers": retained,
        "extra_numbers": translated.total() - retained,
        "number_recall": round(retained / original.total(), 4) if original else None,
    }


def compare(size, samples, run_id):
    folder = pipeline.DATA / "bench" / "comparison" / run_id / size
    folder.mkdir(parents=True, exist_ok=True)
    os.environ["PEREVOD_MODEL"] = f"qwen3:{size}"
    model = local_translate.preflight()
    report = {"model": model, "samples": [], "run_id": run_id,
              "profile": profiles.current().name, "loaded_before": model in running()}
    with redirect_stdout(io.StringIO()), LoadMeter(folder / "load.txt"):
        try:
            for name, language, title, source in samples:
                start = time.perf_counter()
                ru = local_translate.translate(source, language, title, lambda *_: None, lambda: None)
                seconds = time.perf_counter() - start
                loaded = running()[model]
                report["digest"] = loaded["digest"]
                stats = dict(metrics(source, ru), seconds=round(seconds, 4), size_vram=loaded["size_vram"])
                report["samples"].append({"id": name, "language": language, "title": (title or "")[:200],
                                          "input": source, "ru": ru, "metrics": stats})
        finally:
            pipeline.unload(model)
            deadline = time.monotonic() + 10
            while model in running():
                if time.monotonic() > deadline:
                    raise RuntimeError(f"Ollama не выгрузила {model}")
                time.sleep(0.5)
    stats = [s["metrics"] for s in report["samples"]]
    report["translation_s"] = round(sum(s["seconds"] for s in stats), 4)
    pipeline.write_json(folder / "report.json", report)
    print(json.dumps({"model_b": int(size[:-1]), "translation_s": report["translation_s"],
                      "metrics": stats, "controls": [c["text"] for c in report["samples"][0]["ru"]]},
                     ensure_ascii=False), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Сравнить локальные qwen3:8b и qwen3:14b")
    parser.add_argument("ids", nargs=3, metavar="ID")
    ids = parser.parse_args(argv).ids
    if len(set(map(str.casefold, ids))) != 3 or not all(pipeline.ID_RE.fullmatch(v) for v in ids):
        parser.error("Нужны три разных ID YouTube")
    controls = [{"start": i * 5, "end": i * 5 + 5, "text": t} for i, t in enumerate(CONTROLS)]
    samples = [("control", "en", "Team sports, games and technology", controls)]
    for vid in ids:
        data = pipeline.read_json(pipeline.cache_folder(pipeline.CACHE, vid) / "transcript.json")
        if not isinstance(data, dict) or not data.get("cues"):
            parser.error(f"Нет распознанных реплик для {vid}")
        samples.append((vid, data["language"], data.get("title", ""), data["cues"][:8]))
    previous = os.environ.get("PEREVOD_MODEL")
    run_id = str(time.time_ns())
    try:
        for size in ("8b", "14b"):
            compare(size, samples, run_id)
    finally:
        if previous is None:
            os.environ.pop("PEREVOD_MODEL", None)
        else:
            os.environ["PEREVOD_MODEL"] = previous


if __name__ == "__main__":
    main()
