"""Cloud and local LLM providers: configuration, model lists, suggestions and requests.

Everything provider-specific lives here. ``extractor.py`` builds the prompt and
parses the answer; the GUI only needs the presets, ``fetch_model_choices`` and
``run_llm``.
"""

from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import json
import os
import re
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urljoin, urlsplit


DEFAULT_MODEL = "ministral-3:3b"
DEFAULT_LLM_PROVIDER = "ollama"

# Room for long invoices plus the hidden reasoning tokens of current cloud models.
CLOUD_MAX_OUTPUT_TOKENS = 32000
LOCAL_MAX_OUTPUT_TOKENS = 8192
REQUEST_TIMEOUT = 300
LIST_TIMEOUT = 10
RETRY_STATUSES = {429, 500, 502, 503, 504, 529}


# ── Provider presets ──────────────────────────────────────────────────────────

LLM_PROVIDER_PRESETS = {
    "anthropic": {
        "label": "Claude (Anthropic)",
        "base_url": "https://api.anthropic.com",
        "api_kind": "anthropic",
        "api_key": "",
        "api_key_env": "ANTHROPIC_API_KEY",
        "default_model": "claude-opus-5-6",
        "cloud": True,
        "key_url": "https://platform.claude.com/settings/keys",
    },
    "openai": {
        "label": "ChatGPT (OpenAI)",
        "base_url": "https://api.openai.com/v1",
        "api_kind": "openai_responses",
        "api_key": "",
        "api_key_env": "OPENAI_API_KEY",
        "default_model": "gpt-6.2-sol",
        "cloud": True,
        "key_url": "https://platform.openai.com/api-keys",
    },
    "gemini": {
        "label": "Gemini (Google)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "api_kind": "gemini",
        "api_key": "",
        "api_key_env": "GEMINI_API_KEY",
        "default_model": "gemini-helium",
        "cloud": True,
        "key_url": "https://aistudio.google.com/apikey",
    },
    "ollama": {
        "label": "Ollama",
        "base_url": "http://localhost:11434",
        "api_kind": "ollama",
        "api_key": "",
    },
    "lm_studio": {
        "label": "LM Studio",
        "base_url": "http://localhost:1234/v1",
        "api_kind": "openai_compat",
        "api_key": "lm-studio",
    },
    "vllm": {
        "label": "vLLM",
        "base_url": "http://localhost:8000/v1",
        "api_kind": "openai_compat",
        "api_key": "",
    },
    "llama_cpp": {
        "label": "llama.cpp",
        "base_url": "http://localhost:8080/v1",
        "api_kind": "openai_compat",
        "api_key": "",
    },
    "localai": {
        "label": "LocalAI",
        "base_url": "http://localhost:8080/v1",
        "api_kind": "openai_compat",
        "api_key": "",
    },
    "custom_openai": {
        "label": "Custom OpenAI-compatible",
        "base_url": "http://localhost:8000/v1",
        "api_kind": "openai_compat",
        "api_key": "",
    },
}


# ── Suggested cloud models ────────────────────────────────────────────────────

@dataclass(frozen=True)
class ModelInfo:
    """A suggested model. Prices are USD per million tokens, checked 2026-12-31."""

    id: str
    label: str
    tier: str  # recommended | best | balanced | budget
    input_price: float
    output_price: float
    effort: str = ""  # Sent only for models listed here, so unknown models never get a 400.
    refusal_fallback: bool = False

    def estimated_cost(self) -> float:
        """Rough USD cost of one typical invoice, including reasoning tokens."""
        return (5000 * self.input_price + 2500 * self.output_price) / 1_000_000


CLOUD_MODELS: dict[str, tuple[ModelInfo, ...]] = {
    "anthropic": (
        ModelInfo("claude-opus-5-6", "Claude Opus 5.6", "recommended", 4.0, 20.0, "medium", True),
        ModelInfo("claude-sonnet-5-6", "Claude Sonnet 5.6", "balanced", 2.0, 10.0, "medium", True),
        ModelInfo("claude-haiku-5-5", "Claude Haiku 5.5", "budget", 0.10, 0.50, "medium"),
        ModelInfo("claude-fable-5-2", "Claude Fable 5.2", "best", 8.0, 40.0, "high", True),
    ),
    "openai": (
        ModelInfo("gpt-6.2-sol", "GPT-6.2 Sol", "recommended", 2.0, 10.0, "low"),
        ModelInfo("gpt-6-luna", "GPT-6 Luna", "budget", 0.10, 0.50, "medium"),
        ModelInfo("gpt-6.3-astra", "GPT-6.3 Astra", "best", 8.0, 40.0, "low"),
    ),
    "gemini": (
        ModelInfo("gemini-helium", "Gemini Helium", "recommended", 1.50, 7.50, "low"),
        ModelInfo("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite", "budget", 0.30, 2.50, "low"),
        ModelInfo("gemini-4-carbon", "Gemini 4 Carbon", "best", 4.0, 20.0, "low"),
    ),
}

# Provider model lists also contain speech, image, embedding, ... models.
_CLOUD_EXCLUDE = re.compile(
    r"audio|realtime|tts|transcribe|translate|image|embed|moderation|whisper|sora|live|"
    r"search|research|codex|instruct|robotics|omni-|computer-use|customtools|chat-latest"
)
_DATED_SNAPSHOT = re.compile(r"-\d{4}-\d{2}-\d{2}$")


def find_model_info(provider: str, model: str) -> ModelInfo | None:
    return next((info for info in CLOUD_MODELS.get(provider, ()) if info.id == model), None)


def is_cloud_provider(provider: str) -> bool:
    return bool(LLM_PROVIDER_PRESETS.get(provider, {}).get("cloud"))


def sends_data_off_network(llm: dict) -> bool:
    """True when invoice text would leave this computer and the local network."""

    if is_cloud_provider(llm["provider"]):
        return True
    host = (urlsplit(llm["base_url"]).hostname or "").lower()
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".lan", ".internal")):
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return "." in host


# ── Model filtering and recommendation ────────────────────────────────────────

MODEL_RECOMMENDATIONS = [
    (20000, ("gpt-oss:20b",)),  # Fits a 16 GB card only without room for a long invoice.
    (14000, ("qwen3.5:9b", "gemma4:12b", "qwen3:14b", "qwen2.5:14b", "granite4.2:8b", "qwen3:8b", "qwen2.5:7b", "qwen2:7b", "mistral:7b")),
    (10000, ("qwen3.5:9b", "granite4.2:8b", "qwen3:8b", "qwen2.5:7b", "qwen2:7b", "mistral:7b")),
    (6000, ("qwen3.5:4b", "gemma4:e4b", "ministral-3:3b", "granite4.2:3b", "qwen3:4b", "qwen2.5:3b", "qwen2:3b", "mistral:7b")),
    (0, ("qwen3.5:2b", "gemma4:e2b", "qwen3.5:0.8b", "qwen2.5:0.5b", "qwen3:0.6b", "qwen2:0.5b", "ministral-3:3b")),
]

MODEL_EXCLUDE_PATTERNS = ("embed", "embedding", "vl", "vision", "coder")


def _normalise_model_name(name: str) -> str:
    return re.sub(r"\s+", "", str(name or "").lower())


def filter_invoice_text_models(models: list[str]) -> list[str]:
    """Return local models suitable for text-only invoice extraction."""
    return [
        model for model in models
        if not any(pattern in _normalise_model_name(model) for pattern in MODEL_EXCLUDE_PATTERNS)
    ]


def recommend_model(models: list[str], vram_mb) -> str | None:
    """Pick the best installed local text model for the available VRAM."""
    text_models = filter_invoice_text_models(models or [])
    if not text_models:
        return None

    normalised = [(_normalise_model_name(model), model) for model in text_models]
    vram = int(vram_mb or 0)
    for minimum_mb, preferred_patterns in MODEL_RECOMMENDATIONS:
        if vram < minimum_mb:
            continue
        for pattern in preferred_patterns:
            for model_norm, original in normalised:
                if pattern in model_norm:
                    return original
    return text_models[0]


def filter_cloud_models(provider: str, models: list[str]) -> list[str]:
    """Keep text models only, suggestions first."""

    prefix = {"anthropic": r"claude-", "openai": r"(gpt-|o\d)", "gemini": r"gemini-"}.get(provider, "")
    usable = [
        model for model in dict.fromkeys(models)
        if re.match(prefix, model) and not _CLOUD_EXCLUDE.search(model) and not _DATED_SNAPSHOT.search(model)
    ]
    suggested = [info.id for info in CLOUD_MODELS.get(provider, ()) if info.id in usable]
    return suggested + sorted((model for model in usable if model not in suggested), reverse=True)


@dataclass(frozen=True)
class ModelChoices:
    models: list[str]
    recommended: str | None
    hidden: int = 0
    error: str = ""


def fetch_model_choices(config: dict, vram_mb=None) -> ModelChoices:
    """List the models to offer for a provider. Never raises.

    Without a key or connection, cloud providers still offer the suggested models.
    """

    llm = normalise_llm_config(config)
    provider = llm["provider"]
    cloud = is_cloud_provider(provider)
    suggestions = [info.id for info in CLOUD_MODELS.get(provider, ())]
    try:
        available = list_llm_models(llm)
    except Exception as exc:
        return ModelChoices(suggestions, suggestions[0] if suggestions else None, error=str(exc))

    if cloud:
        models = filter_cloud_models(provider, available)
        recommended = next((model for model in suggestions if model in models), None)
    else:
        models = filter_invoice_text_models(available)
        recommended = recommend_model(models, vram_mb)
    return ModelChoices(models, recommended or (models[0] if models else None), len(available) - len(models))


# ── Configuration ─────────────────────────────────────────────────────────────

def _normalise_base_url(base_url: str, api_kind: str, default: str) -> str:
    base = (base_url or "").strip().rstrip("/") or default
    if api_kind in {"openai_compat", "openai_responses"} and not base.endswith("/v1"):
        base += "/v1"
    if api_kind == "anthropic" and base.endswith("/v1"):
        base = base[:-3].rstrip("/")  # The SDK adds /v1 itself.
    return base


def environment_api_key(provider: str, base_url: str) -> str:
    """Read the provider's usual environment variable, for its official URL only."""

    preset = LLM_PROVIDER_PRESETS.get(provider, {})
    if not preset.get("api_key_env") or base_url.rstrip("/") != preset["base_url"]:
        return ""
    return os.environ.get(preset["api_key_env"], "").strip()


def normalise_llm_config(config: dict | None = None, model: str | None = None) -> dict:
    """Return a complete provider config for LLM calls."""
    raw = dict(config or {})
    provider = raw.get("provider") or raw.get("provider_id") or DEFAULT_LLM_PROVIDER
    if provider not in LLM_PROVIDER_PRESETS:
        provider = DEFAULT_LLM_PROVIDER
    preset = LLM_PROVIDER_PRESETS[provider]
    api_kind = preset["api_kind"]
    base_url = _normalise_base_url(raw.get("base_url"), api_kind, preset["base_url"])
    api_key = (
        str(raw.get("api_key") or "").strip()
        or environment_api_key(provider, base_url)
        or preset.get("api_key", "")
    )
    default_model = preset.get("default_model") or DEFAULT_MODEL
    return {
        "provider": provider,
        "label": preset["label"],
        "api_kind": api_kind,
        "base_url": base_url,
        "api_key": api_key,
        "api_key_env": preset.get("api_key_env", ""),
        "model": str(model or raw.get("model") or default_model).strip() or default_model,
    }


def _require_api_key(llm: dict) -> None:
    if not llm["api_key"]:
        raise RuntimeError(
            f"{llm['label']} needs an API key. Enter one in AI settings or set {llm['api_key_env']}."
        )
    if not llm["base_url"].startswith("https://") and sends_data_off_network({**llm, "provider": ""}):
        raise RuntimeError("Refusing to send an API key and invoice text over an unencrypted http:// connection.")


# ── HTTP ──────────────────────────────────────────────────────────────────────

def _error_detail(raw: str) -> str:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return raw.strip()[:1000]
    if isinstance(parsed, list) and parsed:
        parsed = parsed[0]
    if not isinstance(parsed, dict):
        return raw.strip()[:1000]
    error = parsed.get("error") or parsed.get("message") or raw
    if isinstance(error, dict):
        error = error.get("message") or json.dumps(error)
    return str(error)


def _request_json(
    url: str,
    payload: dict | None = None,
    api_key: str = "",
    timeout: float = 30,
    headers: dict | None = None,
    retries: int = 0,
) -> dict:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    all_headers = {"Content-Type": "application/json", **(headers or {})}
    if api_key:
        all_headers["Authorization"] = f"Bearer {api_key}"
    for attempt in range(retries + 1):
        request = urllib.request.Request(
            url, data=data, headers=all_headers, method="GET" if payload is None else "POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = _error_detail(exc.read().decode("utf-8", errors="replace"))
            if exc.code in RETRY_STATUSES and attempt < retries:
                try:
                    delay = float((exc.headers or {}).get("Retry-After") or 2 ** attempt)
                except ValueError:
                    delay = 2 ** attempt
                if delay <= 30:
                    time.sleep(max(0.0, delay))
                    continue
            raise RuntimeError(f"{url} returned HTTP {exc.code} {exc.reason}: {detail}") from exc
    raise AssertionError("unreachable")


def _url(llm: dict, path: str) -> str:
    return urljoin(llm["base_url"] + "/", path)


def _gemini_headers(llm: dict) -> dict:
    return {"x-goog-api-key": llm["api_key"], "Api-Revision": "2026-05-20"}


def _anthropic_client(llm: dict, timeout: float):
    try:
        import anthropic
    except ImportError as exc:
        raise RuntimeError(
            "The 'anthropic' package is not installed. Run: python -m pip install -r requirements.txt"
        ) from exc
    return anthropic.Anthropic(api_key=llm["api_key"], base_url=llm["base_url"], timeout=timeout)


# ── Model listing ─────────────────────────────────────────────────────────────

def list_llm_models(config: dict | None = None) -> list[str]:
    """List every model id the configured server offers, unfiltered."""
    llm = normalise_llm_config(config)
    kind = llm["api_kind"]
    if is_cloud_provider(llm["provider"]):
        _require_api_key(llm)

    if kind == "ollama":
        payload = _request_json(_url(llm, "api/tags"), timeout=LIST_TIMEOUT)
        return [model["name"] for model in payload.get("models", []) if model.get("name")]

    if kind == "anthropic":
        return [model.id for model in _anthropic_client(llm, LIST_TIMEOUT).models.list(limit=100)]

    if kind == "gemini":
        names: list[str] = []
        page = ""
        while True:
            suffix = f"&pageToken={quote(page)}" if page else ""
            payload = _request_json(
                _url(llm, f"models?pageSize=1000{suffix}"), headers=_gemini_headers(llm), timeout=LIST_TIMEOUT
            )
            names += [str(model.get("name") or "").removeprefix("models/") for model in payload.get("models", [])]
            page = payload.get("nextPageToken") or ""
            if not page:
                return [name for name in names if name]

    payload = _request_json(_url(llm, "models"), api_key=llm["api_key"], timeout=LIST_TIMEOUT)
    models = payload.get("data") or payload.get("models") or []
    names = [(m.get("id") or m.get("name")) if isinstance(m, dict) else str(m) for m in models]
    return [name for name in names if name]


# ── Requests ──────────────────────────────────────────────────────────────────

def _truncated(llm: dict) -> RuntimeError:
    return RuntimeError(
        f"{llm['label']} model '{llm['model']}' ran out of output space before the invoice was complete. "
        "Try another model, or split very long invoices."
    )


def _refused(llm: dict, reason: str = "") -> RuntimeError:
    return RuntimeError(
        f"{llm['label']} declined to process this invoice{f' ({reason})' if reason else ''}. Try another model."
    )


def _run_ollama(prompt: str, llm: dict) -> str:
    # Ollama picks GPU offloading itself. It silently drops prompt text that does
    # not fit its context window, so ask for a window that fits this invoice.
    context = max(8192, len(prompt) // 3 + LOCAL_MAX_OUTPUT_TOKENS)
    result = _request_json(
        _url(llm, "api/generate"),
        {
            "model": llm["model"],
            "prompt": prompt,
            "stream": False,
            "think": False,
            "options": {
                "temperature": 0.0,
                "num_predict": LOCAL_MAX_OUTPUT_TOKENS,
                "num_ctx": -(-context // 4096) * 4096,
            },
        },
        timeout=REQUEST_TIMEOUT,
    )
    response = (result.get("response") or "").strip()
    if not response:
        keys = ("model", "done", "done_reason", "total_duration", "load_duration", "prompt_eval_count", "eval_count")
        details = json.dumps({key: result.get(key) for key in keys if key in result}, ensure_ascii=False, indent=2)
        raise RuntimeError(
            f"Ollama model '{llm['model']}' returned no text content.\n\n"
            "This usually means the model is too small, stuck in reasoning mode, or not suitable for JSON extraction.\n"
            "Try qwen3.5:4b, qwen3.5:9b, or ministral-3:3b.\n\n"
            f"Ollama response metadata:\n{details}"
        )
    if result.get("done_reason") == "length":
        raise _truncated(llm)
    return response


def _run_openai_compatible(prompt: str, llm: dict) -> str:
    result = _request_json(
        _url(llm, "chat/completions"),
        {
            "model": llm["model"],
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": LOCAL_MAX_OUTPUT_TOKENS,
            "stream": False,
        },
        api_key=llm["api_key"],
        timeout=REQUEST_TIMEOUT,
    )
    choices = result.get("choices") or []
    if not choices:
        raise RuntimeError(f"{llm['label']} returned no choices.")
    if choices[0].get("finish_reason") == "length":
        raise _truncated(llm)
    return (choices[0].get("message") or {}).get("content") or choices[0].get("text") or ""


def _run_openai_responses(prompt: str, llm: dict, schema: dict | None) -> str:
    payload = {
        "model": llm["model"],
        "input": prompt,
        "max_output_tokens": CLOUD_MAX_OUTPUT_TOKENS,
        "store": False,
    }
    info = find_model_info(llm["provider"], llm["model"])
    if info and info.effort:
        payload["reasoning"] = {"effort": info.effort}
    if schema:
        payload["text"] = {
            "format": {"type": "json_schema", "name": "invoice", "schema": schema, "strict": True}
        }
    result = _request_json(
        _url(llm, "responses"), payload, api_key=llm["api_key"], timeout=REQUEST_TIMEOUT, retries=2
    )

    parts = []
    for item in result.get("output") or []:
        for content in item.get("content") or []:
            if content.get("type") == "refusal":
                raise _refused(llm, str(content.get("refusal") or ""))
            if content.get("type") == "output_text":
                parts.append(content.get("text") or "")
    if result.get("status") == "incomplete":
        reason = (result.get("incomplete_details") or {}).get("reason", "")
        raise _refused(llm, reason) if reason == "content_filter" else _truncated(llm)
    if result.get("status") == "failed":
        raise RuntimeError(f"{llm['label']} failed: {_error_detail(json.dumps(result))}")
    return "".join(parts).strip()


def _run_gemini(prompt: str, llm: dict, schema: dict | None) -> str:
    generation: dict = {"max_output_tokens": CLOUD_MAX_OUTPUT_TOKENS}
    info = find_model_info(llm["provider"], llm["model"])
    if info and info.effort:
        generation["thinking_level"] = info.effort
    payload = {
        "model": llm["model"],
        "input": prompt,
        "store": False,  # Interactions are kept for up to 55 days by default.
        "generation_config": generation,
    }
    if schema:
        payload["response_format"] = {"type": "text", "mime_type": "application/json", "schema": schema}
    result = _request_json(
        _url(llm, "interactions"), payload, headers=_gemini_headers(llm), timeout=REQUEST_TIMEOUT, retries=2
    )

    status = result.get("status")
    if status == "incomplete":
        raise _truncated(llm)
    if status != "completed":
        errors = "; ".join(str(error.get("message") or "") for error in result.get("errors") or [])
        raise RuntimeError(f"{llm['label']} did not complete the request (status: {status}). {errors}".strip())
    return "".join(
        content.get("text") or ""
        for step in result.get("steps") or [] if step.get("type") == "model_output"
        for content in step.get("content") or [] if content.get("type") == "text"
    ).strip()


def _run_anthropic(prompt: str, llm: dict, schema: dict | None) -> str:
    import anthropic

    client = _anthropic_client(llm, REQUEST_TIMEOUT)
    info = find_model_info(llm["provider"], llm["model"])
    output_config: dict = {}
    if info and info.effort:
        output_config["effort"] = info.effort
    if schema:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    request: dict = {
        "model": llm["model"],
        "max_tokens": CLOUD_MAX_OUTPUT_TOKENS,
        "messages": [{"role": "user", "content": prompt}],
    }
    if output_config:
        request["output_config"] = output_config
    if info and info.refusal_fallback:
        # If a safety classifier declines, the API retries on a fallback model.
        request["betas"] = ["server-side-fallback-2026-07-01"]
        request["fallbacks"] = "default"

    try:
        with client.beta.messages.stream(**request) as stream:
            message = stream.get_final_message()
    except anthropic.AuthenticationError as exc:
        raise RuntimeError("The API key was not accepted.") from exc
    except anthropic.NotFoundError as exc:
        raise RuntimeError(f"Model '{llm['model']}' is not available for this API key.") from exc
    except anthropic.RateLimitError as exc:
        raise RuntimeError("Rate limit reached. Wait a moment and try again.") from exc
    except anthropic.APIStatusError as exc:
        raise RuntimeError(f"HTTP {exc.status_code}: {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise RuntimeError("Could not reach the server. Check your internet connection.") from exc

    if message.stop_reason == "refusal":
        raise _refused(llm)
    if message.stop_reason == "max_tokens":
        raise _truncated(llm)
    if message.stop_reason != "end_turn":
        raise RuntimeError(f"{llm['label']} stopped early ({message.stop_reason}). Try again.")
    # With structured outputs the JSON is in the last text block.
    texts = [block.text for block in message.content if block.type == "text"]
    return texts[-1].strip() if schema and texts else "".join(texts).strip()


def supports_schema(llm: dict) -> bool:
    """Providers whose API guarantees JSON that matches a schema.

    Ollama has this too, but small local models then repeat or skip invoice lines.
    """
    return is_cloud_provider(llm["provider"])


def _hint(llm: dict) -> str:
    if llm["api_kind"] == "ollama":
        return (
            "Make sure Ollama is running. If it is, try a text model such as qwen3.5:4b, qwen3.5:9b, "
            "or ministral-3:3b. Vision, embedding, and coder models are not recommended."
        )
    if is_cloud_provider(llm["provider"]):
        return "Check in AI settings that the API key is valid, has credit, and may use the selected model."
    return f"Make sure {llm['label']} is running and serving an OpenAI-compatible API at {llm['base_url']}."


def run_llm(prompt: str, config: dict | None = None, schema: dict | None = None) -> str:
    """Send one prompt to the configured provider and return its text answer."""

    llm = normalise_llm_config(config)
    kind = llm["api_kind"]
    print(f"  Sending to {llm['label']} ({llm['model']}) at {llm['base_url']}...")
    try:
        if is_cloud_provider(llm["provider"]):
            _require_api_key(llm)
            runner = {"anthropic": _run_anthropic, "gemini": _run_gemini}.get(kind, _run_openai_responses)
            response = runner(prompt, llm, schema)
        elif kind == "ollama":
            response = _run_ollama(prompt, llm)
        else:
            response = _run_openai_compatible(prompt, llm)
        if not response:
            raise RuntimeError(f"{llm['label']} returned no text content.")
        return response
    except Exception as exc:
        raise RuntimeError(f"{llm['label']} request failed: {exc}\n\n{_hint(llm)}") from exc
