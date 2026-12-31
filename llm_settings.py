"""Load and save the chosen AI provider, keeping API keys out of the settings file."""

from __future__ import annotations

from app_config import APP_DIR, CONFIG_FILE, load_config, save_config
from app_paths import load_json, save_json
from llm_providers import LLM_PROVIDER_PRESETS, normalise_llm_config
from secret_store import load_api_key, save_api_key


# Keys that could not be stored securely are kept for this session only.
_session_keys: dict[tuple[str, str], str] = {}


def stored_api_key(provider: str, base_url: str) -> str:
    """The key the user entered for this provider and URL, or an empty string."""
    base_url = normalise_llm_config({"provider": provider, "base_url": base_url})["base_url"]
    return _session_keys.get((provider, base_url)) or load_api_key(provider, base_url)


def store_api_key(provider: str, base_url: str, api_key: str) -> bool:
    """Remember a key. Returns False when it only lasts until the app closes."""
    base_url = normalise_llm_config({"provider": provider, "base_url": base_url})["base_url"]
    api_key = api_key.strip()
    if save_api_key(provider, base_url, api_key):
        _session_keys.pop((provider, base_url), None)
        return True
    _session_keys[(provider, base_url)] = api_key
    return not api_key


def _scrub(path) -> None:
    config = load_json(path, {})
    if isinstance(config, dict) and isinstance(config.get("llm"), dict) and config["llm"].pop("api_key", None) is not None:
        save_json(path, config)


def migrate_plaintext_key() -> None:
    """Older versions wrote the API key to the settings JSON. Move it to the keychain."""
    saved = load_config().get("llm") or {}
    key = str(saved.get("api_key") or "")
    provider = saved.get("provider") or ""
    if key and key != LLM_PROVIDER_PRESETS.get(provider, {}).get("api_key"):
        if not store_api_key(provider, saved.get("base_url") or "", key):
            return  # No keychain here: leave the file alone rather than lose the key.
    for path in (CONFIG_FILE, APP_DIR / ".invoice_ai_config.json"):
        if path.exists():
            try:
                _scrub(path)
            except OSError:
                pass


def load_llm_settings(provider: str | None = None, model: str | None = None) -> dict:
    """Complete config, key included, for the current or the given provider."""
    config = load_config()
    current = dict(config.get("llm") or {})
    if not current.get("model") and config.get("last_model"):
        current["model"] = config["last_model"]
    if provider and provider != current.get("provider"):
        current = {**(config.get("llm_profiles") or {}).get(provider, {}), "provider": provider}
    llm = normalise_llm_config({**current, "api_key": ""}, model)
    key = stored_api_key(llm["provider"], llm["base_url"]) or current.get("api_key")
    return normalise_llm_config({**llm, "api_key": key}) if key else llm


def save_llm_settings(llm: dict) -> None:
    """Save provider, URL and model, and remember them per provider. Never saves the key."""
    public = {key: llm[key] for key in ("provider", "base_url", "model")}
    profiles = dict(load_config().get("llm_profiles") or {})
    profiles[llm["provider"]] = {"base_url": llm["base_url"], "model": llm["model"]}
    save_config({"llm": public, "llm_profiles": profiles})
