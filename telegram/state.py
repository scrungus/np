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
LOCAL = os.environ.get("TELEGRAM_LOCAL_PROFILE") == "1"
HOME = Path.home().resolve() if LOCAL else Path.home()
BASE = HOME / ".local/share/telegram-codex"
REPO = HOME / ".local/share/np-state"
PROFILE = BASE / "profile" if LOCAL else REPO / "profiles/telegram"
ORIGIN = "git@github.com:scrungus/np-state.git"
DB = BASE / "state.db"
INBOX = BASE / "work/inbox"
ACTIVE = "('queued','running','interrupted','checking','resumable','blocked','failed')"


def database():
    db = sqlite3.connect(DB, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, thread TEXT UNIQUE, title TEXT);
    CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, kind TEXT, body TEXT, due INTEGER,
      daily TEXT, status TEXT DEFAULT 'queued', thread TEXT, tries INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS night_notes(
        id INTEGER PRIMARY KEY AUTOINCREMENT, morning INTEGER NOT NULL,
        category TEXT NOT NULL, body TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS by_morning ON night_notes(morning,id);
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


def quiet(now=None):
    hour = dt.datetime.fromtimestamp(time.time() if now is None else now, LONDON).hour
    return hour >= 22 or hour < 7


def night_due(now):
    return int(now) if quiet(now) else next_clock("22:00", now)


# A clock in the existing recurrence column is a legacy daily job.
# Tag general expressions so the two retain their distinct DST semantics.
CALENDAR = "calendar:"
ALARM = "telegram-codex-alarm"


def calendar_due(expression, now):
    """Ask the same systemd parser that handles OnCalendar for the next instant."""
    if not isinstance(expression, str) or not 1 <= len(expression) <= 160 or not expression.isprintable():
        raise ValueError("Expected a single calendar expression")
    result = subprocess.run(
        ["/usr/bin/systemd-analyze", "calendar", f"--base-time=@{int(now)}", "--", expression],
        env=dict(os.environ, TZ="Europe/London", LC_ALL="C", SYSTEMD_COLORS="0"),
        capture_output=True, text=True, timeout=5,
    )
    if result.returncode:
        raise ValueError("Invalid systemd calendar expression")
    if re.search(r"Next elapse:\s+never", result.stdout):
        return None
    # London output includes a separate UTC line. Never parse local DST abbreviations.
    stamp = re.search(r"(?:\(in UTC\)|Next elapse):\s+\w+ ([0-9-]+ [0-9:]+)(?:\.(\d+))? UTC", result.stdout)
    if not stamp:
        raise ValueError("Cannot read the systemd calendar result")
    instant = dt.datetime.fromisoformat(stamp[1]).replace(tzinfo=dt.timezone.utc)
    return int(instant.timestamp()) + int(bool(stamp[2] and int(stamp[2])))


def new_calendar(expression, now):
    due = calendar_due(expression, now)
    if due is None or due <= now:
        raise ValueError("Calendar has no future occurrence")
    return due


def set_alarm(due):
    """One transient user timer for the whole queue. No prompt enters a unit."""
    stop = subprocess.run(
        ["/usr/bin/systemctl", "--user", "stop", ALARM + ".timer"],
        capture_output=True, timeout=8,
    )
    if stop.returncode not in (0, 5):  # 5 means no prior timer
        raise RuntimeError("Could not stop previous alarm")
    if due is not None and due > time.time():
        subprocess.run(
            ["/usr/bin/systemd-run", "--user", "--quiet", "--collect", "--unit=" + ALARM,
             f"--on-calendar=@{int(due)}", "--timer-property=AccuracySec=1s",
             "--", "/usr/bin/touch", str(BASE / "alarm")],
            check=True, timeout=8,
        )


def recurrence(rule):
    if not rule:
        return ""
    if rule.startswith(CALENDAR):
        return " · " + rule.removeprefix(CALENDAR)
    return " · daily " + rule


def outstanding(db):
    return db.execute(
        f"SELECT * FROM jobs WHERE status IN {ACTIVE} AND kind IN ('schedule','background','night') ORDER BY due"
    )


def describe(db):
    return (
        "\n".join(
            f"- {r['id']} {r['status']} {r['kind']} "
            f"{dt.datetime.fromtimestamp(r['due'], LONDON):%Y-%m-%d %H:%M %Z}"
            + recurrence(r["daily"])
            + "\n  "
            + r["body"]
            for r in outstanding(db)
        )
        or "None."
    )


def request(argv):
    parser = argparse.ArgumentParser(prog="assistant")
    parser.add_argument(
        "kind",
        choices="schedule night background notify wake tasks cancel remember journal".split(),
    )
    parser.add_argument("body", nargs="?")
    when = parser.add_mutually_exclusive_group()
    when.add_argument("--in", dest="delay")
    when.add_argument("--at")
    when.add_argument("--calendar", help="systemd OnCalendar expression (London by default)")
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
        if a.calendar is not None and not a.daily:
            try:
                due = new_calendar(a.calendar, now)
            except (ValueError, OSError, subprocess.SubprocessError) as error:
                parser.error(str(error))
        elif a.at and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", a.at):
            due = next_clock(a.at, now)
        elif not a.daily and a.delay and re.fullmatch(r"[1-9]\d{0,5}[smhd]", a.delay):
            due += int(a.delay[:-1]) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[a.delay[-1]]
        else:
            parser.error("use --in 30m or --at 07:00 [--daily] or --calendar 'Sun 09:00'")
    elif a.delay or a.at or a.daily or a.calendar is not None:
        parser.error("timing is for schedule only")
    if a.kind in ("remember", "journal", "schedule", "background", "night") and sensitive(a.body):
        parser.error("omit sensitive or multiline data")
    if a.kind == "night":
        due = night_due(now)
    key = secrets.token_hex(6)
    tmp = INBOX / (key + ".tmp")
    rule = CALENDAR + a.calendar if a.calendar else (a.at if a.daily else None)
    tmp.write_text(json.dumps([a.kind, a.body, due, rule]))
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

    def write_notes():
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
        return paths

    if LOCAL:
        write_notes()
        db.executemany("UPDATE jobs SET status='done' WHERE id=?", [(r["id"],) for r in notes])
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
        paths = write_notes()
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
