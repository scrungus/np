import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import personal
import state


class BrowserSkill(unittest.TestCase):
    def test_install_preserves_local_skill(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            personal.install_browser_skill(base)
            dest = base / "codex/skills/obscura"
            self.assertTrue((dest / "scripts/obscura.py").is_file())
            self.assertTrue((dest / "agents/openai.yaml").is_file())
            (dest / "SKILL.md").write_text("local changes")
            personal.install_browser_skill(base)
            self.assertEqual((dest / "SKILL.md").read_text(), "local changes")


class Personal(unittest.TestCase):
    def test_private_pairing(self):
        m = {
            "from": {"id": 123, "is_bot": False},
            "chat": {"type": "private", "id": 123},
            "text": "/start ticket",
        }
        self.assertEqual(personal.sender(m, "ticket"), 123)
        for change in [
            {"from": {"id": 1, "is_bot": False}},
            {"chat": {"type": "group", "id": 123}},
            {"forward_origin": {}},
            {"text": "/start stale"},
        ]:
            self.assertIsNone(personal.sender(m | change, "ticket"))

        def api(method, **kwargs):
            return {
                "getMe": {"username": "bot"},
                "getWebhookInfo": {"url": ""},
                "getUpdates": [{"message": m, "update_id": 7}],
            }[method]

        with patch("personal.secrets.token_urlsafe", return_value="ticket"), patch(
            "builtins.input", return_value="yes"
        ), patch("builtins.print"):
            self.assertEqual(personal.pair(api), (123, 8))

    def test_private_notes(self):
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(
            state, LOCAL=True, PROFILE=Path(tmp).resolve(), DB=Path(tmp) / "db"
        ), patch("state.subprocess.run", side_effect=AssertionError):
            db = state.database()
            db.execute(
                "INSERT INTO jobs(id,kind,body,due) VALUES('1','remember','example',0)"
            )
            state.publish(db)
            self.assertEqual((state.PROFILE / "MEMORY.md").read_text(), "- example\n")
            self.assertEqual(
                db.execute("SELECT status FROM jobs").fetchone()[0], "done"
            )
            db.close()
