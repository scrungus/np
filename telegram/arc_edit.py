"""Client for personal ARC edits. All branch changes go through the host."""

import json, pwd, socket, struct, subprocess, sys
from pathlib import Path

ROOT = Path.home().resolve() / ".local/share/telegram-codex/work/arc"
URL = "https://github.com/scrungus-homelab/arc.git"


def request(action, **args):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(245)
        sock.connect("\0arc-edit-v1")
        _, uid, _ = struct.unpack(
            "3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        )
        if uid != pwd.getpwnam("scrungus").pw_uid:
            raise PermissionError
        sock.sendall(json.dumps(dict(action=action, **args)).encode() + b"\n")
        answer = json.loads(sock.makefile("rb").readline(2048))
        if "error" in answer:
            raise SystemExit(answer["error"])
        return answer


def git(*args):
    return subprocess.check_output(["git", "-c", "credential.helper=", *args], cwd=ROOT)


def main(action):
    branch = "users/" + request("info")["stack"]
    if action == "pull":
        if not ROOT.exists():
            ROOT.mkdir(parents=True)
            git("clone", "--single-branch", "--branch", branch, URL, ".")
        else:
            if git("status", "--porcelain"):
                raise SystemExit("Keep local edits safe. Publish or save them first.")
            if git("branch", "--show-current").decode().strip() != branch:
                raise SystemExit("Unexpected branch.")
            git("pull", "--ff-only", URL, branch)
        print(ROOT, branch)
        return
    if action not in ("publish", "deploy"):
        raise SystemExit("Use pull, publish or deploy.")
    if git("branch", "--show-current").decode().strip() != branch:
        raise SystemExit("Unexpected branch.")
    # Main may have advanced while the assistant was editing. Preserve its
    # working tree and stop before publication if Git left conflicts.
    if git("ls-files", "-u"):
        raise SystemExit("Resolve local conflicts before publishing.")
    if action == "deploy" and git("status", "--porcelain"):
        raise SystemExit("Deploy requires a clean checkout.")
    git("pull", "--ff-only", "--autostash", URL, branch)
    if git("ls-files", "-u"):
        raise SystemExit(
            "Incoming ARC changes conflict with local edits. Review the files and Git stash."
        )
    parent = git("rev-parse", "HEAD").decode().strip()
    files = {}
    for name in (
        (
            git("diff", "--name-only", "-z", "HEAD")
            + git("ls-files", "--others", "--exclude-standard", "-z")
        )
        .decode()
        .split("\0")
    ):
        if not name:
            continue
        p = ROOT / name
        if p.resolve() != p or not p.is_file() or p.stat().st_size > 700000:
            raise SystemExit("Only regular text edits are supported.")
        files[name] = p.read_bytes().decode()
    if bool(files) != (action == "publish"):
        raise SystemExit("Publish requires edits. Deploy requires a clean checkout.")
    result = request(action, parent=parent, files=files)
    print(result, flush=True)
    if files:
        git("fetch", URL, "refs/heads/" + branch)
        if git("rev-parse", "FETCH_HEAD").decode().strip() == result["revision"]:
            git("reset", "--mixed", result["revision"])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) == 2 else "help")
