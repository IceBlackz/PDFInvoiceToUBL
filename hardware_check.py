"""Show GPU VRAM and configured LLM server model recommendation."""

from __future__ import annotations

from extractor import detect_gpu
from llm_providers import fetch_model_choices, is_cloud_provider
from llm_settings import load_llm_settings


def main() -> int:
    gpu = detect_gpu()
    llm = load_llm_settings()
    choices = fetch_model_choices(llm, gpu.get("vram_mb"))

    if gpu["has_gpu"]:
        print(f"GPU: {gpu['gpu_name']}")
        print(f"Vendor: {gpu['vendor']}")
        print(f"VRAM: {gpu['vram']}")
        print(f"VRAM source: {gpu.get('vram_source') or 'unknown'}")
    else:
        print("GPU: not detected")

    print(f"AI provider: {llm['label']} ({llm['base_url']})")
    if choices.error:
        print(f"Could not list models: {choices.error}")
    if choices.models:
        print(f"Models: {', '.join(choices.models)}")
    if choices.recommended:
        print(f"Suggested model: {choices.recommended}")
    elif not is_cloud_provider(llm["provider"]):
        suggestion = "qwen3.5:9b" if (gpu.get("vram_mb") or 0) >= 10000 else "qwen3.5:4b"
        print(f"Suggested model: none installed. Try: ollama pull {suggestion}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
