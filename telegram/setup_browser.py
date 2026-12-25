"""Optional first-time Telegram setup from the user's own laptop."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

# Pin the reviewed bridge and installer for the remote installation.
REVISION = "b4828048adc9a0132955bef44e6e57c7e0c8579e"
CHECK = """set -eu
test "$(id -un)" = "$USER"
case "$(realpath "$HOME")" in /home/kanidm/*) ;; *) exit 1;; esac
systemctl --user show-environment >/dev/null
cd "$HOME"
test ! -e .config/telegram-codex/access
test ! -e .config/systemd/user/telegram-codex.service
test ! -e .local/share/telegram-codex/state.db
umask 077
mkdir -p .local/share/telegram-codex/codex
chmod 700 .local/share/telegram-codex .local/share/telegram-codex/codex
"""
INSTALL = f"""set -eu
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git clone -q --no-checkout https://github.com/scrungus/np.git "$tmp/np"
cd "$tmp/np"
git checkout -q --detach {REVISION}
python3 -Es telegram/personal.py
"""
SAVE = """
set -C
cat > .local/share/telegram-codex/codex/auth.json
"""


def setup(user):
    if not re.fullmatch("[a-z][a-z0-9_]{1,30}", user):
        raise SystemExit("Expected your homelab username.")
    if Path.home().parent == Path("/home/kanidm"):
        raise SystemExit(
            "You are on the homelab. Type exit to return to your laptop. "
            "Clone https://github.com/scrungus/np.git on the laptop if needed, "
            f"then run python3 ~/np/telegram/setup_browser.py {user} there."
        )
    ssh = [
        "ssh",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ClearAllForwardings=yes",
    ]
    host = user + "@100.66.242.14"
    run = subprocess.run
    result = run([*ssh, host, CHECK])
    if result.returncode == 255:
        raise SystemExit(
            f"Check SSH from this laptop with ssh {host}. Verify the host fingerprint "
            "with the administrator before accepting a new key. Then exit and retry on the laptop."
        )
    if result.returncode:
        raise SystemExit(
            "Check the Linux login and whether an assistant already exists."
        )
    exists = run(
        [*ssh, host, "test -s .local/share/telegram-codex/codex/auth.json"]
    ).returncode
    if exists == 1:
        cli = shutil.which("codex")
        if not cli:
            raise SystemExit("Install the Codex CLI on this laptop first.")
        print("This signs in to a NEW Codex session for your Telegram assistant.")
        print(
            f"The session will be stored in {user}'s private homelab directory over SSH."
        )
        print("Only continue if your workspace permits this use on the homelab.")
        if input("Type yes to continue. ") != "yes":
            raise SystemExit("Cancelled.")
        with tempfile.TemporaryDirectory(dir=Path.home()) as tmp:
            env = dict(os.environ, CODEX_HOME=tmp)
            for key in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN"):
                env.pop(key, None)
            run(
                [
                    cli,
                    "-c",
                    'cli_auth_credentials_store="file"',
                    "-c",
                    'forced_login_method="chatgpt"',
                    "login",
                ],
                env=env,
                check=True,
            )
            auth = Path(tmp) / "auth.json"
            if auth.is_symlink() or not auth.is_file() or not auth.stat().st_size:
                raise SystemExit("No file-based session was created.")
            with auth.open("rb") as stream:
                run([*ssh, host, CHECK + SAVE], stdin=stream, check=True)
    elif exists != 0:
        raise SystemExit("SSH check failed.")
    run([*ssh, "-t", host, INSTALL], check=True)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.stdin.isatty():
        raise SystemExit(
            "Run python3 telegram/setup_browser.py USERNAME from your laptop."
        )
    try:
        setup(sys.argv[1])
    except subprocess.CalledProcessError:
        sys.exit("Setup stopped. Check SSH access and the preceding message.")
