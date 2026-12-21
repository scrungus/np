"""Use a local bare remote to exercise real git conflict handling."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import state as s


class TestMemory(unittest.TestCase):
    def test_concurrent_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            repo = home / "cache"
            other = home / "second"
            origin = str(home / "private.git")
            profile = repo / "profiles/telegram"
            (home / ".local/share/np-codex").mkdir(parents=True)

            def git(path, *args):
                return subprocess.check_output(
                    ["git", "-C", str(path), *args], text=True, stderr=subprocess.PIPE
                )

            git(home, "init", "--bare", "-b", "main", origin)
            git(home, "clone", origin, str(repo))
            git(repo, "config", "user.email", "test@example.invalid")
            git(repo, "config", "user.name", "Test")
            profile.mkdir(parents=True)
            (profile / "TASKS.md").write_text("initial")
            git(repo, "add", ".")
            git(repo, "commit", "-m", "initial")
            git(repo, "push", "origin", "main")
            git(home, "clone", origin, str(other))
            (other / "shared.md").write_text("another device")
            git(other, "add", ".")
            git(
                other,
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "user.name=Test",
                "commit",
                "-m",
                "shared",
            )
            git(other, "push", "origin", "main")
            original = subprocess.check_output

            def local(args, **kwargs):
                return "true" if args[0] == "gh" else original(args, **kwargs)

            with (
                patch.multiple(
                    s, HOME=home, REPO=repo, PROFILE=profile, ORIGIN=origin, DB=home / "state.db"
                ),
                patch.object(subprocess, "check_output", local),
            ):
                db = s.database()
                db.execute("insert into jobs(id,kind,body,due) values('one','remember','fact',1)")
                (repo / "unrelated").write_text("do not stage")
                git(repo, "add", "unrelated")
                with self.assertRaises(RuntimeError):
                    s.publish(db)
                self.assertEqual(git(repo, "diff", "--cached", "--name-only").strip(), "unrelated")
                git(repo, "stash", "push")
                s.publish(db)
                s.publish(db)
                self.assertEqual(git(repo, "show", "origin/main:shared.md"), "another device")
                self.assertEqual(
                    git(repo, "show", "origin/main:profiles/telegram/MEMORY.md"), "- fact\n"
                )
                self.assertEqual(git(repo, "status", "--porcelain"), "")
                db.close()
