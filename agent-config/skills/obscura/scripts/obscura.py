#!/usr/bin/env python3
"""Run the pinned, render-enabled upstream CLI and its matching worker."""
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile

VERSION = "0.2.9"
DIGESTS = {
    "aarch64-macos": "4b3dbc9326c935954c6e7f7f119d5e0919b7e9c8647e713f415b87bd036813ca",
    "x86_64-macos": "0d5a69b6a6cdecb3632df354962fe539f51640b8e0b8f79476a9134ceab817ef",
    "x86_64-linux": "c96b3997f6a9993b113d3f680d4c0799583dace51bc6329803b34d9ec9c71b25",
    "aarch64-linux": "ef709abd0ebe8f1c777c8bf6b143420a9469a4982e3426f3eb626adcf029a527",
}
BINS = ("obscura", "obscura-worker")


def install():
    arch = platform.machine().lower().replace("arm64", "aarch64")
    system = platform.system().lower().replace("darwin", "macos")
    target = f"{arch}-{system}"
    if target not in DIGESTS:
        raise SystemExit(f"No pinned Obscura release for {target}")
    cache = Path.home() / ".cache/np/obscura"
    dest = cache / f"{VERSION}-{target}"
    if not dest.exists():
        cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            archive = Path(temp) / "release.tgz"
            url = f"https://github.com/h4ckf0r0day/obscura/releases/download/v{VERSION}/obscura-{target}.tar.gz"
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--proto",
                    "=https",
                    "--retry",
                    "2",
                    "--max-time",
                    "180",
                    "-o",
                    str(archive),
                    url,
                ],
                check=True,
            )
            digest = hashlib.sha256()
            with archive.open("rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != DIGESTS[target]:
                raise SystemExit("Obscura archive checksum mismatch")
            stage = Path(temp) / "bin"
            stage.mkdir()
            with tarfile.open(archive, "r:gz") as files:
                for name in BINS:
                    member = files.getmember(name)
                    if not member.isfile():
                        raise SystemExit(f"Invalid release entry for {name}")
                    with files.extractfile(member) as src, (stage / name).open(
                        "xb"
                    ) as out:
                        shutil.copyfileobj(src, out)
                    (stage / name).chmod(0o700)
            try:
                stage.rename(dest)
            except OSError:
                if not dest.is_dir():
                    raise
    if not all(os.access(dest / name, os.X_OK) for name in BINS):
        raise SystemExit(f"Incomplete Obscura cache at {dest}")
    return str(dest / "obscura")


if __name__ == "__main__":
    binary = install()
    os.execv(binary, [binary, *sys.argv[1:]])
