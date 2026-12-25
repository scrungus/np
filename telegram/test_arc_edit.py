import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import arc_edit


class Edit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.remote = Path(tmp.name) / "remote"
        self.local = Path(tmp.name).resolve() / "checkout"
        self.remote.mkdir()
        self.git("init", "-q", "-b", "users/test")
        self.git("config", "user.email", "user@example.test")
        self.git("config", "user.name", "test")
        self.commit("a\nb\nc\n")
        for mock in (
            patch.object(arc_edit, "ROOT", self.local),
            patch.object(arc_edit, "URL", str(self.remote)),
            patch.object(
                arc_edit,
                "request",
                return_value={"stack": "test", "revision": "pending"},
            ),
        ):
            self.request = mock.start()
            self.addCleanup(mock.stop)
        arc_edit.main("pull")
        (self.local / "file").write_text("personal\nb\nc\n")

    def git(self, *args):
        subprocess.check_call(["git", *args], cwd=self.remote)

    def commit(self, text):
        (self.remote / "file").write_text(text)
        self.git("add", "file")
        self.git("commit", "-qm", "update")

    def test_publish_merged(self):
        self.commit("a\nb\nmain\n")
        arc_edit.main("publish")
        self.assertEqual(self.request.call_args.args[0], "publish")
        self.assertEqual(
            self.request.call_args.kwargs["files"], {"file": "personal\nb\nmain\n"}
        )

    def test_stop_on_local_conflict(self):
        self.commit("main\nb\nc\n")
        with self.assertRaises(SystemExit):
            arc_edit.main("publish")
        self.assertTrue(arc_edit.git("ls-files", "-u"))
        self.assertTrue(arc_edit.git("stash", "list"))
        self.assertTrue(all(c.args == ("info",) for c in self.request.call_args_list))
