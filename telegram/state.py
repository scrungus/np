import argparse
import datetime as dt
import fcntl
import json
import os
import re
import secrets
import sqlite3
import subprocess
import time
from pathlib import Path
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
HOME = Path.home()
BASE = HOME / ".local/share/telegram-codex"
REPO = HOME / ".local/share/np-state"
PROFILE = REPO / "profiles/telegram"
ORIGIN = "git@github.com:scrungus/np-state.git"
DB = BASE / "state.db"
INBOX = BASE / "work/inbox"
ACTIVE = "('queued','running','interrupted')"


def database():
    db = sqlite3.connect(DB, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, thread TEXT UNIQUE, title TEXT);
    CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, kind TEXT, body TEXT, due INTEGER,
      daily TEXT, status TEXT DEFAULT 'queued', thread TEXT, tries INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS updates(id INTEGER PRIMARY KEY, received INTEGER);
    CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY, body TEXT, tries INTEGER DEFAULT 0);
    """)
    return db


def next_clock(clock, now):
    hour, minute = map(int, clock.split(":"))
    today = dt.datetime.fromtimestamp(now, LONDON).date()
    for day in (today, today + dt.timedelta(days=1)):
        # First occurrence in autumn, shift forward by the DST gap in spring.
        stamp = dt.datetime.combine(day, dt.time(hour, minute), LONDON).timestamp()
        if stamp > now:
            return int(stamp)


def describe(db):
    rows = db.execute(
        f"SELECT * FROM jobs WHERE status IN {ACTIVE} AND kind IN ('schedule','background') ORDER BY due"
    )
    return (
        "\n".join(
            f"- {r['id']} {r['status']} {r['kind']} "
            f"{dt.datetime.fromtimestamp(r['due'], LONDON):%Y-%m-%d %H:%M %Z}"
            + (f" daily {r['daily']}" if r["daily"] else "")
            + " "
            + r["body"]
            for r in rows
        )
        or "None."
    )


def request(argv):
    parser = argparse.ArgumentParser(prog="assistant")
    parser.add_argument(
        "kind", choices="schedule background notify wake tasks cancel remember journal".split()
    )
    parser.add_argument("body", nargs="?")
    when = parser.add_mutually_exclusive_group()
    when.add_argument("--in", dest="delay")
    when.add_argument("--at")
    parser.add_argument("--daily", action="store_true")
    a = parser.parse_intermixed_args(argv)
    now = due = int(time.time())
    if a.kind == "tasks":
        db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        print(describe(db))
        return
    if not a.body or len(a.body) > 2000:
        parser.error("supply 1–2000 characters")
    if a.kind == "schedule":
        if a.at and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", a.at):
            due = next_clock(a.at, now)
        elif not a.daily and a.delay and re.fullmatch(r"[1-9]\d{0,5}[smhd]", a.delay):
            due += int(a.delay[:-1]) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[a.delay[-1]]
        else:
            parser.error("use --in 30m or --at 07:00 [--daily]")
    elif a.delay or a.at or a.daily:
        parser.error("timing is for schedule only")
    if a.kind in ("remember", "journal", "schedule", "background") and sensitive(a.body):
        parser.error("omit sensitive or multiline data")
    key = secrets.token_hex(6)
    tmp = INBOX / (key + ".tmp")
    tmp.write_text(json.dumps([a.kind, a.body, due, a.at if a.daily else None]))
    tmp.rename(tmp.with_suffix(".json"))
    print("Queued", key)


def sensitive(body):
    return re.search(
        r"(?i)[\r\n]|password|token\s*[:=]|secret\s*[:=]|private key|bearer |gh[pousr]_|github_pat_|sk-\w{10}|\d{6,}:[\w-]{20}|[\w+/=-]{48}",
        body,
    )


def publish(db):
    """Hold the same lock as np-codex. Refuse dirty or divergent checkouts."""
    notes = db.execute(
        "SELECT * FROM jobs WHERE kind IN ('remember','journal') AND status='queued'"
    ).fetchall()
    tasks = "# Outstanding jobs\n\n" + describe(db) + "\n"
    if (
        not notes
        and (PROFILE / "TASKS.md").read_text() == tasks
        and not db.execute("SELECT 1 FROM kv WHERE key='push'").fetchone()
    ):
        return

    def run(*args):
        return subprocess.check_output(
            args, cwd=REPO, timeout=30, text=True, stderr=subprocess.DEVNULL
        ).strip()

    def git(*args):
        return run("git", *args)

    with (HOME / ".local/share/np-codex/lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (
            git("status", "--porcelain")
            or git("branch", "--show-current") != "main"
            or git("remote", "get-url", "origin") != ORIGIN
            or git("remote", "get-url", "--push", "origin") != ORIGIN
            or run("gh", "api", "repos/scrungus/np-state", "--jq", ".private") != "true"
        ):
            raise RuntimeError("Check private memory checkout")
        git("fetch", "-q", "origin", "main")
        pending = db.execute("SELECT value FROM kv WHERE key='push'").fetchone()
        if pending:
            if git("rev-parse", "HEAD") != pending[0]:
                raise RuntimeError("Review pending push")
            git("push", "origin", "HEAD:main")
            db.execute("DELETE FROM kv WHERE key='push'")
        git("merge-base", "--is-ancestor", "HEAD", "origin/main")
        if git("rev-parse", "HEAD") != git("rev-parse", "origin/main"):
            git("merge", "--ff-only", "origin/main")
            return
        paths = {PROFILE / "TASKS.md"}
        for row in notes:
            day = dt.datetime.fromtimestamp(row["due"], LONDON).date()
            path = PROFILE / ("MEMORY.md" if row["kind"] == "remember" else f"journal/{day}.md")
            if path.resolve() != path or sensitive(row["body"]):
                raise ValueError("Invalid note")
            path.parent.mkdir(exist_ok=True)
            entry = "- " + row["body"]
            if not path.exists() or entry not in path.read_text().splitlines():
                with path.open("a") as f:
                    print(entry, file=f)
            paths.add(path)
        taskfile = PROFILE / "TASKS.md"
        if taskfile.resolve() != taskfile:
            raise ValueError("Invalid path")
        taskfile.write_text(tasks)
        names = [str(p.relative_to(REPO)) for p in paths]
        if git("status", "--porcelain", "--", *names):
            git("add", "--", *names)
            git(
                "commit",
                "--only",
                "-m",
                "Update Telegram commitments and curated notes",
                "--",
                *names,
            )
            db.execute("INSERT OR REPLACE INTO kv VALUES('push',?)", (git("rev-parse", "HEAD"),))
            git("push", "origin", "HEAD:main")
            db.execute("DELETE FROM kv WHERE key='push'")
        db.executemany("UPDATE jobs SET status='done' WHERE id=?", [(r["id"],) for r in notes])


if __name__ == "__main__":
    import sys

    os.umask(0o077)
    request(sys.argv[1:])
