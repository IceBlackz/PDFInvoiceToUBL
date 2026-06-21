"""GitHub Releases updater helpers for Invoice AI."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json
import platform
import re
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_RELEASE_REPO = "IceBlackz/PDFInvoiceToUBL"
GITHUB_API = "https://api.github.com"
USER_AGENT = "InvoiceAI-Updater"


class UpdateError(RuntimeError):
    """Raised when the updater cannot query or download release data."""


@dataclass(frozen=True)
class ReleaseAsset:
    name: str
    download_url: str
    size: int = 0


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    title: str
    release_url: str
    notes: str
    asset: ReleaseAsset | None


def normalise_version(version: str) -> str:
    return str(version or "").strip().lstrip("vV")


def version_key(version: str) -> tuple:
    """Return a conservative sortable key for common semver tags."""

    text = normalise_version(version)
    main, sep, suffix = text.partition("-")
    parts = []
    for raw in main.split("."):
        match = re.match(r"(\d+)", raw)
        parts.append(int(match.group(1)) if match else 0)
    while len(parts) < 3:
        parts.append(0)
    # Stable releases sort after prereleases with the same numeric version.
    return (*parts[:3], 1 if not sep else 0, suffix)


def is_newer_version(latest: str, current: str) -> bool:
    return version_key(latest) > version_key(current)


def platform_asset_keywords(system: str | None = None) -> tuple[str, ...]:
    os_name = (system or platform.system()).lower()
    if os_name == "windows":
        return (".exe", ".msi")
    if os_name == "linux":
        return (".deb",)
    return ()


def select_platform_asset(assets: list[ReleaseAsset], system: str | None = None) -> ReleaseAsset | None:
    keywords = platform_asset_keywords(system)
    if not keywords:
        return None

    def score(asset: ReleaseAsset) -> tuple[int, int, str]:
        name = asset.name.lower()
        suffix_score = next((len(keywords) - i for i, suffix in enumerate(keywords) if name.endswith(suffix)), 0)
        arch_score = 1 if any(token in name for token in ("x64", "amd64", "x86_64")) else 0
        setup_score = 1 if any(token in name for token in ("setup", "installer", "invoiceai", "invoice-ai")) else 0
        return suffix_score, arch_score + setup_score, name

    candidates = [asset for asset in assets if any(asset.name.lower().endswith(suffix) for suffix in keywords)]
    if not candidates:
        return None
    return sorted(candidates, key=score, reverse=True)[0]


def github_latest_release_url(repo: str) -> str:
    return f"{GITHUB_API}/repos/{repo}/releases/latest"


def fetch_json(url: str, timeout: float = 8.0) -> dict:
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise UpdateError(f"Could not check for updates: {exc}") from exc


def check_for_update(current_version: str, repo: str = DEFAULT_RELEASE_REPO, timeout: float = 8.0) -> UpdateInfo | None:
    """Return update information when the latest GitHub Release is newer."""

    release = fetch_json(github_latest_release_url(repo), timeout=timeout)
    latest = normalise_version(release.get("tag_name") or release.get("name") or "")
    if not latest or not is_newer_version(latest, current_version):
        return None

    assets = [
        ReleaseAsset(
            name=str(asset.get("name") or ""),
            download_url=str(asset.get("browser_download_url") or ""),
            size=int(asset.get("size") or 0),
        )
        for asset in release.get("assets", [])
        if asset.get("browser_download_url")
    ]
    return UpdateInfo(
        version=latest,
        title=str(release.get("name") or f"Version {latest}"),
        release_url=str(release.get("html_url") or f"https://github.com/{repo}/releases/latest"),
        notes=str(release.get("body") or ""),
        asset=select_platform_asset(assets),
    )


def download_asset(asset: ReleaseAsset, destination_dir: Path | None = None, timeout: float = 45.0) -> Path:
    """Download a release asset and return the local installer path."""

    target_dir = Path(destination_dir or tempfile.gettempdir())
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", asset.name).strip() or "InvoiceAI-update"
    target = target_dir / safe_name
    request = Request(asset.download_url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=timeout) as response:
            target.write_bytes(response.read())
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise UpdateError(f"Could not download update: {exc}") from exc
    return target
