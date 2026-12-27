"""A corrupt cache-hit entry must fall back to re-encoding and log a warning."""

import json
import os
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from core.tokenfold import engine as engine_mod  # noqa: E402


class FakeMetrics:
    def __init__(self, cached):
        self.cached = cached
        self.recorded = []
        self.puts = []

    def cache_get(self, key):
        return self.cached

    def record(self, report, **kwargs):
        self.recorded.append(report)

    def cache_put(self, key, value, kind):
        self.puts.append((key, value, kind))


class FakeEncoder:
    def __init__(self, out, report):
        self.dict = SimpleNamespace(generations=[])
        self.out = out
        self.report = report
        self.calls = 0

    def encode(self, messages, model, session_id=None, provider=""):
        self.calls += 1
        return self.out, self.report


def make_engine(cached, out, report):
    eng = engine_mod.Engine.__new__(engine_mod.Engine)
    eng.cfg = SimpleNamespace(mode="ON", scope="global")
    eng.encoder = FakeEncoder(out, report)
    eng.metrics = FakeMetrics(cached)
    eng.folder = None
    eng._scoped_encoders = {}
    eng._since_mint = {}
    return eng


class CacheFallbackTest(unittest.TestCase):
    def test_corrupt_cache_entry_falls_back_to_encode_and_warns(self):
        out = [{"role": "user", "content": "fresh"}]
        report = SimpleNamespace(fallback=False)
        eng = make_engine(("{not json", None), out, report)
        messages = [{"role": "user", "content": "hi"}]

        with self.assertLogs(engine_mod.logger, level="WARNING") as logs:
            result, _ = eng.encode(messages, "m", session_id="s1")

        self.assertIs(result, out)
        self.assertEqual(eng.encoder.calls, 1)
        self.assertTrue(any("JSONDecodeError" in line for line in logs.output))

    def test_valid_cache_entry_is_returned_without_encoding(self):
        cached_out = [{"role": "user", "content": "cached"}]
        eng = make_engine((json.dumps(cached_out), None),
                          [{"unused": True}], SimpleNamespace(fallback=False))
        messages = [{"role": "user", "content": "hi"}]

        result, report = eng.encode(messages, "m", session_id="s1")

        self.assertEqual(result, cached_out)
        self.assertEqual(report.session_id, "cache")
        self.assertEqual(eng.encoder.calls, 0)

    def test_corrupt_cache_entry_returns_encoder_report_unchanged(self):
        out = [{"role": "user", "content": "fresh"}]
        report = SimpleNamespace(fallback=False)
        eng = make_engine(("{not json", None), out, report)
        messages = [{"role": "user", "content": "hi"}]

        with self.assertLogs(engine_mod.logger, level="WARNING") as logs:
            result, returned_report = eng.encode(messages, "m", session_id="s1")

        self.assertGreaterEqual(len(logs.output), 1)
        self.assertIs(returned_report, report)
        self.assertIs(result, out)


if __name__ == "__main__":
    unittest.main()
