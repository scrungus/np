import json
import os
import sqlite3
import time
import unittest
from datetime import datetime,timezone
from unittest.mock import patch

import bridge
import night
import receipts
import state
import test_bridge
from test_ledger import report
from test_night import stamp

SHA = "a" * 40
UID = "12345678-aaaa-aaaa-aaaa-012345678901"
RULE = "release accounts " + SHA


class Proofs(unittest.TestCase):
    def test_release(self):
        run = dict(id=41, head_sha=SHA, head_branch="main", path=".github/workflows/deploy.yaml",
                   status="completed", conclusion="success")
        def check(head=SHA, seen="2", health="Healthy", age=0, ready="1"):
            stamp = datetime.fromtimestamp(time.time()-age,timezone.utc).isoformat()
            argo = ["https://github.com/scrungus-homelab/config.git", "helm/identity",
                    "identity", SHA, "Synced",health,stamp]
            deploy = ["2",seen,"1","1",ready,"1","1","/healthz"]
            with patch.object(receipts,"gh",side_effect=[head,json.dumps(run)]), \
                    patch.object(receipts,"kube",side_effect=[argo,deploy]):
                return receipts.read(RULE)
        self.assertIn("runs/41",check().ref)
        for args in (dict(head="b"*40),dict(seen="1"),dict(health="Degraded"),dict(age=800),dict(ready="0")):
            self.assertFalse(check(**args).ref)
        run["head_sha"]="c"*40
        self.assertFalse(check().ref)
        run["head_sha"]=SHA
        run["conclusion"]="failure"
        self.assertFalse(check().ref)
        run["status"]="in_progress"
        self.assertTrue(check().retry)

    def test_migration_uid(self):
        rule="migration identity migrate-demo " + UID
        for uid,status,ok in ((UID,"True",True),(UID,"False",False),("other","True",False)):
            with patch.object(receipts,"kube",return_value=[uid,status,""]):
                self.assertEqual(bool(receipts.read(rule).ref),ok)

    def test_scope(self):
        with patch.object(receipts,"invoke") as invoke:
            for rule in ("push attacker "+SHA,"release ../accounts "+SHA,"live accounts HEAD",
                         "ci arc "+SHA+"; whoami","https://example.invalid",""):
                self.assertFalse(receipts.read(rule).ref)
            invoke.assert_not_called()
        self.assertIsNone(night.checkpoint('{"summary":"x",'+report()[1:]))


class Review(test_bridge.BridgeFixture):
    def setUp(self):
        self.clock=self.enterContext(patch.object(time,"time",return_value=stamp("2026-12-24 22:05")))
        self.enterContext(patch.dict(os.environ,NIGHT_CONTINUE="1"))
        super().setUp()
        self.a=self.app
        self.l=self.a.ledger

    async def queue(self, text):
        await self.a.message("/night "+text)
        await self.a.tick()
        return self.a.sql("SELECT * FROM jobs ORDER BY rowid DESC").fetchone()["id"]

    async def complete_check(self, result):
        with patch.object(receipts,"read",return_value=result):
            self.a.check_receipts(time.time())
            await self.a.probe[1]
            self.a.check_receipts(time.time())

    def status(self,key):
        return self.l.one("SELECT status FROM jobs WHERE id=?",key)[0]

    async def test_receipt_only(self):
        k=await self.queue("verify: "+RULE)
        self.assertEqual(self.status(k),"checking")
        self.a.server.turn.assert_not_called()
        await self.complete_check(receipts.Result("Live receipt"))
        self.assertEqual(self.status(k),"completed")
        self.assertIn("Live receipt",self.l.describe(k))

    async def test_restart_after_push(self):
        k=await self.queue("Publish fixture => push homelab "+SHA)
        b=bridge.Bridge(self.tg)
        self.addCleanup(b.db.close)
        self.a=b
        self.assertEqual(self.status(k),"checking")
        await self.complete_check(receipts.Result("Published "+SHA))
        self.assertEqual(self.status(k),"completed")
        self.assertEqual(self.l.one("SELECT count(*) FROM attempts")[0],1)

    async def test_no_write_retry(self):
        k=await self.queue("Apply release => "+RULE)
        self.a.runs["tid"].final=report(summary="Claimed deployment")
        self.a.event(dict(method="turn/completed",params=dict(threadId="tid",turn=dict(status="completed"))))
        self.assertEqual(self.status(k),"checking")
        for delay in (30,60,1):
            await self.complete_check(receipts.Result(reason="Network failure",retry=True))
            self.clock.return_value+=delay
        self.assertEqual(self.status(k),"blocked")
        await self.a.message("/retrytask "+k+" 1")
        await self.a.tick()
        self.assertEqual(self.status(k),"checking")
        await self.complete_check(receipts.Result("Receipt reconciled"))
        self.assertEqual(self.status(k),"completed")
        self.a.server.turn.assert_awaited_once()

    async def test_cancel_inflight(self):
        k=await self.queue("verify: "+RULE)
        entry=self.l.one("SELECT * FROM receipt_queue")
        await self.a.cancel(k)
        self.assertFalse(self.l.resolve(entry,receipts.Result("late"),time.time()))
        self.assertEqual(self.status(k),"cancelled")
        self.assertFalse(self.l.one("SELECT * FROM evidence"))

    async def test_snapshot(self):
        k=await self.queue("verify: invitation "+UID)
        snap=state.HOME/".config/telegram-codex/accounts-history.db"
        snap.parent.mkdir(parents=True)
        db=sqlite3.connect(snap)
        self.addCleanup(db.close)
        snap.chmod(0o600)
        db.execute("CREATE TABLE operations(id TEXT, outcome TEXT, target TEXT)")
        db.execute("INSERT INTO operations VALUES(?, 'partial',?)",(UID,UID))
        db.commit()
        self.assertFalse(receipts.read("invitation "+UID).ref)
        db.execute("UPDATE operations SET outcome='issued'")
        db.commit()
        self.a.check_receipts(time.time())
        await self.a.probe[1]
        self.a.check_receipts(time.time())
        self.assertEqual(self.status(k),"completed")
        snap.chmod(0o644)
        self.assertFalse(receipts.read("invitation "+UID).ref)

    async def test_deadline(self):
        k=await self.queue("until 22:01 review")
        self.assertEqual(self.status(k),"blocked")
        self.a.server.turn.assert_not_called()
        self.assertEqual(self.l.deadline("until 04:15 review",time.time()),stamp("2026-12-25 04:15"))

    async def test_single_turn_rollback(self):
        k=await self.queue("Review :: A :: B")
        self.l.usage(k,50)
        self.l.finish(k,"completed",report())
        self.a.runs.clear()
        self.assertEqual(self.status(k),"resumable")
        self.clock.return_value+=5
        with patch.dict(os.environ,NIGHT_CONTINUE="0"):
            await self.a.tick()
        self.assertEqual(self.status(k),"blocked")
        self.assertEqual(self.l.steps(k)[1]["state"],"pending")
        self.a.server.turn.assert_awaited_once()
        await self.a.message("/retrytask "+k+" 2")
        self.assertEqual(self.status(k),"queued")

    async def test_recover_while_checking(self):
        k=await self.queue("verify: "+RULE)
        self.a=bridge.Bridge(self.tg)
        self.addCleanup(self.a.db.close)
        await self.complete_check(receipts.Result("Validated existing revision"))
        self.assertEqual(self.status(k),"completed")
        self.assertEqual(self.l.one("SELECT count(*) FROM evidence")[0],1)
        self.assertFalse(self.l.one("SELECT * FROM receipt_queue"))
