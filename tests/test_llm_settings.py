import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import app_config
import llm_settings


class LlmSettingsTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = Path(directory.name) / "config.json"
        self.keychain = {}

        def save(provider, url, key):
            self.keychain[(provider, url)] = key
            return self.keychain_works

        self.keychain_works = True
        for target, value in (
            ("app_config.CONFIG_FILE", self.config),
            ("llm_settings.CONFIG_FILE", self.config),
            ("llm_settings.APP_DIR", Path(directory.name)),
            ("llm_settings._session_keys", {}),
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, function in (
            ("save_api_key", save),
            ("load_api_key", lambda provider, url: self.keychain.get((provider, url), "") if self.keychain_works else ""),
        ):
            patcher = patch(f"llm_settings.{name}", function)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_plaintext_key_moves_to_the_keychain(self):
        app_config.save_config({"llm": {"provider": "openai", "base_url": "https://api.openai.com/v1", "api_key": "sk-old", "model": "gpt-4.1"}})

        llm_settings.migrate_plaintext_key()

        self.assertNotIn("sk-old", self.config.read_text())
        loaded = llm_settings.load_llm_settings()
        self.assertEqual((loaded["api_key"], loaded["model"]), ("sk-old", "gpt-4.1"))

    def test_plaintext_key_is_not_lost_without_a_keychain(self):
        self.keychain_works = False
        app_config.save_config({"llm": {"provider": "openai", "api_key": "sk-old"}})

        llm_settings.migrate_plaintext_key()

        self.assertEqual(llm_settings.load_llm_settings()["api_key"], "sk-old")
        self.assertIn("sk-old", self.config.read_text())

    def test_saving_never_writes_the_key_and_remembers_each_provider(self):
        for provider, model in (("anthropic", "claude-haiku-5-5"), ("gemini", "gemini-4-carbon")):
            llm = llm_settings.load_llm_settings(provider, model)
            llm_settings.save_llm_settings({**llm, "api_key": "secret"})

        self.assertNotIn("secret", self.config.read_text())
        self.assertEqual(json.loads(self.config.read_text())["llm"]["provider"], "gemini")
        self.assertEqual(llm_settings.load_llm_settings("anthropic")["model"], "claude-haiku-5-5")

    def test_key_belongs_to_one_address(self):
        llm_settings.store_api_key("openai", "https://api.openai.com/v1", "sk-1")

        self.assertEqual(llm_settings.stored_api_key("openai", "https://api.openai.com"), "sk-1")
        self.assertEqual(llm_settings.stored_api_key("openai", "https://other.example.com/v1"), "")


if __name__ == "__main__":
    unittest.main()
