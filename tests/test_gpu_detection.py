import json
import unittest

from extractor import _parse_windows_gpu_registry_json
from llm_providers import filter_invoice_text_models, recommend_model


class GpuDetectionTest(unittest.TestCase):
    def test_registry_parser_prefers_64_bit_vram(self):
        payload = [{
            "Name": "AMD Radeon RX 9070 XT\u0000\u0000\ufffd",
            "QwMemorySize": 17095983104,
            "MemorySize": 4293918720,
            "MatchingDeviceId": "PCI\\VEN_1002&DEV_7550",
        }]

        gpus = _parse_windows_gpu_registry_json(json.dumps(payload))

        self.assertEqual(gpus[0]["gpu_name"], "AMD Radeon RX 9070 XT")
        self.assertEqual(gpus[0]["vendor"], "amd")
        self.assertEqual(gpus[0]["vram_mb"], 16304)
        self.assertEqual(gpus[0]["vram_source"], "registry.qwMemorySize")

    def test_registry_parser_falls_back_to_memory_size(self):
        payload = [{
            "Name": "Generic GPU",
            "QwMemorySize": None,
            "MemorySize": 2147483648,
            "MatchingDeviceId": "",
        }]

        gpus = _parse_windows_gpu_registry_json(json.dumps(payload))

        self.assertEqual(gpus[0]["vram_mb"], 2048)
        self.assertEqual(gpus[0]["vram_source"], "registry.MemorySize")

    def test_recommends_larger_installed_model_for_16gb(self):
        model = recommend_model(
            ["nomic-embed-text:v1.5", "qwen3-vl:8b", "ministral-3:3b", "qwen2.5:7b"],
            16304,
        )

        self.assertEqual(model, "qwen2.5:7b")

    def test_recommends_qwen35_when_installed(self):
        model = recommend_model(
            ["nomic-embed-text-v2-moe:latest", "qwen3-vl:8b", "qwen3.5:9b"],
            16304,
        )

        self.assertEqual(model, "qwen3.5:9b")

    def test_recommends_small_model_for_low_vram(self):
        model = recommend_model(
            ["qwen2.5:0.5b", "ministral-3:3b", "qwen2.5:7b"],
            4095,
        )

        self.assertEqual(model, "qwen2.5:0.5b")

    def test_prefers_larger_model_over_tiny_one_when_memory_allows(self):
        model = recommend_model(["gpt-oss:20b", "qwen3.5:4b", "qwen3.5:0.8b", "qwen3:0.6b"], 16304)

        self.assertEqual(model, "qwen3.5:4b")

    def test_ignores_non_text_models(self):
        model = recommend_model(
            ["nomic-embed-text:v1.5", "qwen3-vl:8b", "qwen2.5-coder:14b"],
            16304,
        )

        self.assertIsNone(model)

    def test_filters_non_text_models_for_ui(self):
        models = filter_invoice_text_models([
            "nomic-embed-text:v1.5",
            "qwen3-vl:8b",
            "qwen2.5-coder:14b",
            "qwen2.5:7b",
        ])

        self.assertEqual(models, ["qwen2.5:7b"])


if __name__ == "__main__":
    unittest.main()
