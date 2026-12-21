import os
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class SyncTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with patch.dict(os.environ, HOME=tmp.name):
            self.sync = runpy.run_path(str(Path(__file__).with_name("np-codex")))
        self.root = self.sync["PUBLIC"] / "agent-config"
        self.source = self.root / "skills/demo/SKILL.md"
        self.source.parent.mkdir(parents=True)
        self.source.write_text("demo")
        (self.root / "AGENTS.md").write_text("test")
        self.skill = self.sync["SKILLS"] / "demo/SKILL.md"
        self.links = self.sync["links"]

    def test_offline_timer(self):
        folder = self.root / "systemd/user"
        folder.mkdir(parents=True)
        timer = folder / "np-codex.timer"
        timer.touch()
        link = folder / "timers.target.wants/np-codex.timer"
        schedule = self.sync["offline_timer"]
        schedule(folder, True)
        schedule(folder, True)
        self.assertTrue(link.samefile(timer))
        schedule(folder, False)
        self.assertFalse(link.is_symlink())

    def test_collision(self):
        self.skill.parent.mkdir(parents=True)
        self.skill.write_text("local")
        with self.assertRaises(RuntimeError):
            self.links()
        self.assertFalse(self.sync["AGENTS"].exists())
        self.assertEqual(self.skill.read_text(), "local")

    def test_idempotent_disable(self):
        self.links()
        self.links()
        extra = self.skill.with_name("local.md")
        extra.write_text("keep")
        self.assertEqual(self.skill.read_text(), "demo")
        self.links(remove=True)
        self.assertFalse(self.skill.is_symlink())
        self.assertEqual(extra.read_text(), "keep")

    def test_reject_external_note(self):
        for name in ["../a.md", ".env", "/tmp/a.md", "keys.txt"]:
            with self.assertRaises(RuntimeError):
                self.sync["save"](name)

    def test_reject_symlink(self):
        self.source.with_name("secret").symlink_to("/etc/passwd")
        with self.assertRaises(RuntimeError):
            self.links()


if __name__ == "__main__":
    unittest.main()
