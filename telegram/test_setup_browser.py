import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import setup_browser as installer


class BrowserSetup(unittest.TestCase):
    def test_from_homelab_stops_before_ssh(self):
        with patch.object(
            Path, "home", return_value=Path("/home/kanidm/example")
        ), patch.object(installer.subprocess, "run") as run:
            with self.assertRaisesRegex(SystemExit, "return to your laptop"):
                installer.setup("example")
            run.assert_not_called()

    def test_fresh_session_only(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            calls = []

            def fake(args, **kwargs):
                calls.append(args)
                if args[0] == "fake-cli":
                    self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
                    tmp = Path(kwargs["env"]["CODEX_HOME"])
                    self.assertEqual(tmp.parent, home)
                    (tmp / "auth.json").write_bytes(b"fixture")
                if "stdin" in kwargs:
                    self.assertEqual(kwargs["stdin"].read(), b"fixture")
                    self.assertNotIn("fixture", str(args))
                return subprocess.CompletedProcess(args, int("test -s" in args[-1]))

            with patch.object(Path, "home", return_value=home), patch.object(
                installer.shutil, "which", return_value="fake-cli"
            ), patch("builtins.input", return_value="yes"), patch(
                "builtins.print"
            ), patch.object(
                installer.subprocess, "run", side_effect=fake
            ):
                installer.setup("example")
            self.assertFalse(list(home.iterdir()))
            self.assertIn("example@100.66.242.14", calls[-1])
            self.assertEqual(len(calls), 5)

    def test_refuse_replace(self):
        with tempfile.TemporaryDirectory() as directory:
            auth = Path(directory) / ".local/share/telegram-codex/codex/auth.json"
            auth.parent.mkdir(parents=True)
            auth.write_text("existing")
            result = subprocess.run(
                ["sh", "-c", installer.SAVE],
                input=b"fixture",
                cwd=directory,
                capture_output=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(auth.read_text(), "existing")
