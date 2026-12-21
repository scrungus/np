"""Owner-only Telegram attachments. Never pass a bot download URL to Codex."""

import asyncio
import http.client
import re
import tempfile
import urllib.request
from pathlib import Path

import state as s

LIMIT = 20 * 1024 * 1024
ERRORS = (OSError, ValueError, KeyError, http.client.HTTPException)


def prepare():
    root = s.BASE / "uploads"
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink():
        raise ValueError("Invalid upload directory")
    # Only the service calls this at startup, after any previous turns have stopped.
    for file in root.glob("attachment-*"):
        if file.is_file():
            file.unlink()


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
    # Use a generated name and a harmless suffix, never a sender-supplied path.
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
        dir=s.BASE / "uploads", prefix="attachment-", suffix=suffix, delete=False
    ) as f:
        f.write(data)
    return Path(f.name), image
