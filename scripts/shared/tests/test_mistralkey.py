import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mistralkey  # noqa: E402


class MistralKeyTests(unittest.TestCase):
    def fake_keyring(self, value=None, error=None):
        get = Mock(return_value=value, side_effect=error)
        return patch.dict(sys.modules, {"keyring": SimpleNamespace(get_password=get)}), get

    def test_env_wins_over_keyring(self):
        ctx, get = self.fake_keyring("from-keyring")
        with ctx, patch.dict(os.environ, {"MISTRAL_API_KEY": " from-env "}):
            self.assertEqual(mistralkey.get_key(), "from-env")
        get.assert_not_called()

    def test_keyring_fallback(self):
        ctx, get = self.fake_keyring("from-keyring\n")
        with ctx, patch.dict(os.environ, {"MISTRAL_API_KEY": ""}):
            self.assertEqual(mistralkey.get_key(), "from-keyring")
        get.assert_called_once_with("mistral", "api_key")

    def test_missing_everywhere(self):
        for ctx, _ in (self.fake_keyring(None), self.fake_keyring(error=RuntimeError("no backend"))):
            with ctx, patch.dict(os.environ, {"MISTRAL_API_KEY": ""}):
                with self.assertRaises(ValueError) as err:
                    mistralkey.get_key()
                self.assertIn("keyring set mistral api_key", str(err.exception))

    def test_no_keyring_package(self):
        with patch.dict(sys.modules, {"keyring": None}), patch.dict(os.environ, {"MISTRAL_API_KEY": ""}):
            self.assertEqual(mistralkey.keyring_lookup(), "")


if __name__ == "__main__":
    unittest.main()
