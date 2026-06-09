"""Show GPU VRAM and configured LLM server model recommendation."""

from __future__ import annotations

from app_config import load_config
from extractor import DEFAULT_MODEL, detect_gpu, list_llm_models, normalise_llm_config, recommend_model


def main() -> int:
    gpu = detect_gpu()
    llm = normalise_llm_config(load_config().get("llm", {}))
    try:
        models = list_llm_models(llm)
    except Exception:
        models = []
    recommended = recommend_model(models, gpu.get("vram_mb")) if models else DEFAULT_MODEL

    if gpu["has_gpu"]:
        print(f"GPU: {gpu['gpu_name']}")
        print(f"Vendor: {gpu['vendor']}")
        print(f"VRAM: {gpu['vram']}")
        print(f"VRAM source: {gpu.get('vram_source') or 'unknown'}")
    else:
        print("GPU: not detected")

    print(f"LLM server: {llm['label']} ({llm['base_url']})")
    if models:
        print(f"Models: {', '.join(models)}")
    else:
        print("Models: none found or server is not running")
    print(f"Suggested model: {recommended or 'install qwen2.5:7b or ministral-3:3b'}")

    if gpu.get("vram_mb", 0) >= 10000 and not recommended:
        print("Tip: install a text model for invoice extraction, e.g. `ollama pull qwen2.5:7b`.")
    elif gpu.get("vram_mb", 0) >= 10000 and not any("7b" in model.lower() or "9b" in model.lower() for model in models):
        print("Tip: this GPU should comfortably try a 7B text model, e.g. `ollama pull qwen2.5:7b`.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
