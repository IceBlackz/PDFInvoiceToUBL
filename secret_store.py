"""Store optional API credentials outside the regular settings JSON file."""

from __future__ import annotations

from hashlib import sha256


SERVICE_NAME = "Invoice AI UBL"


def _account(provider: str, base_url: str) -> str:
    identity = f"{provider}:{base_url.rstrip('/').lower()}"
    return f"llm-api-key:{sha256(identity.encode('utf-8')).hexdigest()}"


def load_api_key(provider: str, base_url: str) -> str:
    try:
        import keyring

        return keyring.get_password(SERVICE_NAME, _account(provider, base_url)) or ""
    except Exception:
        return ""


def save_api_key(provider: str, base_url: str, api_key: str) -> bool:
    """Save an API key in the operating-system credential store when available."""

    try:
        import keyring

        account = _account(provider, base_url)
        if api_key:
            keyring.set_password(SERVICE_NAME, account, api_key)
        else:
            try:
                keyring.delete_password(SERVICE_NAME, account)
            except keyring.errors.PasswordDeleteError:
                pass
        return True
    except Exception:
        return False
