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


class EngineFailSoftTests(unittest.TestCase):
    def test_decode_failure_returns_input_and_logs_warning(self):
        eng = _bare_engine()
        eng.decoder_for = lambda session_id, scope=None: _RaisingDecoder()
        text = "K1 K2 some encoded body"

        with self.assertLogs(LOGGER_NAME, level="WARNING") as cm:
            result = eng.decode(text, session_id="sess-1")

        self.assertEqual(result, text)
        self.assertEqual(len(cm.records), 1)
        self.assertEqual(cm.records[0].levelname, "WARNING")
        self.assertIn("RuntimeError", cm.output[0])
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

    def test_agent_route_returns_text_without_logging(self):
        eng = _bare_engine()
        eng.cfg = types.SimpleNamespace(route_mode="agent")
        eng.decoder_for = lambda session_id, scope=None: self.fail("decoder must not run in agent mode")
        text = "K1 K2 agent body"

        with self.assertNoLogs(LOGGER_NAME, level="WARNING"):
            result = eng.decode(text, session_id="sess-3")

        self.assertEqual(result, text)


if __name__ == "__main__":
    unittest.main()
