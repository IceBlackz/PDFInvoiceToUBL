import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

from extractor import INVOICE_JSON_SCHEMA, build_prompt, parse_llm_response
from llm_providers import (
    CLOUD_MODELS,
    LLM_PROVIDER_PRESETS,
    _request_json,
    fetch_model_choices,
    filter_cloud_models,
    list_llm_models,
    normalise_llm_config,
    run_llm,
    sends_data_off_network,
)

NO_KEYS = {"OPENAI_API_KEY": "", "ANTHROPIC_API_KEY": "", "GEMINI_API_KEY": ""}
ANSWER = '{"invoice_id":"123"}'


class FakeServer:
    """Records requests and replies with canned (status, content type, body) answers."""

    def __init__(self, *replies):
        self.requests = []
        replies = list(replies)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _reply(self):
                size = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(size)) if size else None
                outer.requests.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
                status, kind, payload = replies.pop(0)
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Retry-After", "0")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = do_POST = _reply

            def log_message(self, *_args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_args):
        self.server.shutdown()
        self.server.server_close()


def as_json(payload, status=200):
    return status, "application/json", json.dumps(payload).encode()


def claude_stream(text, stop_reason="end_turn"):
    events = [
        {"type": "message_start", "message": {
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None}, "usage": {"output_tokens": 5}},
        {"type": "message_stop"},
    ]
    body = "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events)
    return 200, "text/event-stream", body.encode()


@patch.dict(os.environ, NO_KEYS)
class ConfigTest(unittest.TestCase):
    def test_openai_compatible_url_gets_v1_suffix(self):
        cfg = normalise_llm_config({"provider": "vllm", "base_url": "http://localhost:8000", "model": "qwen"})

        self.assertEqual(cfg["base_url"], "http://localhost:8000/v1")
        self.assertEqual(cfg["api_kind"], "openai_compat")

    def test_every_cloud_provider_reads_its_environment_key(self):
        for provider, preset in LLM_PROVIDER_PRESETS.items():
            if not preset.get("cloud"):
                continue
            with self.subTest(provider), patch.dict(os.environ, {preset["api_key_env"]: "env-key"}):
                self.assertEqual(normalise_llm_config({"provider": provider, "api_key": ""})["api_key"], "env-key")
                self.assertEqual(normalise_llm_config({"provider": provider, "api_key": "typed"})["api_key"], "typed")

    def test_environment_key_is_not_sent_to_a_custom_address(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "env-key"}):
            cfg = normalise_llm_config({"provider": "openai", "base_url": "https://proxy.example.com/v1"})

        self.assertEqual(cfg["api_key"], "")

    def test_default_model_is_the_recommended_one(self):
        for provider, models in CLOUD_MODELS.items():
            self.assertEqual(LLM_PROVIDER_PRESETS[provider]["default_model"], models[0].id)
            self.assertEqual(models[0].tier, "recommended")

    def test_knows_when_data_leaves_the_network(self):
        cases = {
            "http://localhost:8000": False,
            "http://127.0.0.1:8000": False,
            "http://192.168.1.20:8000": False,
            "http://gpu-box:8000": False,
            "https://llm.example.com": True,
            "http://8.8.8.8": True,
        }
        for url, expected in cases.items():
            with self.subTest(url):
                cfg = normalise_llm_config({"provider": "custom_openai", "base_url": url})
                self.assertIs(sends_data_off_network(cfg), expected)
        self.assertTrue(sends_data_off_network(normalise_llm_config({"provider": "gemini"})))


@patch.dict(os.environ, NO_KEYS)
class ModelListTest(unittest.TestCase):
    def test_ollama_and_compatible_listing(self):
        with FakeServer(as_json({"models": [{"name": "qwen3:8b"}]}), as_json({"data": [{"id": "local"}]})) as server:
            self.assertEqual(list_llm_models({"provider": "ollama", "base_url": server.url}), ["qwen3:8b"])
            self.assertEqual(list_llm_models({"provider": "lm_studio", "base_url": server.url}), ["local"])

        self.assertEqual([request[0] for request in server.requests], ["/api/tags", "/v1/models"])

    def test_gemini_listing_follows_pages(self):
        pages = (
            as_json({"models": [{"name": "models/gemini-helium"}], "nextPageToken": "a b"}),
            as_json({"models": [{"name": "models/gemini-4-carbon"}]}),
        )
        with FakeServer(*pages) as server:
            models = list_llm_models({"provider": "gemini", "base_url": server.url, "api_key": "g-key"})

        self.assertEqual(models, ["gemini-helium", "gemini-4-carbon"])
        self.assertEqual(server.requests[0][1]["x-goog-api-key"], "g-key")
        self.assertNotIn("g-key", server.requests[0][0])
        self.assertIn("pageToken=a%20b", server.requests[1][0])

    def test_claude_listing(self):
        reply = as_json({"data": [{"id": "claude-opus-5-6", "type": "model", "display_name": "x", "created_at": "2026-01-01T00:00:00Z"}],
                         "has_more": False, "first_id": None, "last_id": None})
        with FakeServer(reply) as server:
            models = list_llm_models({"provider": "anthropic", "base_url": server.url, "api_key": "a-key"})

        self.assertEqual(models, ["claude-opus-5-6"])
        self.assertEqual(server.requests[0][1]["authorization"], "Bearer a-key")

    def test_cloud_filter_puts_suggestions_first_and_hides_other_kinds(self):
        models = filter_cloud_models("openai", [
            "gpt-5.4-mini", "gpt-6-luna", "gpt-realtime-2", "text-embedding-3-large", "gpt-image-2",
            "gpt-6.2-sol", "gpt-6.2-sol-2026-11-01", "whisper-1", "o3",
        ])

        self.assertEqual(models, ["gpt-6.2-sol", "gpt-6-luna", "o3", "gpt-5.4-mini"])

    def test_suggestions_are_offered_without_a_key(self):
        choices = fetch_model_choices({"provider": "anthropic"})

        self.assertIn("claude-opus-5-6", choices.models)
        self.assertEqual(choices.recommended, "claude-opus-5-6")
        self.assertIn("needs an API key", choices.error)


@patch.dict(os.environ, NO_KEYS)
class RequestTest(unittest.TestCase):
    def run_against(self, provider, reply, model=None, **extra):
        replies = reply if isinstance(reply, list) else [reply]
        with FakeServer(*replies) as server:
            config = {"provider": provider, "base_url": server.url, "api_key": "key", "model": model}
            try:
                return run_llm("Return JSON", config, INVOICE_JSON_SCHEMA, **extra), server.requests[-1]
            except RuntimeError as exc:
                return exc, server.requests[-1]

    def test_openai(self):
        reply = as_json({"status": "completed", "output": [
            {"type": "reasoning", "summary": []},
            {"type": "message", "content": [{"type": "output_text", "text": ANSWER}]},
        ]})
        answer, (path, headers, body) = self.run_against("openai", reply)

        self.assertEqual(answer, ANSWER)
        self.assertEqual(path, "/v1/responses")
        self.assertEqual(headers["authorization"], "Bearer key")
        self.assertIs(body["store"], False)
        self.assertEqual(body["reasoning"], {"effort": "low"})
        self.assertIs(body["text"]["format"]["strict"], True)

    def test_unlisted_models_get_no_reasoning_setting(self):
        reply = as_json({"status": "completed", "output": [{"content": [{"type": "output_text", "text": ANSWER}]}]})
        _answer, (_path, _headers, body) = self.run_against("openai", reply, "gpt-4.1")

        self.assertEqual(body["model"], "gpt-4.1")
        self.assertNotIn("reasoning", body)

    def test_openai_reports_truncation_and_refusal(self):
        cut = as_json({"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}, "output": []})
        self.assertIn("ran out of output space", str(self.run_against("openai", cut)[0]))
        refused = as_json({"status": "completed", "output": [{"content": [{"type": "refusal", "refusal": "no"}]}]})
        self.assertIn("declined", str(self.run_against("openai", refused)[0]))

    def test_gemini(self):
        reply = as_json({"status": "completed", "steps": [
            {"type": "thought", "content": [{"type": "text", "text": "hmm"}]},
            {"type": "model_output", "content": [{"type": "text", "text": ANSWER}]},
        ]})
        answer, (path, headers, body) = self.run_against("gemini", reply)

        self.assertEqual(answer, ANSWER)
        self.assertEqual(path, "/interactions")
        self.assertEqual(headers["x-goog-api-key"], "key")
        self.assertIs(body["store"], False)
        self.assertEqual(body["response_format"]["schema"], INVOICE_JSON_SCHEMA)

    def test_claude(self):
        answer, (path, headers, body) = self.run_against("anthropic", claude_stream(ANSWER))

        self.assertEqual(answer, ANSWER)
        self.assertTrue(path.startswith("/v1/messages"))
        self.assertEqual(headers["authorization"], "Bearer key")
        self.assertEqual(body["model"], "claude-opus-5-6")
        self.assertEqual(body["output_config"]["effort"], "medium")
        self.assertEqual(body["output_config"]["format"]["schema"], INVOICE_JSON_SCHEMA)
        self.assertEqual(body["fallbacks"], "default")

    def test_claude_reports_refusal_and_bad_key(self):
        self.assertIn("declined", str(self.run_against("anthropic", claude_stream("", "refusal"))[0]))
        bad_key = as_json({"type": "error", "error": {"type": "authentication_error", "message": "invalid"}}, 401)
        self.assertIn("API key was not accepted", str(self.run_against("anthropic", bad_key)[0]))

    def test_cloud_requests_retry_when_the_server_is_busy(self):
        ok = as_json({"status": "completed", "output": [{"content": [{"type": "output_text", "text": ANSWER}]}]})
        answer, _request = self.run_against("openai", [as_json({"error": {"message": "busy"}}, 503), ok])

        self.assertEqual(answer, ANSWER)

    def test_key_is_never_sent_over_plain_http_to_the_internet(self):
        with patch("llm_providers._request_json") as request:
            with self.assertRaisesRegex(RuntimeError, "unencrypted"):
                run_llm("x", {"provider": "openai", "base_url": "http://proxy.example.com", "api_key": "key"})
        request.assert_not_called()

    def test_http_error_includes_response_body(self):
        error = HTTPError("http://localhost", 500, "Error", hdrs={}, fp=BytesIO(b'{"error":"model does not support this"}'))
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "model does not support this"):
                _request_json("http://localhost:11434/api/generate", {"model": "x"})

    def test_ollama_disables_thinking_fits_the_prompt_and_rejects_empty_content(self):
        reply = as_json({"response": "", "done": True, "done_reason": "stop"})
        with FakeServer(reply) as server:
            with self.assertRaisesRegex(RuntimeError, "returned no text content"):
                run_llm("x" * 30000, {"provider": "ollama", "base_url": server.url})

        body = server.requests[0][2]
        self.assertIs(body["think"], False)
        self.assertGreaterEqual(body["options"]["num_ctx"], 30000 // 3 + body["options"]["num_predict"])


class PromptAndParsingTest(unittest.TestCase):
    def test_schema_is_strict_without_nullable_fields(self):
        def check(node):
            self.assertIsInstance(node["type"], str)
            if node["type"] == "object":
                self.assertEqual(node["required"], list(node["properties"]))
                self.assertIs(node["additionalProperties"], False)
                for child in node["properties"].values():
                    check(child)
            elif node["type"] == "array":
                check(node["items"])

        check(INVOICE_JSON_SCHEMA)
        self.assertIn("invoice_id", INVOICE_JSON_SCHEMA["properties"])

    @patch("extractor.get_relevant_examples")
    def test_prompt_and_examples_agree_on_missing_values(self, examples):
        examples.return_value = [{"text_snippet": "t", "correct_output": {"due_date": None}}]

        self.assertIn('"due_date": ""', build_prompt("invoice", structured=True))
        self.assertIn('"due_date": null', build_prompt("invoice"))

    def test_urls_and_markup_in_values_survive(self):
        text = '{"payment_terms": "Pay at https://example.com // now", "supplier_name": "A <b>B</b> {C}"}'

        self.assertEqual(parse_llm_response(text), json.loads(text))

    def test_repairs_sloppy_local_output(self):
        text = '<think>x</think>```json\n{"a": None, "url": "https://x.nl", // note\n "b": "1",}\n```'

        self.assertEqual(parse_llm_response(text), {"a": None, "url": "https://x.nl", "b": "1"})


if __name__ == "__main__":
    unittest.main()
