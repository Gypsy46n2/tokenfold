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


def _working_tiktoken():
    """Stub encoder: one token per character, no real encoding file."""
    fake = types.ModuleType("tiktoken")

    class _Encoding:
        def encode(self, text, disallowed_special=()):
            return list(text)

    fake.get_encoding = lambda name: _Encoding()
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

    def test_fallback_failure_logs_warning_and_still_raises(self):
        # An unmatched model id takes the fallback branch (o200k via tiktoken).
        with mock.patch.dict(sys.modules, {"tiktoken": _broken_tiktoken()}):
            with self.assertLogs(registry.logger, level="WARNING") as cm:
                with self.assertRaises(RuntimeError):
                    registry.profile_for("unknown-model-xyz")
        self.assertEqual(len(cm.records), 1)
        record = cm.records[0]
        self.assertEqual(record.levelname, "WARNING")
        self.assertIn("unknown-model-xyz", record.getMessage())
        self.assertIn("boom: no encoding o200k_base", record.getMessage())

    def test_failure_record_is_warning_level_with_traceback(self):
        with mock.patch.dict(sys.modules, {"tiktoken": _broken_tiktoken()}):
            with self.assertLogs(registry.logger, level="WARNING") as cm:
                with self.assertRaises(RuntimeError):
                    registry.profile_for("gpt-4o-mini")
        self.assertEqual(len(cm.records), 1)
        record = cm.records[0]
        self.assertEqual(record.levelname, "WARNING")
        self.assertIsNotNone(record.exc_info)
        self.assertIs(record.exc_info[0], RuntimeError)

    def test_successful_load_logs_nothing(self):
        with mock.patch.dict(sys.modules, {"tiktoken": _working_tiktoken()}):
            with mock.patch.object(registry.logger, "warning") as warn, \
                    mock.patch.object(registry.logger, "error") as err:
                profile = registry.profile_for("gpt-4o-mini")
                self.assertEqual(profile.name, "o200k")
                self.assertEqual(profile.count("abc"), 3)
        warn.assert_not_called()
        err.assert_not_called()


if __name__ == "__main__":
    unittest.main()
