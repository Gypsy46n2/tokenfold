"""Tokenizer load failures must be logged (and still propagate)."""

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tokenfold.tokenizers import registry  # noqa: E402


def _clear_caches():
    registry.profile_for.cache_clear()
    registry._tiktoken_counter.cache_clear()
    registry._hf_counter.cache_clear()


def _broken_tiktoken():
    fake = types.ModuleType("tiktoken")

    def get_encoding(name):
        raise RuntimeError("boom: no encoding " + name)

    fake.get_encoding = get_encoding
    return fake


def _broken_tokenizers():
    fake = types.ModuleType("tokenizers")

    class Tokenizer:
        @staticmethod
        def from_file(path):
            raise RuntimeError("boom: cannot read " + path)

    fake.Tokenizer = Tokenizer
    return fake


class RegistryLoadFailureLogging(unittest.TestCase):
    def setUp(self):
        _clear_caches()

    def tearDown(self):
        _clear_caches()

    def test_tiktoken_failure_logs_warning_with_model_and_error(self):
        with mock.patch.dict(sys.modules, {"tiktoken": _broken_tiktoken()}):
            with self.assertLogs(registry.logger, level="WARNING") as cm:
                with self.assertRaises(RuntimeError):
                    registry.profile_for("gpt-4o-mini")
        joined = "\n".join(cm.output)
        self.assertIn("gpt-4o-mini", joined)
        self.assertIn("boom: no encoding o200k_base", joined)

    def test_hf_failure_logs_warning_with_model_and_error(self):
        with mock.patch.dict(sys.modules, {"tokenizers": _broken_tokenizers()}):
            with self.assertLogs(registry.logger, level="WARNING") as cm:
                with self.assertRaises(RuntimeError):
                    registry.profile_for("qwen2.5:0.5b")
        joined = "\n".join(cm.output)
        self.assertIn("qwen2.5:0.5b", joined)
        self.assertIn("boom: cannot read", joined)


if __name__ == "__main__":
    unittest.main()
