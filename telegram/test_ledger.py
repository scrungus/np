import json
import os
import time
from unittest.mock import patch

import bridge
import night
import state
import test_bridge
from test_night import stamp


def report(**fields):
    data = dict.fromkeys(night.FIELDS, "")
    data.update(state="implemented", summary="Offline change", tests="Fixture passed")
    data.update(fields)
    return json.dumps(data)


class LedgerTests(test_bridge.BridgeFixture):
    def setUp(self):
        self.clock = self.enterContext(patch.object(time,"time",return_value=stamp("2026-12-24 22:01")))
        self.enterContext(patch.dict(os.environ, NIGHT_CONTINUE="1"))
        super().setUp()
        self.a = self.app
        self.l = self.a.ledger
        self.a.server.thread.side_effect = [(str(i),{}) for i in range(20)]

    async def queue(self, prompt):
        await self.a.message("/night " + prompt)
        return self.a.sql("SELECT id FROM jobs ORDER BY rowid DESC LIMIT 1").fetchone()[0]

    def status(self, key):
        return self.l.one("SELECT status FROM jobs WHERE id=?",key)[0]

    def end(self, text, outcome="completed", tokens=100):
        tid, = self.a.runs
        if tokens:
            self.a.event(dict(method="thread/tokenUsage/updated",params=dict(
                threadId=tid,tokenUsage=dict(total=dict(totalTokens=tokens)))))
        self.a.runs[tid].final=text
        event = dict(method="turn/completed",params=dict(threadId=tid,turn=dict(status=outcome,id="turn")))
        self.a.event(event)
        self.a.event(event)
        self.clock.return_value += 2

    async def test_accounts_and_arc(self):
        k = await self.queue("Accounts :: apply invitations :: offline preview")
        await self.a.tick()
        self.end(report(state="simulated", summary="Preview only",tests="7 passed"))
        self.assertEqual(self.status(k),"resumable")
        await self.a.tick()
        self.end(report())
        self.assertEqual(self.status(k),"blocked")
        self.assertIn("No verified progress",self.l.describe(k))
        self.assertEqual(len(self.l.pending(k)),2)
        self.assertEqual(self.a.sql("SELECT count(*) FROM checkpoints").fetchone()[0],2)
        k = await self.queue("ARC offline only, no live validation :: file offline.txt = passed")
        await self.a.tick()
        (state.BASE/"work/offline.txt").write_text("passed\n")
        self.end(report(summary="Offline only, live deferred"))
        self.assertEqual(self.status(k),"completed")
        self.assertIn("offline.txt", self.l.describe(k))
        await self.a.tick()
        self.assertFalse(self.a.runs)

    async def test_fair_and_approval(self):
        k = await self.queue("Work :: host :: frontend")
        await self.a.tick()
        other = await self.queue("Independent")
        await self.a.approval({"id":42,"params":{"threadId":"0"}})
        self.a.server.send.assert_called_once_with(id=42,result={"decision":"decline"})
        self.end(report())
        self.assertEqual(self.l.steps(k)[0]["state"],"blocked")
        await self.a.tick()
        self.assertEqual(self.status(other),"running")
        self.end("done")
        await self.a.tick()
        self.assertEqual(self.l.current(k)["step"],2)
        self.assertIn("Current criterion 2: frontend",self.a.server.turn.await_args.args[1])
        await self.a.cancel(k)
        self.end(report())
        self.assertEqual(self.status(k),"cancelled")

    async def test_invalid_and_escalation(self):
        for text in ("", "all done", "[]", report(repository="elsewhere"), report(state="verified"),
                     report(summary="token=private"), report(summary="x"*181)):
            k = await self.queue("One :: first :: second")
            await self.a.tick()
            self.end(text)
            self.assertEqual(self.status(k),"blocked")
            self.assertEqual(self.l.current(k)["step"],1)

    async def test_tool_and_review(self):
        k = await self.queue("Apply")
        await self.a.tick()
        self.a.event(dict(method="item/completed",params=dict(threadId="0",
                     item=dict(type="commandExecution",exitCode=1))))
        self.end(report())
        self.assertIn("tool",self.l.describe(k))
        await self.a.message("/confirmstep "+k+" 1 verified receipt fixture-23")
        self.assertEqual(self.status(k),"completed")
        await self.a.message("/retrytask "+k+" 1")
        self.assertEqual(self.status(k),"completed")

    async def test_restart_after_side_effect(self):
        k = await self.queue("Publish once")
        await self.a.tick()
        self.assertEqual(self.l.current(k)["intent"], "Publish once")
        b = bridge.Bridge(self.tg)
        self.addCleanup(b.db.close)
        self.assertEqual(self.status(k),"interrupted")
        await b.tick()
        self.assertFalse(b.runs)
        await b.message("/retrytask "+k+" 1")
        self.assertEqual(self.status(k),"queued")

    async def test_budget_and_switch(self):
        for flag, tokens in (("1",None),("1",300000),("0",1)):
            os.environ["NIGHT_CONTINUE"]=flag
            k=await self.queue("Work :: A :: B")
            await self.a.tick()
            self.end(report(),tokens=tokens)
            self.assertEqual(self.status(k),"blocked")

    async def test_cutoff_during_thread_start(self):
        k=await self.queue("night")
        def cross(**kwargs):
            self.clock.return_value=stamp("2026-12-25 07:00")
            return "x",{}
        self.a.server.thread.side_effect=cross
        await self.a.tick()
        self.assertEqual(self.status(k),"blocked")
        self.a.server.turn.assert_not_called()

    async def test_failed_and_cancel_pending(self):
        k=await self.queue("Work :: A :: B")
        await self.a.tick()
        self.end(report(), "failed")
        self.assertEqual(self.status(k),"failed")
        k=await self.queue("Work :: C :: D")
        await self.a.tick()
        self.end(report())
        await self.a.cancel(k)
        await self.a.tick()
        self.assertFalse(self.a.runs)
        self.assertEqual(self.status(k),"cancelled")

    def test_path_escape(self):
        (state.BASE/"work/link").symlink_to(state.BASE)
        (state.BASE/"outside").write_text("x")
        for path in ("link/outside","../outside","/outside",".env"):
            self.assertFalse(night.verify("file "+path+" = x"))

    async def test_missing_ack(self):
        import asyncio
        self.a.shift()
        self.clock.return_value=stamp("2026-12-25 07:00")
        self.a.shift()
        self.tg.send.side_effect=TimeoutError()
        with patch.object(asyncio, "sleep",side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.a.deliver()
            with self.assertRaises(asyncio.CancelledError):
                await self.a.deliver()
        self.tg.send.assert_awaited_once()
        self.assertEqual(self.a.sql("SELECT tries FROM outbox").fetchone()[0],-2)

    async def test_time_limit(self):
        k=await self.queue("Work :: A :: B")
        await self.a.tick()
        self.clock.return_value += 7201
        await self.a.tick()
        self.a.server.call.assert_awaited_once()
        self.end("", "interrupted")
        self.assertIn("Time budget", self.l.describe(k))

    def test_local_commit(self):
        import subprocess
        root = state.BASE/"work/repo"
        root.mkdir()
        def git(*args):
            return subprocess.check_output(["git",*args],cwd=root,text=True).strip()
        git("init","-q")
        git("-c","user.name=fixture","-c","user.email=test@example.invalid",
            "-c","commit.gpgsign=false","-c","core.hooksPath=/dev/null","commit","--allow-empty","-qm","fixture")
        head=git("rev-parse","HEAD")
        self.assertIn(head,night.verify("commit repo = "+head))
        self.assertFalse(night.verify("commit repo = "+"0"*40))

    async def test_reconcile_before_retry(self):
        k=await self.queue("Offline only :: file result = ready")
        await self.a.tick()
        (state.BASE/"work/result").write_text("ready")
        other=bridge.Bridge(self.tg)
        self.addCleanup(other.db.close)
        self.assertEqual(self.status(k),"interrupted")
        await other.message("/retrytask "+k+" 1")
        self.assertEqual(self.status(k),"completed")
        self.assertFalse(other.runs)
