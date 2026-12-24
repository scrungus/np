"""Durable overnight work. Only owner criteria and independent checks grant progress."""
import contextlib
import hashlib
import json
import os
import re
import stat
import subprocess
import time
from datetime import datetime

import receipts
import state as s

SCHEMA = """
CREATE TABLE IF NOT EXISTS shifts(
 job TEXT PRIMARY KEY, request TEXT, deadline INTEGER, window INTEGER,
 attempts INTEGER, seconds INTEGER, tokens INTEGER, stall_limit INTEGER,
 stalls INTEGER DEFAULT 0, reason TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS criteria(
 job TEXT, n INTEGER, goal TEXT, state TEXT DEFAULT 'pending',
 PRIMARY KEY(job,n));
CREATE TABLE IF NOT EXISTS attempts(
 id INTEGER PRIMARY KEY, job TEXT, step INTEGER, started INTEGER, ended INTEGER,
 thread TEXT UNIQUE, intent TEXT, outcome TEXT, tokens INTEGER, fault TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS checkpoints(
 attempt INTEGER PRIMARY KEY, summary TEXT, artifact TEXT, tests TEXT, revision TEXT,
 remaining TEXT, blocker TEXT);
CREATE TABLE IF NOT EXISTS evidence(
 id INTEGER PRIMARY KEY, job TEXT, step INTEGER, stamp INTEGER, source TEXT, ref TEXT);
CREATE TABLE IF NOT EXISTS receipt_queue(
 job TEXT PRIMARY KEY, attempt INTEGER UNIQUE, rule TEXT, outcome TEXT, report TEXT,
 due INTEGER, tries INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS attempts_job ON attempts(job,id);
"""
STOPPED = ("blocked", "interrupted", "failed")
FAULTS = ("approval", "credentials", "sandbox", "network", "scope", "assumption", "tool")
FIELDS = ("state", "summary", "artifact", "tests", "revision", "blocker", "operation")
STATES = ("pending", "implemented", "simulated", "deferred", "blocked")
SPEC = """
Work on the indicated independent criterion only. Respect all original restrictions,
handoffs and deadlines. Never replay an uncertain action. Do not schedule anything.
Continue safe independent work within this criterion after a blocker. Return ONLY one
JSON object with these string fields, each at most 180 printable characters.
state (pending, implemented, simulated, deferred or blocked), summary (usable result
and limits), artifact (relative path or diff reference), tests (checks and results),
revision (local commit, published or live revision, explicitly labelled), blocker
(empty, approval, credentials, sandbox, network, scope, assumption or tool), operation
(specific failed step and decision needed). Use empty strings where inapplicable.
No credentials, logs, commands, personal data or links containing credentials.
"""


@contextlib.contextmanager
def atomic(db):
    db.execute("SAVEPOINT night_change")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK TO night_change")
        raise
    finally:
        db.execute("RELEASE night_change")


def clean(text):
    if (not isinstance(text, str) or not text.isprintable() or len(text) > 180
            or s.sensitive(text) or re.search(r"(?i)://|(?:key|auth|cookie|token|secret)[=: ]|[\[\]<>]", text)):
        return ""
    return text.strip().replace("*", "").replace("`", "")


def unique_fields(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate checkpoint field")
    return dict(pairs)


def checkpoint(text):
    if not text or len(text) > 2400:
        return None
    try:
        obj = json.loads(text, object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        return None
    if (not isinstance(obj, dict) or set(obj) != set(FIELDS)
            or any(not isinstance(v, str) or (v and not clean(v)) for v in obj.values())
            or obj["state"] not in STATES or not obj["summary"]
            or obj["blocker"] not in ("", *FAULTS)
            or (obj["blocker"] and not obj["operation"])):
        return None
    return {k: clean(v) for k, v in obj.items()}


def verify(goal):
    # Only a locally installed revision is checked, never a push or a rollout.
    commit = re.fullmatch(r"commit ([a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,79}) = ([a-f0-9]{40})",goal)
    if commit:
        repo = s.BASE / "work" / commit[1]
        try:
            if repo.resolve() != repo or (repo / ".git").is_symlink() or not (repo / ".git").is_dir():
                return ""
            check = subprocess.run(
                ["/usr/bin/git","--no-replace-objects","rev-parse","--verify","HEAD^{commit}"],
                cwd=repo,env={"PATH":"/usr/bin:/bin","GIT_CONFIG_NOSYSTEM":"1",
                              "GIT_CONFIG_GLOBAL":"/dev/null","GIT_NO_LAZY_FETCH":"1",
                              "GIT_ALLOW_PROTOCOL":"","GIT_TERMINAL_PROMPT":"0"},
                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=1)
            if check.returncode == 0 and check.stdout.strip() == commit[2].encode():
                return "local commit " + commit[1] + " " + commit[2]
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            pass
        return ""
    # An owner-specified exact file is the whole criterion, never proof of deployment.
    match = re.fullmatch(r"file ([a-zA-Z0-9_][a-zA-Z0-9_./-]{0,119}) = (.{1,180})", goal)
    if not match:
        return ""
    name, expected = match.groups()
    parts = name.split("/")
    if any(not p or p.startswith(".") for p in parts):
        return ""
    flags = os.O_RDONLY | os.O_NOFOLLOW
    try:
        with contextlib.ExitStack() as stack:
            folder = os.open(s.BASE / "work", flags | os.O_DIRECTORY)
            stack.callback(os.close, folder)
            for part in parts[:-1]:
                folder = os.open(part, flags | os.O_DIRECTORY, dir_fd=folder)
                stack.callback(os.close, folder)
            fd = os.open(parts[-1], flags | os.O_NONBLOCK, dir_fd=folder)
            stack.callback(os.close, fd)
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > 1024 or info.st_nlink != 1:
                return ""
            data = os.read(fd, 1025)
            if data not in (expected.encode(), expected.encode() + b"\n"):
                return ""
            return name + " sha256 " + hashlib.sha256(data).hexdigest()
    except OSError:
        return ""


def limit(name, default):
    value = os.getenv("NIGHT_" + name, "")
    return int(value) if re.fullmatch("[1-9][0-9]{0,7}", value) else default


def enabled():
    return os.getenv("NIGHT_CONTINUE") == "1"


class Ledger:
    def __init__(self, db):
        self.db = db
        self.q = db.execute
        db.executescript(SCHEMA)

    def one(self, query, *args):
        return self.q(query, args).fetchone()

    def shift(self, key):
        return self.one("SELECT * FROM shifts WHERE job=?", key)

    def steps(self, key):
        return list(self.q("SELECT * FROM criteria WHERE job=? ORDER BY n", (key,)))

    def deadline(self, prompt, due):
        cutoff = s.next_clock("07:00", due)
        match = re.match(r"^until ((?:2[23]|0[0-7]):[0-5][0-9]) ", prompt, re.I)
        if match:
            start = s.next_clock("22:00", cutoff - 15*3600)
            return min(cutoff, s.next_clock(match[1], start-1))
        return cutoff

    def ensure(self, row):
        key = row["id"]
        if self.shift(key):
            return
        prompt = row["body"]
        parts = prompt.split(" :: ")
        goals = parts[1:] if 1 < len(parts) <= 17 and all(x.strip() for x in parts) else [prompt]
        with atomic(self.db):
            self.q("INSERT INTO shifts VALUES(?,?,?,?,?,?,?,?,0,'')",
                   (key, prompt, self.deadline(prompt, row["due"]), 0,
                    limit("ATTEMPTS", 6), limit("SECONDS", 7200),
                    limit("TOKENS", 250000), limit("STALLS", 2)))
            self.db.executemany("INSERT INTO criteria(job,n,goal) VALUES(?,?,?)",
                                [(key, i, g) for i, g in enumerate(goals, 1)])

    def current(self, key):
        return self.one("SELECT * FROM attempts WHERE job=? ORDER BY id DESC LIMIT 1", key)

    def budget(self, key, now):
        plan = self.shift(key)
        count, used, unknown, elapsed = self.one(
            """SELECT count(*),coalesce(sum(tokens),0),count(*)-count(tokens),
            coalesce(sum(coalesce(ended,?)-started),0) FROM attempts WHERE job=? AND id>?""",
            now, key, plan["window"])
        if now >= plan["deadline"] and not self.one("SELECT 1 FROM attempts WHERE job=? AND ended IS NULL", key):
            return "Night deadline reached" if count else "Missed start at deadline"
        if elapsed >= plan["seconds"]:
            return "Time budget reached"
        if used >= plan["tokens"]:
            return "Token budget reached"
        if count >= plan["attempts"]:
            return "Attempt budget reached"
        if plan["stalls"] >= plan["stall_limit"]:
            return "No verified progress"
        if unknown:
            return "Token use unavailable"
        return ""

    def stop(self, key, reason, status="blocked"):
        self.q("UPDATE jobs SET status=? WHERE id=? AND status!='cancelled'", (status, key))
        self.q("UPDATE shifts SET reason=? WHERE job=?", (reason, key))

    def check(self, key, now):
        for step in self.steps(key):
            ref = verify(step["goal"])
            if ref and step["state"] != "verified":
                self.record(key, step["n"], now, step["goal"].split()[0], ref)
            elif not ref and step["state"] == "verified":
                last = self.one("SELECT source FROM evidence WHERE job=? AND step=? ORDER BY id DESC LIMIT 1",
                                key, step["n"])
                if last and last[0] in ("file","commit"):
                    self.q("UPDATE criteria SET state='deferred' WHERE job=? AND n=?", (key, step["n"]))

    def record(self, key, n, now, source, ref):
        self.q("INSERT INTO evidence(job,step,stamp,source,ref) VALUES(?,?,?,?,?)",
               (key, n, now, source, ref))
        self.q("UPDATE criteria SET state='verified' WHERE job=? AND n=?", (key, n))

    def pending(self, key):
        return [r for r in self.steps(key) if r["state"] != "verified"]

    def prepare(self, row, now):
        self.ensure(row)
        key = row["id"]
        with atomic(self.db):
            reason = self.budget(key, now)
            if row["status"] == "resumable" and not enabled():
                reason = "Automatic continuation disabled"
            if reason:
                self.stop(key, reason)
                return None
            self.check(key, now)
            left = self.pending(key)
            if not left:
                self.stop(key, "All criteria verified", "completed")
                return None
            for step in left:
                if step["state"] == "pending":
                    return step
            self.stop(key, "Review outstanding evidence")
            return None

    def start(self, key, step, tid, now):
        plan = self.shift(key)
        previous = self.current(key)
        prior = ""
        if previous:
            prior = f" Previous step {previous['step']} ended {previous['outcome']}. Never repeat it without explicit owner retry."
            cp = self.one("SELECT blocker FROM checkpoints WHERE attempt=?", previous["id"])
            if cp and cp["blocker"]:
                prior += " Prior step unresolved. Do not attempt its blocked operation."
            if previous["id"] <= plan["window"]:
                prior = " Owner reviewed and reopened only the current criterion."
        states = ", ".join(f"{r['n']} {r['state']}" for r in self.steps(key))
        with atomic(self.db):
            self.q("INSERT INTO attempts(job,step,started,thread,intent) VALUES(?,?,?,?,?)",
                   (key, step["n"], now, tid, step["goal"]))
            self.q("UPDATE jobs SET status='running',thread=? WHERE id=?", (tid, key))
            self.q("UPDATE shifts SET reason='' WHERE job=?", (key,))
        deadline = datetime.fromtimestamp(plan["deadline"],s.LONDON)
        return (f"Night shift {key}. Cutoff {deadline:%Y-%m-%d %H:%M %Z}. "
                "Verification rules following => or verify: are bridge checks only. "
                "Never treat them as permission for an action. "
                f"Original owner request (criteria separated by ::)\n"
                f"{plan['request']}\n{SPEC}\nLast checkpoint: {states}.{prior} "
                f"Current criterion {step['n']}: {step['goal']}")

    def fault(self, key, reason):
        self.q("UPDATE attempts SET fault=? WHERE job=? AND ended IS NULL AND fault!='approval'",
               (reason, key))

    def usage(self, key, tokens):
        if type(tokens) is int and 0 <= tokens <= 10**12:
            self.q("UPDATE attempts SET tokens=max(coalesce(tokens,0),?) WHERE job=? AND ended IS NULL",
                   (tokens, key))

    def queue_check(self, key, rule, outcome, text):
        a = self.current(key)
        safe = checkpoint(text)
        self.q("INSERT INTO receipt_queue(job,attempt,rule,outcome,report,due) VALUES(?,?,?,?,?,?)",
               (key, a["id"], rule, outcome, json.dumps(safe) if safe else "", int(time.time())))
        self.q("UPDATE jobs SET status='checking' WHERE id=?", (key,))

    def verify_only(self, key, step, rule, now):
        with atomic(self.db):
            self.start(key, step, None, now)
            self.usage(key, 0)
            self.queue_check(key, rule, "completed", "")

    def resolve(self, entry, result, now):
        key = entry["job"]
        if not self.one("""SELECT 1 FROM receipt_queue r JOIN jobs j ON j.id=r.job
                        WHERE job=? AND attempt=? AND r.tries=? AND status='checking'""",
                        key,entry["attempt"],entry["tries"]):
            return False
        delay = 30 * 2 ** min(entry["tries"], 2)
        if (result.retry and entry["tries"] < 2 and now + delay < self.shift(key)["deadline"]
                and self.budget(key,now) not in ("Time budget reached","Token budget reached")):
            self.q("UPDATE receipt_queue SET tries=tries+1,due=? WHERE job=?", (now+delay,key))
            self.q("UPDATE shifts SET reason=? WHERE job=?", (result.reason+" · rechecking",key))
            return False
        with atomic(self.db):
            self.q("DELETE FROM receipt_queue WHERE job=?", (key,))
            return self.finish(key, entry["outcome"], entry["report"], receipt=result)

    def finish(self, key, outcome, text="", tid=None, receipt=None):
        a = self.current(key)
        if not a or a["ended"] is not None or (tid and tid != a["thread"]):
            return False
        now = int(time.time())
        contract = receipts.contract(a["intent"])
        if outcome == "cancelled":
            self.q("DELETE FROM receipt_queue WHERE job=?", (key,))
        elif contract and receipt is None:
            self.queue_check(key, contract[1], outcome, text)
            return False
        if outcome == "completed":
            self.q("UPDATE jobs SET status='checking' WHERE id=? AND status='running'", (key,))
        with atomic(self.db):
            self.q("UPDATE attempts SET ended=?,outcome=? WHERE id=?", (now, outcome, a["id"]))
            if outcome == "cancelled":
                self.stop(key, "Cancelled by owner", "cancelled")
                return True
            before = len(self.pending(key))
            self.check(key, now)
            if receipt and receipt.ref:
                self.record(key, a["step"], now, contract[1].split()[0], receipt.ref)
            report = checkpoint(text) if outcome == "completed" else None
            fault = a["fault"]
            if fault in ("", "tool") and report and report["blocker"]:
                fault = report["blocker"]
            state = "blocked" if fault else report["state"] if report else "deferred"
            if state == "pending":
                state = "deferred"  # never repeat an attempted effect automatically
            self.q("UPDATE criteria SET state=? WHERE job=? AND n=? AND state!='verified'",
                   (state, key, a["step"]))
            left = self.pending(key)
            self.q("UPDATE shifts SET stalls=CASE WHEN ? THEN 0 ELSE stalls+1 END WHERE job=?",
                   (len(left) < before, key))
            reason = fault
            if outcome != "completed":
                reason = reason or "Interrupted, reconcile effects"
            elif not report:
                reason = reason or "Missing or invalid checkpoint"
            elif report["operation"]:
                reason = (reason + " " + report["operation"]).strip()
            if reason == "approval":
                reason = f"Approval declined for step {a['step']}. Should this operation remain deferred?"
            if receipt:
                if receipt.ref:
                    reason = ""
                elif a["thread"] is None:
                    reason = receipt.reason
                else:
                    reason = " · ".join(x for x in (reason,receipt.reason) if x)
            cp = report or dict.fromkeys(FIELDS, "")
            self.q("INSERT INTO checkpoints VALUES(?,?,?,?,?,?,?)",
                   (a["id"], cp["summary"], cp["artifact"], cp["tests"], cp["revision"],
                    ",".join(str(r["n"]) for r in left), reason))
            if not left and receipt and receipt.ref:
                self.stop(key, "All criteria verified", "completed")
            elif outcome != "completed":
                self.stop(key, reason or "Receipt reconciled. Review remaining work", "failed" if outcome == "failed" else "interrupted")
            elif not left:
                self.stop(key, "All criteria verified", "completed")
            else:
                gate = self.budget(key, now)
                if not gate and not enabled():
                    gate = "Single-turn mode"
                if not gate and not any(r["state"] == "pending" for r in left):
                    gate = "Review remaining evidence"
                if (not report and not receipt) or gate:
                    self.stop(key, " · ".join(x for x in (reason, gate) if x))
                else:
                    self.stop(key, reason, "resumable")
                    self.q("UPDATE jobs SET due=? WHERE id=?", (now + (60 if fault == "network" else 1), key))
        return True

    def review(self, arg, confirm):
        fields = arg.split(maxsplit=2)
        if len(fields) < 2 or not re.fullmatch("[1-9][0-9]?", fields[1]):
            return "Use /retrytask ID STEP or /confirmstep ID STEP EVIDENCE after checking effects."
        key, n = fields[0], int(fields[1])
        row = self.one("SELECT * FROM jobs WHERE kind='night' AND id=?", key)
        if not row or row["status"] not in STOPPED or not self.shift(key):
            return "Only stopped night jobs can be reviewed."
        step = self.one("SELECT * FROM criteria WHERE job=? AND n=?", key, n)
        if not step or (step["state"] == "verified" and self.pending(key)):
            return "Choose an outstanding criterion from /task " + key
        now = int(time.time())
        with atomic(self.db):
            self.check(key, now)
            if confirm:
                ref = clean(fields[2]) if len(fields) == 3 else ""
                if not ref:
                    return "Supply a short non-sensitive evidence reference."
                self.record(key, n, now, "owner", ref)
            if not self.pending(key):
                self.stop(key, "All criteria verified", "completed")
                return "Verified all criteria · " + key
            if confirm or n not in [r["n"] for r in self.pending(key)]:
                return "Evidence recorded. Review remaining steps with /task " + key
            # Reopen only the selected step. Do not replay any other outstanding step.
            self.q("UPDATE criteria SET state='deferred' WHERE job=? AND state='pending'", (key,))
            self.q("UPDATE criteria SET state='pending' WHERE job=? AND n=?", (key,n))
            due = s.night_due(now)
            self.q("""UPDATE shifts SET window=coalesce((SELECT max(id) FROM attempts WHERE job=?),0),
                    deadline=?,stalls=0,reason='' WHERE job=?""", (key,s.next_clock("07:00",due),key))
            self.q("UPDATE jobs SET status='queued',tries=0,due=? WHERE id=?", (due,key))
        return f"Reopened step {n} · {key}"

    def describe(self, key, full=False):
        plan = self.shift(key)
        status = self.one("SELECT status FROM jobs WHERE id=?", key)[0]
        if not plan:
            return "Legacy outcome · unchecked" if status == "done" else status
        steps = self.steps(key)
        left = [str(r["n"]) for r in steps if r["state"] != "verified"]
        a = self.current(key)
        elapsed = self.one("SELECT sum(coalesce(ended,?)-started) FROM attempts WHERE job=?",
                           int(time.time()),key)[0] or 0
        stage = f"Step {a['step']} · {elapsed//60}m" if a else "No attempt"
        verified = self.one("""SELECT step,source,ref FROM evidence WHERE job=?
                              ORDER BY id DESC LIMIT 1""",key)
        lines = [f"{status.capitalize()} · {stage} · {len(steps)-len(left)}/{len(steps)} verified"]
        if verified:
            lines.append(f"Last verified · {verified[0]} via {verified[1]} · {verified[2].split(' sha256 ')[0]}")
        if left:
            lines.append("Remaining · " + ", ".join(left))
            next_goal = next(r["goal"] for r in steps if r["state"] != "verified")
            lines.append("To check · " + (clean(next_goal[:110]) or f"/task {key}"))
            blocked = self.one("""SELECT step,blocker FROM attempts a JOIN checkpoints c ON a.id=c.attempt
                                 WHERE a.job=? AND id>? AND blocker!='' ORDER BY id DESC LIMIT 1""",
                               key, plan["window"])
            if blocked and blocked["blocker"] not in plan["reason"]:
                lines.append(f"Step {blocked['step']} · {blocked['blocker']}")
        if plan["reason"] and status != "completed":
            lines.append(plan["reason"])
        if status in STOPPED:
            lines.append(f"Confirm the outcome or review before retrying · /task {key}")
        if full:
            lines.append(datetime.fromtimestamp(plan["deadline"], s.LONDON).strftime("Cutoff %d %b %H:%M %Z"))
            lines.append(f"Limits · {plan['attempts']} turns · {plan['seconds']}s · {plan['tokens']} tokens")
            lines.extend(f"{r['n']} · {r['state']} · {r['goal']}" for r in steps)
            for e in self.q("SELECT step,source,ref FROM evidence WHERE job=? ORDER BY id DESC LIMIT 16", (key,)):
                lines.append(f"Evidence {e['step']} · {e['source']} · {e['ref']}")
            for c in self.q("""SELECT * FROM attempts a JOIN checkpoints c ON a.id=c.attempt
                               WHERE job=? ORDER BY a.id DESC LIMIT 16""",(key,)):
                lines.append(f"Step {c['step']} · reported · " + " · ".join(
                    c[k] for k in ("summary","artifact","tests","revision","blocker") if c[k]))
            if status in STOPPED:
                lines.append("/confirmstep ID STEP EVIDENCE or /retrytask ID STEP")
        return "\n".join(lines)
