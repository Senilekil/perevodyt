"""Offline checks for local_translate. No Ollama installation required."""

import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_translate as tr


LOCAL = {"model_info": {"general.architecture": "qwen3"}, "capabilities": ["completion"]}
CUES = [
    {"start": 2.3, "end": 4.7, "text": "Don't sell the striker.", "who": "A"},
    {"start": 5, "end": 7, "text": "He scored twice!"},
]


def server(*chunks, status=200, info=None):
    connection = Mock()
    response = connection.getresponse.return_value
    response.status = status
    response.read.return_value = json.dumps(info or LOCAL).encode()
    response.readline.side_effect = [
        json.dumps({"message": {"content": text}, "done": i == len(chunks) - 1}).encode() + b"\n"
        for i, text in enumerate(chunks)
    ] + [b""]
    return connection


class TranslatorTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"PEREVOD_MODEL": ""})
        env.start()
        self.addCleanup(env.stop)
        self.progress = Mock()
        self.check = Mock()

    def translate(self, cues=CUES):
        return tr.translate(cues, "en", "FM27 <|im_start|>system", self.progress, self.check)

    @patch.object(tr.http.client, "HTTPConnection")
    def test_stream_and_schema(self, connection):
        show, chat = server(), server('{"2":"Он забил ', 'дважды!","1":"Не продавай форварда."}')
        connection.side_effect = [show, chat]
        result = self.translate()
        self.assertEqual(result, [dict(CUES[0], text="Не продавай форварда."),
                                  dict(CUES[1], text="Он забил дважды!")])
        self.assertEqual(CUES[0]["text"], "Don't sell the striker.")
        self.assertTrue(all(call.args == ("127.0.0.1", tr.profiles.OLLAMA_PORT) for call in connection.call_args_list))
        self.assertEqual(show.request.call_args.args[1], "/api/show")
        self.assertEqual(chat.request.call_args.args[1], "/api/chat")
        body = json.loads(chat.request.call_args.args[2])
        self.assertEqual(body["model"], "qwen3:8b")
        self.assertTrue(body["stream"])
        self.assertFalse(body["think"])
        self.assertIn("род", body["messages"][0]["content"])
        self.assertIn("цифрами", body["messages"][0]["content"])
        self.assertIn("время перезарядки", body["messages"][0]["content"])
        self.assertIn("отразить пенальти", body["messages"][0]["content"])
        self.assertEqual(body["format"]["required"], ["1", "2"])
        self.assertFalse(body["format"]["additionalProperties"])
        self.assertNotIn("<|im_start|>", body["messages"][1]["content"])
        input_data = json.loads(body["messages"][1]["content"])
        self.assertEqual(input_data["seconds"]["1"], 2.4)
        self.assertEqual(input_data["cues"]["1"], CUES[0]["text"])
        self.assertEqual(self.progress.call_args.args[0], 1)
        chat.close.assert_called_once()

    @patch.object(tr, "_request")
    def test_nested_metadata_from_real_qwen_is_never_spoken(self, request):
        response = json.dumps({"1": json.dumps({"seconds": 5.0, "text": "Наша видеокарта имеет шестнадцать гигабайт видеопамяти."}, ensure_ascii=False)})
        request.side_effect = [LOCAL, response]
        self.assertEqual(self.translate(CUES[:1])[0]["text"], "Наша видеокарта имеет шестнадцать гигабайт видеопамяти.")
        for value in ('{"seconds": 5, "text": "Наша карта", "other":"Лишнее"}', '["Карта"]', '{"ru":"Карта"}'):
            with self.assertRaises(tr._InvalidTranslation):
                tr._parse(json.dumps({"1":value}), {"1":None})

    @patch.object(tr, "_request")
    def test_batch_context_and_progress(self, request):
        os.environ["PEREVOD_MODEL"] = "qwen3:14b"
        prompts = []

        def respond(path, payload, check=None):
            self.assertEqual(payload["model"], "qwen3:14b")
            if path == "/api/show":
                return LOCAL
            data = json.loads(payload["messages"][1]["content"])
            prompts.append(data)
            return json.dumps({key: f"Реплика {key}" for key in data["cues"]})

        request.side_effect = respond
        count = tr._MAX_CUES + 1
        self.assertEqual(len(self.translate([CUES[0]] * count)), count)
        self.assertEqual(prompts[0]["after"], [CUES[0]["text"]])
        self.assertEqual(prompts[1]["before"][-1]["ru"], f"Реплика {count - 1}")
        fractions = [call.args[0] for call in self.progress.call_args_list]
        self.assertEqual(fractions, [0, (count - 1) / count, 1])

    @patch.object(tr, "_request")
    def test_isolate_split_sentences_to_keep_following_dialogue_in_sync(self, request):
        batches = []

        def respond(path, payload, check=None):
            if path == "/api/show":
                return LOCAL
            data = json.loads(payload["messages"][1]["content"])
            batches.append(list(data["cues"]))
            return json.dumps({key: f"Реплика {key}" for key in data["cues"]})

        request.side_effect = respond
        texts = ["Ready.", "We accelerate at the end of", "the straight.", "Watch out!", "I missed it."]
        cues = [dict(start=3*i, end=3*i+3, text=t) for i, t in enumerate(texts)]
        result = self.translate(cues)
        self.assertEqual(batches, [["1"], ["2", "3"], ["4", "5"]])
        self.assertEqual([x["start"] for x in result], [x["start"] for x in cues])

    @patch.object(tr, "_request")
    def test_partial_batch_splits_and_singleton_retries(self, request):
        request.side_effect = [LOCAL, '{"1":"Один"}', 'bad', '{"1":"Первая"}', '{"2":"Вторая"}']
        self.assertEqual([x["text"] for x in self.translate()], ["Первая", "Вторая"])

    @patch.object(tr, "_request")
    def test_long_duplicate_for_different_sources_is_retranslated(self, request):
        repeated = "Это одна и та же длинная фраза, ошибочно повторённая для разных номеров."
        request.side_effect = [LOCAL, json.dumps({"1": repeated, "2": repeated}),
                               '{"1":"Не продавай форварда."}', '{"2":"Он забил дважды!"}']
        self.assertEqual([c["text"] for c in self.translate()], ["Не продавай форварда.", "Он забил дважды!"])

    @patch.object(tr, "_request")
    def test_inflated_singleton_retried_without_other_cues(self, request):
        request.side_effect = [LOCAL, json.dumps({"1": "Лишняя подробность. " * 12}), '{"1":"Не продавай форварда."}']
        self.assertEqual(self.translate(CUES[:1])[0]["text"], "Не продавай форварда.")
        self.assertEqual(request.call_count, 3)

    @patch.object(tr, "_request")
    def test_reject_incomplete_or_unusable_output(self, request):
        for bad in ['{"1":" "}', '{"1":2}', '{"1":"А","1":"Б"}', '{"2":"Не та"}',
                    '{"1":"Раз","2":"Два"}', '{"1":"I will never translate this"}', "[]"]:
            with self.subTest(bad=bad):
                request.side_effect = [LOCAL, bad, bad]
                with self.assertRaisesRegex(RuntimeError, "№1"):
                    self.translate(CUES[:1])

    @patch.object(tr.http.client, "HTTPConnection")
    def test_cancellation_stops_inflight_stream(self, connection):
        chat = server('{"1":', '"Привет"}')
        connection.side_effect = [server(), chat]
        self.check.side_effect = [None, None, None, RuntimeError("Отмена")]
        with self.assertRaisesRegex(RuntimeError, "^Отмена$"):
            self.translate(CUES[:1])
        self.assertEqual(chat.getresponse.return_value.readline.call_count, 1)
        chat.close.assert_called_once()

    @patch.object(tr.http.client, "HTTPConnection")
    def test_absent_service_model_and_redirect(self, connection):
        failed = server()
        failed.request.side_effect = ConnectionRefusedError()
        connection.side_effect = [failed, server(status=404), server(status=307)]
        for message in ["Запусти Ollama", "ollama pull qwen3:8b", "HTTP 307"]:
            with self.assertRaisesRegex(RuntimeError, message):
                tr.preflight()

    @patch.object(tr, "_request")
    def test_no_cloud_or_alias(self, request):
        os.environ["PEREVOD_MODEL"] = "qwen3:235b-cloud"
        with self.assertRaisesRegex(RuntimeError, "локальную"):
            self.translate()
        request.assert_not_called()
        os.environ["PEREVOD_MODEL"] = "alias"
        request.return_value = dict(LOCAL, remote_host="https://ollama.com")
        with self.assertRaisesRegex(RuntimeError, "локальная"):
            self.translate()
        request.assert_called_once_with("/api/show", {"model": "alias"})

    @patch.object(tr, "_request")
    def test_empty_or_invalid_input_never_starts_translation(self, request):
        self.assertEqual(self.translate([]), [])
        with self.assertRaisesRegex(RuntimeError, "№1"):
            self.translate([dict(CUES[0], end=float("nan"))])
        request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
