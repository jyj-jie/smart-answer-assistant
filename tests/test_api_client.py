import unittest
from unittest.mock import Mock

import requests

from api_client import QAClient


class DummyResponse:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json_data = json_data or {}
        self.text = text

    def json(self):
        if isinstance(self._json_data, Exception):
            raise self._json_data
        return self._json_data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(response=self)


class QAClientTests(unittest.TestCase):
    def test_extract_json_answer_should_work(self):
        self.assertEqual(QAClient._extract_json_answer('{"answer":"A"}'), "A")
        self.assertEqual(QAClient._extract_json_answer("{'answer':'b'}"), "B")

    def test_build_url_should_sanitize_wrapped_base_url(self):
        client = QAClient(
            {"api_key": "k", "base_url": "`https://api.example.com`", "model": "m"}
        )
        self.assertEqual(
            client._build_url(),
            "https://api.example.com/v1/chat/completions",
        )

    def test_build_url_with_plain_host(self):
        client = QAClient(
            {"api_key": "k", "base_url": "https://api.example.com", "model": "m"}
        )
        self.assertEqual(
            client._build_url(),
            "https://api.example.com/v1/chat/completions",
        )

    def test_build_url_with_v1_host(self):
        client = QAClient(
            {"api_key": "k", "base_url": "https://api.example.com/v1", "model": "m"}
        )
        self.assertEqual(
            client._build_url(),
            "https://api.example.com/v1/chat/completions",
        )

    def test_answer_success(self):
        client = QAClient(
            {"api_key": "k", "base_url": "https://api.example.com", "model": "m"}
        )
        resp = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": "答案：B"}}]},
        )
        client.session.post = Mock(return_value=resp)

        result = client.answer("题目")
        self.assertEqual(result, "B")

    def test_answer_should_parse_json_content(self):
        client = QAClient(
            {"api_key": "k", "base_url": "https://api.example.com", "model": "m"}
        )
        resp = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": '{"answer":"C"}'}}]},
        )
        client.session.post = Mock(return_value=resp)

        result = client.answer("题目")
        self.assertEqual(result, "C")

    def test_answer_should_use_local_cache_for_same_question(self):
        client = QAClient(
            {"api_key": "k", "base_url": "https://api.example.com", "model": "m"}
        )
        resp = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": '{"answer":"D"}'}}]},
        )
        client.session.post = Mock(return_value=resp)

        first = client.answer("同一道题 A.1 B.2 C.3 D.4")
        second = client.answer("同一道题 A.1 B.2 C.3 D.4")
        self.assertEqual(first, "D")
        self.assertEqual(second, "D")
        self.assertEqual(client.session.post.call_count, 1)

    def test_answer_should_fallback_to_reasoning_content(self):
        client = QAClient(
            {"api_key": "k", "base_url": "https://api.example.com", "model": "m"}
        )
        resp = DummyResponse(
            status_code=200,
            json_data={
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "reasoning_content": "The correct option is C",
                        }
                    }
                ]
            },
        )
        client.session.post = Mock(return_value=resp)

        result = client.answer("题目")
        self.assertEqual(result, "C")

    def test_answer_should_extract_from_reasoning_option_list(self):
        client = QAClient(
            {"api_key": "k", "base_url": "https://api.example.com", "model": "m"}
        )
        resp = DummyResponse(
            status_code=200,
            json_data={
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "reasoning_content": "查看选项：A. 3 - 错误 B. 4 - 正确 C. 5 - 错误",
                        }
                    }
                ]
            },
        )
        client.session.post = Mock(return_value=resp)

        result = client.answer("题目")
        self.assertEqual(result, "B")

    def test_answer_should_retry_when_fast_stage_empty(self):
        client = QAClient(
            {
                "api_key": "k",
                "base_url": "https://api.example.com",
                "model": "m",
                "choice_fast_enabled": True,
                "choice_retry_enabled": True,
                "choice_first_tokens": 96,
                "choice_second_tokens": 128,
            }
        )
        first = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": "", "reasoning_content": ""}}]},
        )
        second = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": "B"}}]},
        )
        client.session.post = Mock(side_effect=[first, second])

        result = client.answer("A.选项1 B.选项2 C.选项3 D.选项4")
        self.assertEqual(result, "B")
        self.assertEqual(client.session.post.call_count, 2)

    def test_answer_should_not_take_a_from_reasoning_option_list(self):
        client = QAClient(
            {
                "api_key": "k",
                "base_url": "https://api.example.com",
                "model": "m",
                "choice_fast_enabled": True,
                "choice_retry_enabled": True,
            }
        )
        first = DummyResponse(
            status_code=200,
            json_data={
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "reasoning_content": "A. 方案一 B. 方案二 C. 方案三 D. 方案四",
                        }
                    }
                ]
            },
        )
        second = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": "C"}}]},
        )
        client.session.post = Mock(side_effect=[first, second])

        result = client.answer("A.选项1 B.选项2 C.选项3 D.选项4")
        self.assertEqual(result, "C")
        self.assertEqual(client.session.post.call_count, 2)

    def test_answer_should_not_take_a_from_content_option_list(self):
        client = QAClient(
            {
                "api_key": "k",
                "base_url": "https://api.example.com",
                "model": "m",
                "choice_fast_enabled": True,
                "choice_retry_enabled": True,
            }
        )
        first = DummyResponse(
            status_code=200,
            json_data={
                "choices": [
                    {
                        "message": {
                            "content": "A. 方案一 B. 方案二 C. 方案三 D. 方案四",
                            "reasoning_content": "",
                        }
                    }
                ]
            },
        )
        second = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": "C"}}]},
        )
        client.session.post = Mock(side_effect=[first, second])

        result = client.answer("A.选项1 B.选项2 C.选项3 D.选项4")
        self.assertEqual(result, "C")
        self.assertEqual(client.session.post.call_count, 2)

    def test_answer_should_not_take_a_from_multiline_content_option_list(self):
        client = QAClient(
            {
                "api_key": "k",
                "base_url": "https://api.example.com",
                "model": "m",
                "choice_fast_enabled": True,
                "choice_retry_enabled": True,
            }
        )
        first = DummyResponse(
            status_code=200,
            json_data={
                "choices": [
                    {
                        "message": {
                            "content": "A. 方案一\nB. 方案二\nC. 方案三\nD. 方案四",
                            "reasoning_content": "",
                        }
                    }
                ]
            },
        )
        second = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": "B"}}]},
        )
        client.session.post = Mock(side_effect=[first, second])

        result = client.answer("A.选项1 B.选项2 C.选项3 D.选项4")
        self.assertEqual(result, "B")
        self.assertEqual(client.session.post.call_count, 2)

    def test_answer_should_retry_even_when_fast_disabled(self):
        client = QAClient(
            {
                "api_key": "k",
                "base_url": "https://api.example.com",
                "model": "m",
                "choice_fast_enabled": False,
                "choice_retry_enabled": True,
            }
        )
        first = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": "", "reasoning_content": ""}}]},
        )
        second = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": "D"}}]},
        )
        client.session.post = Mock(side_effect=[first, second])

        result = client.answer("A.选项1 B.选项2 C.选项3 D.选项4")
        self.assertEqual(result, "D")
        self.assertEqual(client.session.post.call_count, 2)

    def test_answer_http_400_contains_detail(self):
        client = QAClient(
            {"api_key": "k", "base_url": "https://api.example.com", "model": "m"}
        )
        resp = DummyResponse(
            status_code=400,
            json_data={"error": {"message": "bad model"}},
            text='{"error":{"message":"bad model"}}',
        )
        client.session.post = Mock(return_value=resp)

        with self.assertRaises(Exception) as ctx:
            client.answer("题目")

        msg = str(ctx.exception)
        self.assertIn("HTTP错误：400", msg)
        self.assertIn("bad model", msg)

    def test_update_config_should_sanitize_wrapped_values(self):
        client = QAClient()
        client.update_config(" 'k' ", " `https://api.example.com` ", " `kimi-k2.5` ")
        self.assertEqual(client.api_key, "k")
        self.assertEqual(client.base_url, "https://api.example.com")
        self.assertEqual(client.model, "kimi-k2.5")

    def test_update_config_should_apply_tuning(self):
        client = QAClient()
        client.update_config(
            "k",
            "https://api.example.com",
            "gpt-4o-mini",
            tuning={
                "choice_fast_enabled": "false",
                "choice_retry_enabled": "true",
                "choice_first_tokens": "72",
                "choice_second_tokens": "140",
                "choice_first_timeout": "9",
                "choice_second_timeout": "13",
                "choice_temperature": "0.3",
                "general_temperature": "0.2",
            },
        )
        self.assertFalse(client.tuning["choice_fast_enabled"])
        self.assertTrue(client.tuning["choice_retry_enabled"])
        self.assertEqual(client.tuning["choice_first_tokens"], 72)
        self.assertEqual(client.tuning["choice_second_tokens"], 140)
        self.assertEqual(client.tuning["choice_first_timeout"], 9.0)
        self.assertEqual(client.tuning["choice_second_timeout"], 13.0)
        self.assertEqual(client.tuning["choice_temperature"], 0.3)
        self.assertEqual(client.tuning["general_temperature"], 0.2)

    def test_kimi_model_should_force_temperature_to_one(self):
        client = QAClient(
            {
                "api_key": "k",
                "base_url": "https://api.example.com",
                "model": "kimi-k2.5",
                "choice_temperature": 0.1,
                "general_temperature": 0.2,
            }
        )
        self.assertEqual(client.tuning["choice_temperature"], 1.0)
        self.assertEqual(client.tuning["general_temperature"], 1.0)

    def test_answer_should_use_choice_temperature_in_payload(self):
        client = QAClient(
            {
                "api_key": "k",
                "base_url": "https://api.example.com",
                "model": "m",
                "choice_temperature": 0.4,
            }
        )
        resp = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": "B"}}]},
        )
        client.session.post = Mock(return_value=resp)

        result = client.answer("A.选项1 B.选项2 C.选项3 D.选项4")
        self.assertEqual(result, "B")
        self.assertEqual(client.session.post.call_args.kwargs["json"]["temperature"], 0.4)

    def test_answer_should_use_fallback_request_when_all_stages_empty(self):
        client = QAClient(
            {
                "api_key": "k",
                "base_url": "https://api.example.com",
                "model": "m",
                "choice_fast_enabled": True,
                "choice_retry_enabled": True,
                "choice_fallback_enabled": True,
            }
        )
        first = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": "", "reasoning_content": ""}}]},
        )
        second = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": "", "reasoning_content": ""}}]},
        )
        fallback = DummyResponse(
            status_code=200,
            json_data={"choices": [{"message": {"content": "D"}}]},
        )
        client.session.post = Mock(side_effect=[first, second, fallback])

        result = client.answer("A.选项1 B.选项2 C.选项3 D.选项4")
        self.assertEqual(result, "D")
        self.assertEqual(client.session.post.call_count, 3)


if __name__ == "__main__":
    unittest.main()
