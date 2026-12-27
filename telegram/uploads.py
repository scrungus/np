"""Owner-only Telegram attachments. Never pass a bot download URL to Codex."""

import asyncio
import http.client
import os
import re
import tempfile
import urllib.request
from pathlib import Path

import state as s

LIMIT = 20 * 1024 * 1024
ERRORS = (OSError, ValueError, KeyError, http.client.HTTPException)


def directory():
    work = s.BASE / "work"
    if work.is_symlink():
        raise ValueError("Invalid working directory")
    root = work / "files"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.getuid():
        raise ValueError("Invalid attachment directory")
    root.chmod(0o700)
    return root


def prepare():
    root = directory()
    previous = s.BASE / "uploads"
    if previous.is_symlink() or not previous.is_dir():
        return
    for path in previous.glob("attachment-*"):
        if path.is_symlink() or not path.is_file() or path.stat().st_uid != os.getuid():
            continue
        # Preserve any previous download left by an interrupted turn. Never
        # overwrite a file the assistant has already organized.
        try:
            os.link(path, root / path.name, follow_symlinks=False)
        except FileExistsError:
            continue
        path.unlink()


def select(msg):
    if msg.get("photo"):
        return max(msg["photo"], key=lambda p: p["width"] * p["height"]), "photo.jpg"
    for key in ("document", "audio", "video", "voice", "animation", "video_note"):
        if key in msg:
            obj = msg[key]
            default = {"voice": "voice.ogg", "video_note": "video.mp4"}.get(key, key)
            return obj, obj.get("file_name") or default
    return None


def download(token, path):
    if not re.fullmatch(r"(?:[\w-]+/)*[\w-]+(?:\.[\w-]+)*", path):
        raise ValueError("Invalid Telegram file path")
    url = f"https://api.telegram.org/file/bot{token}/{path}"
    with urllib.request.urlopen(url, timeout=30) as response:
        data = response.read(LIMIT + 1)
    if not data or len(data) > LIMIT:
        raise ValueError("Invalid file size")
    return data


async def receive(tg, obj, name):
    if obj.get("file_size", 0) > LIMIT:
        raise ValueError("Too large")
    info = await tg.api("getFile", file_id=obj["file_id"])
    if info.get("file_size", 0) > LIMIT:
        raise ValueError("Too large")
    data = await asyncio.to_thread(download, tg.token, info["file_path"])
    # Keep a readable hint while treating the remote filename as untrusted.
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(name).stem).strip("-_")[:64] or "file"
    suffix = Path(name).suffix
    if not re.fullmatch(r"\.[a-zA-Z0-9]{1,12}", suffix):
        suffix = ".bin"
    image = False
    if data.startswith(b"\xff\xd8\xff"):
        image, suffix = True, ".jpg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        image, suffix = True, ".png"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        image, suffix = True, ".webp"
    with tempfile.NamedTemporaryFile(
        dir=directory(), prefix=f"attachment-{stem}-", suffix=suffix, delete=False
    ) as f:
        f.write(data)
    return Path(f.name), image
