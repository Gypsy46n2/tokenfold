"""decode() must warn (and still return the input) for an uninitialized session or unknown scope."""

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
from tokenfold.paths import sessions_dir  # noqa: E402


class _PassThroughDecoder:
    def decode(self, text):
        return text


def _engine(scope="default"):
    """Engine without __init__, so no config, dictionary or metrics load from disk."""
    eng = Engine.__new__(Engine)
    eng.cfg = types.SimpleNamespace(route_mode="compact", scope=scope)
    eng._scoped_encoders = {}
    eng.decoder_for = lambda session_id, scope=None: _PassThroughDecoder()
    return eng


class DecodeFallbackWarningTests(unittest.TestCase):
    def test_uninitialized_session_warns_and_returns_input(self):
        eng = _engine()
        text = "K1 some encoded body"
        with mock.patch.object(engine_mod, "logger") as log:
            result = eng.decode(text, session_id="never-initialized-sess")

        self.assertEqual(result, text)
        self.assertEqual(log.warning.call_count, 1)
        args = log.warning.call_args[0]
        self.assertIn("uninitialized session", args[0])
        self.assertIn("never-initialized-sess", args)
        # the decoded text itself must not be logged
        self.assertNotIn(text, args)

    def test_unknown_scope_warns_and_returns_input(self):
        eng = _engine(scope="default")
        text = "K1 some encoded body"
        with mock.patch.object(engine_mod, "logger") as log:
            result = eng.decode(text, session_id="", scope="no-such-scope-xyz")

        self.assertEqual(result, text)
        self.assertEqual(log.warning.call_count, 1)
        args = log.warning.call_args[0]
        self.assertIn("no encoder for scope", args[0])
        self.assertIn("no-such-scope-xyz", args)

    def test_valid_session_and_scope_emit_no_warning(self):
        sessions_dir().mkdir(parents=True, exist_ok=True)
        (sessions_dir() / "initialized-sess.json").write_text("{}", encoding="utf-8")
        eng = _engine(scope="default")
        text = "K1 some encoded body"
        with mock.patch.object(engine_mod, "logger") as log:
            result = eng.decode(text, session_id="initialized-sess", scope="default")

        self.assertEqual(result, text)
        log.warning.assert_not_called()


if __name__ == "__main__":
    unittest.main()
