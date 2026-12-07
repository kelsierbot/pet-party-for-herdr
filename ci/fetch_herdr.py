"""Install an official Herdr release asset in a disposable directory for tests."""

import argparse
import hashlib
import json
import os
import platform
import re
import urllib.request
import zipfile
from pathlib import Path

RELEASES = "https://api.github.com/repos/herdrdev/herdr/releases"
TAG = re.compile(
    r"(?:v?\d+\.\d+\.\d+(?:[-+.][A-Za-z0-9.-]+)?|preview-\d{4}-\d{2}-\d{2}-[a-f0-9]{8,40})"
)


def download(url, api=False):
    headers = {"User-Agent": "Pet-Party-Compatibility"}
    if api and (credential := os.environ.get("GH_TOKEN")):
        headers["Authorization"] = "Bearer " + credential
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=50) as response:
        data = response.read(96 * 1024 * 1024 + 1)
    if len(data) > 96 * 1024 * 1024:
        raise RuntimeError("Herdr artifact exceeded its download limit.")
    return data


def install(tag, folder):
    if not TAG.fullmatch(tag):
        raise ValueError("Unexpected release tag.")
    release = json.loads(download(f"{RELEASES}/tags/{tag}", api=True))
    system = platform.system()
    arch = "aarch64" if platform.machine().lower() in {"arm64", "aarch64"} else "x86_64"
    if system == "Windows":
        basename = "herdr-windows-x86_64.zip"
    elif system in {"Darwin", "Linux"}:
        basename = f"herdr-{'macos' if system == 'Darwin' else 'linux'}-{arch}"
    else:
        raise RuntimeError("Unsupported CI platform.")
    asset = next(a for a in release["assets"] if a["name"] == basename)
    url = asset["browser_download_url"]
    if not url.startswith("https://github.com/herdrdev/herdr/releases/download/"):
        raise RuntimeError("Unexpected Herdr download URL.")
    content = download(url)
    digest = "sha256:" + hashlib.sha256(content).hexdigest()
    if asset.get("digest") != digest:
        raise RuntimeError("Herdr asset failed its published SHA-256 check.")
    folder.mkdir(parents=True, exist_ok=True)
    if system == "Windows":
        import io
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            archive.extractall(folder)
        return next(folder.rglob("herdr.exe"))
    binary = folder / "herdr"
    binary.write_bytes(content)
    binary.chmod(0o700)
    return binary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tag")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(install(args.tag, args.folder).resolve())
