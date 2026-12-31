import unittest
from hashlib import sha256
from tempfile import TemporaryDirectory
from unittest.mock import patch

from updater import (
    ReleaseAsset,
    UpdateError,
    checksum_for_asset,
    check_for_update,
    download_asset,
    is_newer_version,
    select_platform_asset,
    version_key,
)


class UpdaterVersionTests(unittest.TestCase):
    def test_version_key_accepts_v_prefix(self):
        self.assertEqual(version_key("v1.2.3"), version_key("1.2.3"))

    def test_stable_release_sorts_after_prerelease(self):
        self.assertTrue(is_newer_version("1.0.0", "1.0.0-rc1"))

    def test_lower_or_equal_versions_are_not_newer(self):
        self.assertFalse(is_newer_version("0.9.0", "0.9.0"))
        self.assertFalse(is_newer_version("0.8.9", "0.9.0"))


class UpdaterAssetTests(unittest.TestCase):
    def test_checksum_manifest_finds_matching_asset(self):
        digest = "a" * 64
        manifest = f"{digest}  InvoiceAI-1.0.0-windows-x64-setup.exe\n"

        self.assertEqual(
            checksum_for_asset(manifest, "InvoiceAI-1.0.0-windows-x64-setup.exe"),
            digest,
        )

    def test_selects_windows_installer(self):
        asset = select_platform_asset(
            [
                ReleaseAsset("invoice-ai-ubl_1.0.0_amd64.deb", "https://example.invalid/app.deb"),
                ReleaseAsset("InvoiceAI-1.0.0-windows-x64-setup.exe", "https://example.invalid/app.exe"),
            ],
            system="Windows",
        )
        self.assertIsNotNone(asset)
        self.assertTrue(asset.name.endswith(".exe"))

    def test_selects_debian_package(self):
        asset = select_platform_asset(
            [
                ReleaseAsset("InvoiceAI-1.0.0-windows-x64-setup.exe", "https://example.invalid/app.exe"),
                ReleaseAsset("invoice-ai-ubl_1.0.0_amd64.deb", "https://example.invalid/app.deb"),
            ],
            system="Linux",
        )
        self.assertIsNotNone(asset)
        self.assertTrue(asset.name.endswith(".deb"))

    @patch("updater.platform.system", return_value="Windows")
    @patch("updater.fetch_text")
    @patch("updater.fetch_json")
    def test_check_for_update_uses_verified_release_asset(self, fetch_json, fetch_text, _system):
        digest = "b" * 64
        fetch_text.return_value = f"{digest}  InvoiceAI-1.0.0-windows-x64-setup.exe\n"
        fetch_json.return_value = {
            "tag_name": "v1.0.0",
            "name": "Version 1.0.0",
            "html_url": "https://github.com/example/repo/releases/tag/v1.0.0",
            "body": "Release notes",
            "assets": [
                {
                    "name": "InvoiceAI-1.0.0-windows-x64-setup.exe",
                    "browser_download_url": "https://example.invalid/app.exe",
                    "size": 123,
                },
                {
                    "name": "SHA256SUMS.txt",
                    "browser_download_url": "https://example.invalid/SHA256SUMS.txt",
                },
            ],
        }
        update = check_for_update("0.9.0", repo="example/repo")
        self.assertIsNotNone(update)
        self.assertEqual(update.version, "1.0.0")
        self.assertIsNotNone(update.asset)
        self.assertEqual(update.asset.sha256, digest)

    def test_download_rejects_unverified_asset(self):
        asset = ReleaseAsset("InvoiceAI.exe", "https://example.invalid/app.exe")
        with self.assertRaises(UpdateError):
            download_asset(asset)

    @patch("updater.urlopen")
    def test_download_verifies_asset_checksum(self, urlopen):
        payload = b"verified installer"
        response = urlopen.return_value.__enter__.return_value
        response.read.side_effect = [payload, b""]
        asset = ReleaseAsset(
            "InvoiceAI.exe",
            "https://example.invalid/app.exe",
            sha256=sha256(payload).hexdigest(),
        )
        with TemporaryDirectory() as directory:
            target = download_asset(asset, directory)
            self.assertEqual(target.read_bytes(), payload)


if __name__ == "__main__":
    unittest.main()
