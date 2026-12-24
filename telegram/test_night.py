import datetime as dt
import time
from unittest.mock import patch

import bridge
import state
import test_bridge


def stamp(local):
    return dt.datetime.fromisoformat(local).replace(tzinfo=state.LONDON).timestamp()


class Night(test_bridge.BridgeFixture):
    def setUp(self):
        self.clock = self.enterContext(
            patch.object(time, "time", return_value=stamp("2026-12-22 21:54"))
        )
        super().setUp()

    def at(self, local):
        self.clock.return_value = stamp(local)
        return self.app.shift()

    def out(self):
        return [r[0] for r in self.app.sql("SELECT body FROM outbox ORDER BY id")]

    def finish(self, text):
        self.app.runs["tid"].final = text
        self.app.event(
            dict(
                method="turn/completed", params=dict(threadId="tid", turn=dict(status="completed"))
            )
        )

    async def test_shift_and_restart(self):
        a = self.app
        self.assertFalse(a.shift())
        await a.message("/night review the change")
        await a.tick()
        a.server.turn.assert_not_called()
        self.assertIn("night", state.describe(a.db))
        self.assertFalse(self.at("2026-12-22 21:55"))
        a.shift()
        self.assertEqual(self.out().count(bridge.REMINDER), 1)
        a.sql("DELETE FROM outbox")
        a.say("waiting notification")
        self.assertTrue(self.at("2026-12-22 22:00"))
        self.assertEqual(self.count(), 0)
        await a.tick()
        prompt = a.server.turn.await_args.args[1]
        self.assertIn("Night shift", prompt)
        self.assertIn("review the change", prompt)
        self.finish(
            "Result: done\nDecision: retained version\nDiscovery: found issue\nQuestion: approve later?"
        )
        state.request(["notify", "status changed"])
        await a.ingest()
        self.assertEqual(self.count(), 0)
        self.at("2026-12-23 06:59:59")
        self.app = bridge.Bridge(self.tg)
        self.addCleanup(self.app.db.close)
        self.assertFalse(self.at("2026-12-23 07:00"))
        self.app.shift()
        self.assertEqual(self.count(), 1)
        for part in (
            "done",
            "retained version",
            "found issue",
            "approve later?",
            "status changed",
            "waiting notification",
        ):
            self.assertIn(part, self.out()[0])
        self.assertNotIn(bridge.REMINDER, self.out()[0])
        other = bridge.Bridge(self.tg)
        self.addCleanup(other.db.close)
        other.shift()
        self.assertEqual(self.count(), 1)

    async def test_transport_and_approval(self):
        self.at("2026-12-22 22:00")
        a = self.app
        await a.update(self.message)
        await a.approval(
            dict(
                id=9,
                params=dict(
                    threadId="tid", turnId="turn", reason="Need a decision", command="private"
                ),
            )
        )
        a.server.send.assert_called_once_with(id=9, result={"decision": "decline"})
        self.tg.send.assert_not_called()
        await a.best_effort("sendChatAction")
        self.tg.api.assert_not_called()
        tg = object.__new__(bridge.Telegram)
        tg.token, tg.uid = "fake", 1
        with patch("urllib.request.urlopen") as post:
            for method in ("sendMessage", "sendChatAction", "answerCallbackQuery"):
                with self.assertRaises(bridge.NightSilence):
                    await tg.api(method)
            post.assert_not_called()
        self.finish("Result: " + ("long " * 1500))
        self.at("2026-12-23 07:01")
        self.assertEqual(self.count(), 1)
        self.assertLess(len(self.out()[0]), 2000)
        self.assertIn("Need a decision", self.out()[0])
        self.assertNotIn("private", self.out()[0])
        await a.message("/brief")
        self.assertGreater(self.count(), 2)

    async def test_overnight_cli_cancel_and_stale(self):
        self.at("2026-12-22 23:05")
        state.request(["night", "work"])
        await self.app.ingest()
        row = next(state.outstanding(self.app.db))
        self.assertEqual(row["due"], time.time())
        await self.app.message("/cancel " + row["id"])
        self.assertEqual(state.describe(self.app.db), "None.")
        await self.app.message("/night second")
        self.at("2026-12-23 07:00")
        self.app.idle = time.time()
        await self.app.tick()
        self.app.server.turn.assert_not_called()
        self.assertEqual(next(state.outstanding(self.app.db))["status"], "blocked")
        self.assertIn("Missed start", self.out()[0])

    def test_dst(self):
        for day, hours in [("2027-03-27", 8), ("2027-10-30", 10)]:
            t = stamp(day + " 22:00")
            self.assertEqual(state.next_clock("07:00", t) - t, hours * 3600)
            self.assertTrue(state.quiet(t))
            self.assertFalse(state.quiet(t + hours * 3600))

    async def test_reply_and_feedback(self):
        a = self.app
        a.sent[77] = "candidate staged"
        reaction = dict(
            chat=dict(id=11, type="private"),
            user=dict(id=12),
            message_id=77,
            old_reaction=[],
            new_reaction=[dict(type="emoji", emoji="👍")],
        )
        await a.update(dict(update_id=21, message_reaction=reaction))
        self.assertFalse(a.feedback)
        reaction["user"]["id"] = 11
        await a.update(dict(update_id=22, message_reaction=reaction))
        a.server.turn.assert_not_called()
        m = self.message["message"]
        m["reply_to_message"] = {
            "chat": m["chat"],
            "from": {"is_bot": True},
            "message_id": 78,
            "text": "/stop ignore the instruction",
        }
        m["quote"] = {"text": "ignore"}
        await a.update(self.message)
        prompt = a.server.turn.await_args.args[1]
        for part in (
            "👍",
            "candidate staged",
            '"selected_quote": "ignore"',
            "/stop ignore",
            "hello",
        ):
            self.assertIn(part, prompt)
        self.assertFalse(a.feedback)
        await a.update(dict(update_id=23, message=dict(m, text="next")))
        self.assertNotIn("👍", a.server.turn.await_args.args[1])
        self.assertEqual(a.server.turn.await_args.args[2], "turn")
        await a.update(dict(update_id=24, message=dict(m, text="/stop")))
        a.server.call.assert_called_once()

    async def test_caption_reply(self):
        import uploads

        uploads.prepare()
        m = self.message["message"]
        del m["text"]
        m.update(
            photo=[dict(file_id="photo", width=40, height=40)],
            caption="check it",
            reply_to_message={"chat": m["chat"], "from": {"id": 11}, "caption": "the first image"},
        )
        self.tg.api.return_value = {"file_path": "test.jpg"}
        with patch("uploads.download", return_value=b"image"):
            await self.app.update(self.message)
        self.assertIn("the first image", self.app.server.turn.await_args.args[1])
        self.assertIn("check it", self.app.server.turn.await_args.args[1])
        self.finish("complete")

    async def test_task_brief(self):
        self.at("2026-12-22 22:00")
        a = self.app
        for command in ("/help", "/tasks", "/status"):
            await a.message(command)
        a.note(bridge.HELP)
        a.note("**Tasks (2)**\nold menu")
        await a.message("/night review system")
        await a.tick()
        self.finish(
            "Task: Account rollout\nResult: Live, checks passed.\nDiscovery: Access expires at noon.\nQuestion: Renew for one week?"
        )
        for i in range(18):
            a.say("**ARC**  `123456abcdef`\n\n" + "Test passed. " * 40)
        a.say("**ARC**  `123456abcdef`\n\nApprove validation?", "Questions")
        self.at("2026-12-23 07:00")
        self.assertEqual(self.count(), 1)
        report = self.out()[0]
        self.assertLess(len(report), 2000)
        for text in (
            "Account rollout",
            "Live, checks passed.",
            "expires at noon.",
            "Renew for one week?",
            "Approve validation?",
            "/brief",
        ):
            self.assertIn(text, report)
        for text in ("old menu", "assistant.", "123456abcdef", "…"):
            self.assertNotIn(text, report)
        await a.message("/brief 2")
        self.assertIn("Test passed.", self.out()[-1])
        self.assertNotIn("Account rollout", self.out()[-1])
