"""Interactive first install for one Kanidm Linux account. No shared profile."""

import getpass
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid
import warnings

UNIT = """[Unit]
Description=Personal Telegram Codex
[Service]
Environment=TELEGRAM_LOCAL_PROFILE=1 TZ=Europe/London GIT_TERMINAL_PROMPT=0
Environment=PATH=%h/.local/share/telegram-codex/bin:%h/.local/bin:/usr/local/bin:/usr/bin:/bin
ExecStart=/usr/bin/python3 -Esu %h/.local/share/telegram-codex/app/bridge.py
UMask=0077
Restart=on-failure
RestartSec=15
[Install]
WantedBy=default.target
"""


def sender(message, nonce):
    chat = message.get("chat", {})
    who = message.get("from", {})
    uid = who.get("id")
    if (
        type(uid) is int
        and uid > 0
        and who.get("is_bot") is False
        and chat.get("type") == "private"
        and chat.get("id") == uid
        and message.get("text") == "/start " + nonce
        and "forward_origin" not in message
    ):
        return uid


def pair(api):
    name = api("getMe")["username"]
    if not re.fullmatch(r"[A-Za-z0-9_]+", name) or api("getWebhookInfo")["url"]:
        raise SystemExit("Use a fresh dedicated bot without a webhook.")
    nonce = secrets.token_urlsafe(24)
    print(
        f"Open this private link in your Telegram account and press Start within 5 minutes.\nhttps://t.me/{name}?start={nonce}"
    )
    deadline = time.monotonic() + 300
    offset = 0
    while time.monotonic() < deadline:
        for u in api(
            "getUpdates", timeout=10, offset=offset, allowed_updates=["message"]
        ):
            offset = u["update_id"] + 1
            m = u.get("message", {})
            uid = sender(m, nonce)
            if uid and time.monotonic() < deadline:
                handle = ascii(m["from"].get("username") or m["from"].get("first_name"))
                if (
                    input(f"Pair {handle} (Telegram user {uid})? Type yes to confirm. ")
                    != "yes"
                ):
                    raise SystemExit("Cancelled.")
                return uid, offset
    raise SystemExit("Pairing expired. Run setup again.")


def install_browser_skill(base):
    # The standalone assistant has its own CODEX_HOME and no np sync.
    source = Path(__file__).resolve().parents[1] / "agent-config/skills/obscura"
    dest = base / "codex/skills/obscura"
    if not os.path.lexists(dest):
        shutil.copytree(source, dest)


def main():
    os.umask(0o077)
    home = Path.home().resolve(strict=True)
    if (
        not os.getuid()
        or home.parent != Path("/home/kanidm")
        or home.stat().st_uid != os.getuid()
        or str(uuid.UUID(home.name)) != home.name
        or not sys.stdin.isatty()
    ):
        raise SystemExit("Run interactively as the invited Kanidm user.")
    base = home / ".local/share/telegram-codex"
    access = home / ".config/telegram-codex/access"
    unit = home / ".config/systemd/user/telegram-codex.service"
    if any(os.path.lexists(p) for p in (access, unit, base / "state.db")):
        raise SystemExit("Existing assistant found. Refusing to overwrite it.")
    run = subprocess.run
    run(
        ["systemctl", "--user", "show-environment"],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    for d in [
        access.parent,
        unit.parent,
        base,
        base / "app",
        base / "profile",
        base / "bin",
        base / "codex",
    ]:
        d.mkdir(parents=True, exist_ok=True)
    base.chmod(0o700)
    install_browser_skill(base)
    for name in (
        "bridge",
        "state",
        "uploads",
        "receipts",
        "night",
        "mobile",
        "codex",
        "arc_edit",
    ):
        shutil.copyfile(
            Path(__file__).with_name(name + ".py"), base / "app" / (name + ".py")
        )
    cli = base / "bin/codex"
    if not cli.exists():
        run(
            ["npm", "install", "--prefix", str(base), "@openai/codex@0.179.0"],
            check=True,
        )
        cli.symlink_to(base / "node_modules/.bin/codex")
    env = dict(os.environ, CODEX_HOME=str(base / "codex"))
    if run([cli, "login", "status"], env=env).returncode:
        run([cli, "login", "--device-auth"], env=env, check=True)
    warnings.simplefilter("error", getpass.GetPassWarning)
    token = getpass.getpass("Paste dedicated BotFather token (hidden): ").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{25,}", token):
        raise SystemExit("Invalid token format.")

    def api(method, **data):
        req = urllib.request.Request(
            "https://api.telegram.org/bot" + token + "/" + method,
            json.dumps(data).encode(),
            {"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.load(r)["result"]

    uid, offset = pair(api)
    for name, module in [("assistant", "state"), ("arc-edit", "arc_edit")]:
        path = base / "bin" / name
        path.write_text(
            f'#!/bin/sh\nexport TELEGRAM_LOCAL_PROFILE=1\nexec /usr/bin/python3 -Es "$HOME/.local/share/telegram-codex/app/{module}.py" "$@"\n'
        )
        path.chmod(0o700)
    for name in ("TASKS.md", "MEMORY.md"):
        (base / "profile" / name).touch()
    (base / "profile/ROLE.md").write_text(
        """You are the personal assistant of this Linux account. Keep notes local.
Never read login credentials or the Telegram access file. For requested ARC changes use arc-edit pull,
edit only the returned workspace, then arc-edit publish for an authorised public branch change.
Only publish .svelte, .css, .ts and .js files under frontend/src. Keep tests and private data
out of the public diff. Use existing ARC APIs. Report missing platform capabilities separately.
Dashboard updates affect this account alone. If the branch was saved but activation failed,
use arc-edit deploy from the clean synced checkout. Never discard unpublished local changes.
Never publish secrets or private notes. Do not use kubectl or push directly.
"""
    )
    os.environ["TELEGRAM_LOCAL_PROFILE"] = "1"
    import state

    with state.database() as db:
        db.execute("INSERT OR REPLACE INTO kv VALUES('offset',?)", (str(offset),))
    with access.open("x") as f:
        f.write(f"{token}\n{uid}\n")
    with unit.open("x") as f:
        f.write(UNIT)
    run(["systemctl", "--user", "daemon-reload"], check=True)
    run(["systemctl", "--user", "enable", "--now", unit.name], check=True)
    print("Paired. Send /status in the private chat.")
    if (
        run(
            ["loginctl", "show-user", str(os.getuid()), "-p", "Linger", "--value"],
            capture_output=True,
            text=True,
        ).stdout.strip()
        != "yes"
    ):
        print("An administrator must enable lingering for availability after logout.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(
            "Personal setup stopped ("
            + type(error).__name__
            + "). Check the user service, Codex login and dedicated bot."
        )
