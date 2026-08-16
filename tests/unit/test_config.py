import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from stepbrief.config import load_environment


class EnvironmentSettingsTests(unittest.TestCase):
    def test_user_locale_comes_only_from_dotenv_and_is_normalized(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env").write_text(
                "STEPBRIEF_USER_LOCALE=ch_tw\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True), patch(
                "stepbrief.config.Path.cwd",
                return_value=root,
            ):
                settings = load_environment(
                    {"STEPBRIEF_WORKSPACE": str(root)}
                )

        self.assertEqual(settings.user_locale, "zh-TW")

    def test_missing_user_locale_uses_explicit_english_fallback(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict(os.environ, {}, clear=True), patch(
                "stepbrief.config.Path.cwd",
                return_value=root,
            ):
                settings = load_environment(
                    {"STEPBRIEF_WORKSPACE": str(root)}
                )

        self.assertEqual(settings.user_locale, "en-US")


if __name__ == "__main__":
    unittest.main()
