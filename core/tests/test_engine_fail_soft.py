"""Fail-soft fallbacks in tokenfold.engine must log a WARNING and keep returning."""

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# isolate all persistence into a temp TOKENFOLD_HOME before imports
_tmp = tempfile.mkdtemp(prefix="tokenfold-test-")
os.environ["TOKENFOLD_HOME"] = _tmp

from tokenfold import engine as engine_mod  # noqa: E402
from tokenfold.engine import Engine  # noqa: E402

LOGGER_NAME = "tokenfold.engine"


def _bare_engine():
    """Engine without __init__, so no config, dictionary or metrics load from disk."""
    eng = Engine.__new__(Engine)
    eng.cfg = types.SimpleNamespace(route_mode="compact")
    return eng


class _RaisingDecoder:
    def decode(self, text):
        raise RuntimeError("boom from stub decoder")


class _FakeSession:
    def __init__(self, session_id):
        self.session_id = session_id
        self.originals = {"0123456789abcdef": "original phrase"}
        self.pending_expansions = []

    def save(self):
        raise ValueError("disk full (fake)")


def _encode_engine(mode="OFF", scope="default"):
    """Engine with stub encoder and metrics, so encode() touches no disk, model or cache."""
    eng = Engine.__new__(Engine)
    eng.cfg = types.SimpleNamespace(mode=mode, scope=scope, seed_dictionary=False,
                                    route_mode="compact")
    eng.folder = None
    eng.metrics = mock.MagicMock()
    eng._scoped_encoders = {}
    eng._since_mint = {}
    enc = mock.MagicMock()
    enc.dict.generations = []
    enc.encode.return_value = ({"out": 1},
                               types.SimpleNamespace(fallback=False, session_id="fresh"))
    eng.encoder = enc
    return eng, enc


class EngineFailSoftTests(unittest.TestCase):
    def test_decode_failure_returns_input_and_logs_warning(self):
        eng = _bare_engine()
        eng.decoder_for = lambda session_id, scope=None: _RaisingDecoder()
        text = "K1 K2 some encoded body"

        with self.assertLogs(LOGGER_NAME, level="WARNING") as cm:
            result = eng.decode(text, session_id="sess-1")

        self.assertEqual(result, text)
        decode_warnings = [o for o in cm.output if "decode failed" in o]
        self.assertEqual(len(decode_warnings), 1)
        self.assertIn("RuntimeError", decode_warnings[0])
        # the input text itself must not be written to the log
        self.assertNotIn("K1 K2 some encoded body", cm.output[0])

    def test_expansion_save_failure_returns_empty_and_logs_warning(self):
        eng = _bare_engine()
        response = "please expand [code: 0123456789abcdef] now"

        with mock.patch("tokenfold.core.session.Session", _FakeSession), \
                self.assertLogs(LOGGER_NAME, level="WARNING") as cm:
            result = eng.expansion_requests(response, session_id="sess-2")

        self.assertEqual(result, [])
        self.assertEqual(len(cm.records), 1)
        self.assertEqual(cm.records[0].levelname, "WARNING")
        self.assertIn("ValueError", cm.output[0])

    def test_cache_hit_with_corrupt_entry_warns_and_reencodes(self):
        eng, enc = _encode_engine(mode="ON")
        eng.metrics.cache_get.return_value = ("{not valid json", None)
        messages = [{"role": "user", "content": "hello"}]

        with self.assertLogs(LOGGER_NAME, level="WARNING") as cm:
            out, report = eng.encode(messages, "m")

        self.assertEqual(out, {"out": 1})
        self.assertEqual(report.session_id, "fresh")
        enc.encode.assert_called_once()
        self.assertEqual(len(cm.records), 1)
        self.assertIn("JSONDecodeError", cm.output[0])
        self.assertIn("re-encoding", cm.output[0])
        eng.metrics.cache_put.assert_called_once()

    def test_record_output_metrics_failure_is_logged_not_raised(self):
        eng, _enc = _encode_engine()
        eng.metrics.record.side_effect = RuntimeError("metrics store down")
        fake_prof = types.SimpleNamespace(name="fake", exact=True, count=lambda s: len(s))

        with mock.patch("tokenfold.tokenizers.registry.profile_for", return_value=fake_prof), \
                self.assertLogs(LOGGER_NAME, level="ERROR") as cm:
            result = eng.record_output("some-model", "generated", "decoded text")

        self.assertIsNone(result)
        self.assertEqual(len(cm.records), 1)
        self.assertIn("RuntimeError", cm.output[0])

    def test_mint_failure_is_logged_and_encode_still_returns(self):
        eng, enc = _encode_engine()
        enc.dict.mint.side_effect = RuntimeError("mint boom")
        eng._since_mint["default"] = 24  # next encode is the 25th: mint is attempted

        with self.assertLogs(LOGGER_NAME, level="ERROR") as cm:
            out, report = eng.encode([{"role": "user", "content": "hi"}], "m")

        self.assertEqual(out, {"out": 1})
        self.assertEqual(report.session_id, "fresh")
        enc.dict.mint.assert_called_once()
        self.assertEqual(eng._since_mint["default"], 0)
        self.assertIn("RuntimeError", cm.output[0])
        self.assertIn("mint() failed", cm.output[0])


if __name__ == "__main__":
    unittest.main()
