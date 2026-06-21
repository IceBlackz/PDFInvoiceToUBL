import unittest
from io import BytesIO
from urllib.error import HTTPError
from unittest.mock import patch

from extractor import (
    _request_json,
    _run_ollama,
    _run_openai_responses,
    list_llm_models,
    normalise_llm_config,
)


class LlmProviderTest(unittest.TestCase):
    def test_openai_compatible_url_gets_v1_suffix(self):
        cfg = normalise_llm_config({
            "provider": "vllm",
            "base_url": "http://localhost:8000",
            "model": "qwen",
        })

        self.assertEqual(cfg["base_url"], "http://localhost:8000/v1")
        self.assertEqual(cfg["api_kind"], "openai_compat")

    def test_openai_api_provider_uses_responses_api_and_env_key(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": "sk-test"}):
            cfg = normalise_llm_config({"provider": "openai"})

        self.assertEqual(cfg["base_url"], "https://api.openai.com/v1")
        self.assertEqual(cfg["api_kind"], "openai_responses")
        self.assertEqual(cfg["api_key"], "sk-test")
        self.assertEqual(cfg["model"], "gpt-5.4-mini")

    def test_ollama_model_listing_parses_tags(self):
        with patch("extractor._request_json") as request:
            request.return_value = {"models": [{"name": "qwen3:8b"}, {"name": "nomic-embed-text"}]}

            models = list_llm_models({"provider": "ollama", "base_url": "http://host:11434"})

        self.assertEqual(models, ["qwen3:8b", "nomic-embed-text"])
        self.assertIn("/api/tags", request.call_args.args[0])

    def test_openai_model_listing_parses_data_ids(self):
        with patch("extractor._request_json") as request:
            request.return_value = {"data": [{"id": "local-model"}]}

            models = list_llm_models({"provider": "lm_studio", "base_url": "http://localhost:1234/v1"})

        self.assertEqual(models, ["local-model"])
        self.assertIn("/v1/models", request.call_args.args[0])

    def test_openai_model_listing_requires_api_key(self):
        with self.assertRaisesRegex(RuntimeError, "needs an API key"):
            list_llm_models({"provider": "openai", "api_key": ""})

    def test_openai_responses_request_parses_output_text(self):
        with patch("extractor._request_json") as request:
            request.return_value = {"output_text": '{"invoice_id":"123"}'}

            response = _run_openai_responses(
                "Return JSON",
                normalise_llm_config({"provider": "openai", "api_key": "sk-test", "model": "gpt-test"}),
            )

        self.assertEqual(response, '{"invoice_id":"123"}')
        self.assertIn("/v1/responses", request.call_args.args[0])
        self.assertEqual(request.call_args.kwargs["api_key"], "sk-test")
        payload = request.call_args.args[1]
        self.assertEqual(payload["model"], "gpt-test")
        self.assertEqual(payload["input"], "Return JSON")

    def test_http_error_includes_response_body(self):
        error = HTTPError(
            "http://localhost:11434/api/generate",
            500,
            "Internal Server Error",
            hdrs={},
            fp=BytesIO(b'{"error":"model does not support this request"}'),
        )
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "model does not support this request"):
                _request_json("http://localhost:11434/api/generate", {"model": "qwen3-vl"})

    def test_ollama_generate_disables_thinking_and_rejects_empty_content(self):
        with patch("extractor.detect_gpu", return_value={"has_gpu": False}):
            with patch("extractor._request_json") as request:
                request.return_value = {
                    "model": "qwen3.5:0.8b",
                    "response": "",
                    "done": True,
                    "done_reason": "stop",
                    "eval_count": 0,
                }

                with self.assertRaisesRegex(RuntimeError, "returned no text content"):
                    _run_ollama("Return JSON", normalise_llm_config({"model": "qwen3.5:0.8b"}))

        payload = request.call_args.args[1]
        self.assertIs(payload["think"], False)


if __name__ == "__main__":
    unittest.main()
