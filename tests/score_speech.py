"""Локальная оценка распознавания по двум стенограммам архива Белого дома.

Запуск: python tests/score_speech.py reference.html transcript.json
Самопроверка: python -m doctest tests/score_speech.py

Оценка WER приблизительна. Редакторы могли сократить или исправить живую
речь. Учитываем реплики журналистов. Убираем метки говорящих, ремарки и
помеченную ** редакторскую замену, оставляя исходное слово. Слова с дефисом
делим, внутренний апостроф сохраняем. Цифры не переводим в слова, сокращения
не раскрываем. Эти расхождения и различия монтажа тоже влияют на WER.

>>> short = "<p>Title</p><p>Remarks of President Barack Obama<br>Weekly Address</p>"
>>> reference_words(short + "<p>We’re&nbsp;here.<br/>It’s <b>OK!</b></p><p>Share</p>")
["we're", 'here', "it's", 'ok']
>>> press = "<p>3:40 PM</p><p>THE PRESIDENT: Yes. (Laughter.)</p><p>Q&nbsp; Why?</p>"
>>> reference_words(press + "<p>THE PRESIDENT: Prime Foreign** Minister.</p><p>END<br>4:13 PM</p>")
['yes', 'why', 'prime', 'minister']
>>> reference_words("<p>Not a speech.</p>")
Traceback (most recent call last):
...
ValueError: Не найдены границы стенограммы
>>> reference_words(press)
Traceback (most recent call last):
...
ValueError: Не найдены границы стенограммы
>>> score([], {"cues": []})
Traceback (most recent call last):
...
ValueError: Пустая стенограмма
>>> words("‘We’ll’ pay $1,200 — U.S. citizens.")
["we'll", 'pay', '1200', 'us', 'citizens']
>>> score(['a', 'b', 'c', 'd'], {"cues": [{"text": "A c"}, {"text": "d!"}]})
{'reference_words': 4, 'hypothesis_words': 3, 'errors': 1, 'wer_percent': 25.0, 'approximate': True}
>>> score(['one'], {"cues": []})["wer_percent"]
100.0
>>> distance(["one", "two"], ["three", "two", "four"])
2
>>> score(['a'], {"cues": [{}]})
Traceback (most recent call last):
...
ValueError: Ожидался transcript.json с массивом cues и строками text
"""
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unicodedata


class _Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paragraphs = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.current = []
        elif tag == "br" and self.current is not None:
            self.current.append(" ")

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == "p" and self.current is not None:
            self.paragraphs.append(" ".join("".join(self.current).split()))
            self.current = None


def words(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    text = text.translate(str.maketrans("’‘ʼ", "'''"))
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"\b(?:[a-z]\.){2,}", lambda m: m[0].replace(".", ""), text)
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", text)


def reference_words(html):
    parser = _Paragraphs()
    parser.feed(html)
    parser.close()
    paragraphs = parser.paragraphs
    start = None
    for i, paragraph in enumerate(paragraphs):
        # В обращении 02.07.2011 вся речь в одном <p> после заголовка.
        if paragraph.startswith("Remarks of President Barack Obama Weekly Address"):
            if i + 1 < len(paragraphs):
                return words(paragraphs[i + 1])
            break
        # В пресс-конференции 17.04.2014 распознаём обе стороны диалога.
        if start is None and paragraph.startswith("THE PRESIDENT:"):
            start = i
        if start is not None and re.match(r"^END\b", paragraph):
            speech = " ".join(re.sub(r"^(?:THE PRESIDENT:|Q\b:?)\s*", "", p)
                              for p in paragraphs[start:i])
            speech = re.sub(r"\([^)]*\)|\b\w+\*\*", " ", speech)
            return words(speech)
    raise ValueError("Не найдены границы стенограммы")


def distance(expected, actual):
    """Расстояние Левенштейна по словам с хранением двух строк матрицы."""
    previous = list(range(len(actual) + 1))
    for i, ref in enumerate(expected, 1):
        row = [i]
        for j, hyp in enumerate(actual, 1):
            row.append(min(previous[j] + 1, row[-1] + 1, previous[j - 1] + (ref != hyp)))
        previous = row
    return previous[-1]


def score(expected, transcript):
    if not expected:
        raise ValueError("Пустая стенограмма")
    cues = transcript.get("cues") if isinstance(transcript, dict) else None
    if not isinstance(cues, list) or not all(
        isinstance(c, dict) and isinstance(c.get("text"), str) for c in cues
    ):
        raise ValueError("Ожидался transcript.json с массивом cues и строками text")
    actual = words(" ".join(c["text"] for c in cues))
    errors = distance(expected, actual)
    return {"reference_words": len(expected), "hypothesis_words": len(actual),
            "errors": errors, "wer_percent": round(100 * errors / len(expected), 4),
            "approximate": True}


def main():
    parser = argparse.ArgumentParser(description="Приблизительная WER для записей Белого дома")
    parser.add_argument("reference", type=Path, help="Официальная стенограмма HTML")
    parser.add_argument("transcript", type=Path, help="Результат ASR в формате transcript.json")
    args = parser.parse_args()
    try:
        expected = reference_words(args.reference.read_text(encoding="utf-8-sig"))
        transcript = json.loads(args.transcript.read_text(encoding="utf-8-sig"))
        print(json.dumps(score(expected, transcript)))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
