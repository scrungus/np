import datetime
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import bridge as b
import state as s


class BridgeFixture(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        env = patch.multiple(
            s,
            DB=root / "state.db",
            BASE=root,
            INBOX=root / "work/inbox",
            PROFILE=root / "profile",
            HOME=root,
            REPO=root / "state",
        )
        env.start()
        self.addCleanup(env.stop)
        s.INBOX.mkdir(parents=True)
        s.PROFILE.mkdir()
        (s.PROFILE / "HEARTBEAT.md").write_text("Heartbeat")
        self.tg = Mock(uid=11, send=AsyncMock(), api=AsyncMock())
        self.app = b.Bridge(self.tg)
        self.addCleanup(self.app.db.close)
        self.app.server = Mock(
            call=AsyncMock(),
            thread=AsyncMock(return_value=("tid", {})),
            turn=AsyncMock(return_value={"turn": {"id": "turn"}}),
        )
        self.message = {
            "update_id": 1,
            "message": {"chat": {"id": 11, "type": "private"}, "from": {"id": 11}, "text": "hello"},
        }

    def count(self):
        return self.app.sql("SELECT count(*) FROM outbox").fetchone()[0]


class TestBridge(BridgeFixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(s, "quiet", return_value=False))

    async def test_attachments(self):
        import uploads

        uploads.prepare()
        m = self.message["message"]
        del m["text"]
        m["photo"] = [
            {"file_id": "small", "width": 1, "height": 1},
            {"file_id": "large", "width": 150, "height": 300},
        ]
        m["caption"] = "/stop"
        self.tg.api.return_value = {"file_path": "photos/file_12.jpg"}
        self.tg.token = "placeholder"
        with patch("uploads.download", return_value=b"\xff\xd8\xffphoto"):
            m["from"]["id"] = 12
            await self.app.update(self.message)
            self.tg.api.assert_not_called()
            m["from"]["id"] = 11
            await self.app.update(self.message)
            await self.app.update(self.message)
        self.tg.api.assert_awaited_once_with("getFile", file_id="large")
        path, image = self.app.server.turn.await_args.kwargs["attachment"]
        self.assertTrue(image)
        self.assertEqual(self.app.server.turn.await_args.args[1], "/stop")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        del m["photo"], m["caption"]
        m["document"] = {"file_id": "doc", "file_name": "../../evil.txt"}
        with patch("uploads.download", return_value=b"test"):
            await self.app.update({"update_id": 2, "message": m})
        call = self.app.server.turn.await_args
        self.assertEqual(call.args[2], "turn")
        doc, image = call.kwargs["attachment"]
        self.assertFalse(image)
        self.assertEqual(doc.parent, s.BASE / "work/files")
        self.assertEqual(doc.read_bytes(), b"test")
        self.app.event(
            {
                "method": "turn/completed",
                "params": {"threadId": "tid", "turn": {"status": "interrupted"}},
            }
        )
        uploads.prepare()
        self.assertEqual(path.read_bytes(), b"\xff\xd8\xffphoto")
        self.assertEqual(doc.read_bytes(), b"test")
        self.assertEqual(doc.parent.stat().st_mode & 0o777, 0o700)
        with patch("uploads.download", return_value=b"new"):
            other, _ = await uploads.receive(self.tg, m["document"], "../../evil.txt")
        self.assertNotEqual(other, doc)
        self.assertEqual(other.parent, doc.parent)
        self.assertEqual(doc.read_bytes(), b"test")
        self.assertEqual(other.read_bytes(), b"new")

    async def test_saved_upload_migration(self):
        import uploads

        previous = s.BASE / "uploads"
        previous.mkdir()
        old = previous / "attachment-sample.txt"
        old.write_text("retained")
        uploads.prepare()
        saved = s.BASE / "work/files" / old.name
        self.assertEqual(saved.read_text(), "retained")
        saved.unlink()
        saved.parent.rmdir()
        saved.parent.symlink_to(previous)
        with self.assertRaises(ValueError):
            uploads.prepare()

    async def test_download_failures(self):
        import uploads

        m = self.message["message"]
        m["document"] = {"file_id": "abc", "file_size": uploads.LIMIT + 1}
        await self.app.update(self.message)
        self.tg.api.assert_not_called()
        m["document"]["file_size"] = 12
        self.tg.api.side_effect = TimeoutError()
        await self.app.update({"update_id": 2, "message": m})
        self.assertEqual(self.count(), 2)
        self.app.server.turn.assert_not_called()

    def test_download_bounds(self):
        import uploads

        with patch("urllib.request.urlopen") as urlopen:
            response = urlopen.return_value.__enter__.return_value
            response.read.return_value = b"file"
            self.assertEqual(uploads.download("placeholder", "documents/file_4.csv"), b"file")
            response.read.assert_called_once_with(uploads.LIMIT + 1)
            with self.assertRaises(ValueError):
                uploads.download("placeholder", "../bad")
            urlopen.assert_called_once()

    async def test_owner_and_dedupe(self):
        msg = self.message["message"]
        for user, chat, kind in [(12, 11, "private"), (11, 12, "private"), (11, 11, "group")]:
            msg.update({"from": {"id": user}, "chat": {"id": chat, "type": kind}})
            await self.app.update(self.message)
        self.app.server.turn.assert_not_called()
        msg["chat"]["type"] = "private"
        await self.app.update(self.message)
        await self.app.update(self.message)
        self.app.server.turn.assert_awaited_once()
        await self.app.message("more")
        self.app.server.turn.assert_awaited_with("tid", "more", "turn")
        await self.app.message("/stop")
        self.app.server.call.assert_awaited_with("turn/interrupt", threadId="tid", turnId="turn")
        other = b.Bridge(self.tg)
        self.addCleanup(other.db.close)
        await other.update(self.message)
        self.assertEqual(other.get("active"), "tid")
        self.assertEqual(self.count(), 1)

    async def test_heartbeat(self):
        self.app.beat = 1
        await self.app.tick()
        self.app.server.turn.assert_not_called()
        self.app.idle = 0
        await self.app.tick()
        self.app.runs["tid"].final = "HEARTBEAT_OK"
        self.app.event(
            {
                "method": "turn/completed",
                "params": {"threadId": "tid", "turn": {"status": "completed"}},
            }
        )
        self.assertEqual(self.count(), 0)

    async def test_approval(self):
        a = self.app
        a.runs["tid"] = b.Run("chat", turn="t")
        for key, expiry, decision in (("a", time.time() + 90, "accept"), ("b", 0, "decline")):
            a.buttons[key] = (7, expiry, "tid", "t")
            a.decision(key, True)
            a.server.send.assert_called_with(id=7, result={"decision": decision})
            self.assertFalse(a.decision(key, True))

    @unittest.skipUnless(Path("/usr/bin/systemd-analyze").exists(), "Linux systemd")
    async def test_calendar(self):
        sunday = datetime.datetime(2027, 3, 21, 9, tzinfo=s.LONDON)
        next_week = s.new_calendar("Sun 09:00", sunday.timestamp())
        self.assertEqual(next_week - sunday.timestamp(), 167 * 3600)
        with self.assertRaises(ValueError):
            s.new_calendar("invalid; false", time.time())
        await self.app.message("/schedule 2001-01-01 | expired")
        self.assertEqual(s.describe(self.app.db), "None.")
        await self.app.message("/schedule Sun 09:00 | review")
        s.request(["schedule", "--calendar", "Mon..Fri 08:00", "briefing"])
        await self.app.ingest()
        jobs = self.app.sql("SELECT * FROM jobs ORDER BY due").fetchall()
        self.assertEqual(len(jobs), 2)
        await self.app.message("/tasks")
        result = self.app.sql("SELECT body FROM outbox ORDER BY rowid DESC").fetchone()[0]
        for job in jobs:
            self.assertIn(job["id"], result)
            self.assertIn(job["body"], result)
        self.assertIn("Every Sunday", result)
        self.assertIn("09:00", result)
        with patch.object(s, "set_alarm") as arm:
            await self.app.arm_next()
            await self.app.arm_next()
            arm.assert_called_once_with(jobs[0]["due"])
            await self.app.message("/cancel " + jobs[0]["id"])
            await self.app.arm_next()
            arm.assert_called_with(jobs[1]["due"])
            with patch.object(time, "time", return_value=jobs[1]["due"] + 1):
                self.app.finish_job(jobs[1]["id"], "done")
            await self.app.arm_next()
            self.assertGreater(self.app.alarm, jobs[1]["due"])
            await self.app.cancel(jobs[1]["id"])
            await self.app.arm_next()
            arm.assert_called_with(None)

    async def test_task_cards(self):
        def response():
            return b.render(self.app.sql("SELECT body FROM outbox ORDER BY id DESC").fetchone()[0])

        await self.app.message("/tasks")
        self.assertIn("No outstanding tasks", response())
        body = "Review <a> " + "a long prompt " * 20 + "end"
        self.app.sql("INSERT INTO jobs(id,kind,body,due,daily) VALUES(?,?,?,?,?)",
                     ("abc", "schedule", body, 1798362000, "calendar:Sun 09:00 Europe/London"))
        await self.app.message("/label abc ARC documentation review")
        await self.app.message("/tasks")
        self.assertIn("<b>ARC documentation review</b>", response())
        self.assertIn("<code>abc</code>", response())
        self.assertIn("Every Sunday", response())
        self.assertNotIn("long prompt", response())
        await self.app.message("/task abc")
        self.assertIn("Review &lt;a&gt;", response())
        self.assertTrue(response().endswith("end"))
        self.assertIn(body, s.describe(self.app.db))
        await self.app.message("/cancel abc")
        await self.app.message("/task abc")
        self.assertIn("Unknown task", response())

    async def test_many_tasks(self):
        for i in range(40):
            self.app.sql("INSERT INTO jobs(id,kind,body,due) VALUES(?,?,?,?)",
                         (str(i), "background", "Check progress " * 10, i + 1))
        await self.app.message("/tasks")
        pages = [row[0] for row in self.app.sql("SELECT body FROM outbox ORDER BY id")]
        self.assertGreater(len(pages), 1)
        self.assertTrue(all(len(page) <= 2000 for page in pages))
        for i in range(40):
            self.assertEqual(sum(f"<code>{i}</code>" in b.render(p) for p in pages), 1)

    async def test_alarm_dispatch(self):
        now = int(time.time())
        self.app.sql("INSERT INTO jobs(id,kind,body,due) VALUES('demo','schedule','review',?)", (now,))
        self.app.alarm = now
        await self.app.tick()
        self.app.server.thread.assert_not_awaited()
        (s.BASE / "alarm").touch()
        await self.app.tick()
        await self.app.tick()
        self.app.server.thread.assert_awaited_once()

    async def test_jobs(self):
        s.request(["schedule", "--in", "30m", "one"])
        s.request(["schedule", "--at", "07:00", "--daily", "two"])
        s.request(["notify", "ok"])
        await self.app.tick()
        self.assertEqual(self.count(), 1)
        key = self.app.sql("SELECT id FROM jobs WHERE body='one'").fetchone()[0]
        await self.app.cancel(key)
        self.assertNotIn("one", s.describe(self.app.db))
        self.assertIn("two", s.describe(self.app.db))
        self.app.sql("UPDATE jobs SET due=1 WHERE daily IS NOT NULL")
        await self.app.tick()
        other = b.Bridge(self.tg)
        self.addCleanup(other.db.close)
        self.assertGreater(
            other.sql("SELECT due FROM jobs WHERE daily IS NOT NULL").fetchone()[0], time.time()
        )

    async def test_status(self):
        self.app.set("active", "tid")
        self.app.event({"method": "thread/tokenUsage/updated", "params": {
            "threadId": "tid", "tokenUsage": {"last": {"totalTokens": 25000},
            "total": {"totalTokens": 500000}, "modelContextWindow": 100000}}})
        self.app.server.call.side_effect = [
            {"rateLimits": {"primary": {"windowDurationMins": 10080, "usedPercent": 17,
                                        "resetsAt": 1782864000}}},
            {"thread": {"model": "example", "reasoningEffort": "medium"}},
        ]
        await self.app.message("/status")
        self.assertEqual(self.count(), 1)
        body = self.app.sql("SELECT body FROM outbox").fetchone()[0]
        for part in ("example", "medium", "75% left", "25K used / 100K", "Weekly limit",
                     "83% left", "01:00 on 01 Jul BST"):
            self.assertIn(part, body)
        self.assertNotIn("Active:", body)

    async def test_status_unavailable(self):
        self.app.server.call.side_effect = RuntimeError()
        await self.app.message("/status")
        body = self.app.sql("SELECT body FROM outbox").fetchone()[0]
        self.assertIn("Usage limits: unavailable", body)
        self.assertIn("Context window: unavailable", body)
        await self.app.message("/tasks")
        self.assertEqual(self.count(), 2)

    def test_dst(self):
        for date, want in [("2026-03-29", "02:30 BST"), ("2026-10-25", "01:30 BST")]:
            now = datetime.datetime.fromisoformat(date).replace(tzinfo=s.LONDON).timestamp()
            due = s.next_clock("01:30", now)
            self.assertEqual(
                datetime.datetime.fromtimestamp(due, s.LONDON).strftime("%H:%M %Z"), want
            )
            self.assertGreater(s.next_clock("01:30", due) - due, 80000)

    def test_mobile_layout(self):
        source = "## Results\n- **check**\n\n| Name | Count |\n|---|---|\n| queue | 2 |"
        page, = b.messages(source)
        self.assertEqual(b.render(page), "<b>Results</b>\n• <b>check</b>\n\n<b>Name</b>  queue\n<b>Count</b>  2")
        link = "[A & B](https://example.org/?a=1&b=2)"
        pages = list(b.messages("a" * 1990 + " " + link))
        self.assertEqual(b.render(pages[-1]), '<a href="https://example.org/?a=1&amp;b=2">A &amp; B</a>')

    def test_mobile_code(self):
        from mobile import blocks
        body = "# literal\n- <tag> **literal**\n" * 200
        pages = list(b.messages("Before\n```sh\n" + body + "\n```\n" + "After " * 500))
        self.assertTrue(all(len(page) <= 2000 for page in pages))
        self.assertEqual("".join(part for page in pages for code, part in blocks(page) if code), body)
        self.assertIn("- &lt;tag&gt; **literal**", "".join(map(b.render, pages)))

    async def test_literal_approval(self):
        tg = object.__new__(b.Telegram)
        tg.token, tg.uid, tg.api = "FAKE", 1, AsyncMock()
        keys = [{"text": "Allow", "callback_data": "yes"}]
        await tg.send("Command\n**literal** <x> FAKE", keys)
        args = tg.api.call_args.kwargs
        self.assertIn("<pre>**literal** &lt;x&gt; [redacted]</pre>", args["text"])
        self.assertEqual(args["reply_markup"]["inline_keyboard"], [keys])

    def test_render(self):
        self.app.say("🌱" * 5000)
        self.assertEqual(self.count(), 3)
        self.assertEqual(b.render("<x> **yes**"), "&lt;x&gt; <b>yes</b>")

    def test_fail_closed(self):
        with self.assertRaises(FileNotFoundError):
            b.credentials()
        with self.assertRaises(SystemExit):
            s.request(["remember", "token=example"])


if __name__ == "__main__":
    unittest.main()
