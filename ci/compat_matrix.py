"""Emit the version and runner lanes for the weekly compatibility workflow."""

import json
from pathlib import Path

from fetch_herdr import RELEASES, TAG, download

LANES = [
    ("linux-x64", "ubuntu-24.04", "systemd"),
    ("linux-arm64", "ubuntu-24.04-arm", "systemd"),
    ("macos-intel", "macos-15-intel", "launchd"),
    ("macos-arm64", "macos-15", "launchd"),
    ("windows-x64", "windows-2025", "windows"),
    ("windows-arm64", "windows-11-arm", "windows"),
]


def main():
    releases = json.loads(download(f"{RELEASES}?per_page=100", api=True))
    latest = json.loads(download(f"{RELEASES}/latest", api=True))["tag_name"]
    lower = "v" + json.loads(Path("compatibility.json").read_text())["minimum"]
    versions = [("minimum", lower), ("stable", latest)]
    preview = next((row["tag_name"] for row in releases if row["prerelease"] and not row["draft"]), None)
    if preview and TAG.fullmatch(preview):
        versions.append(("preview", preview))
    if not all(TAG.fullmatch(tag) for _, tag in versions):
        raise RuntimeError("Unexpected upstream tag.")
    matrix = [{"platform": name, "runner": runner, "service": manager, "channel": channel, "tag": tag}
              for name, runner, manager in LANES for channel, tag in versions]
    wsl = [{"platform": "wsl", "channel": channel, "tag": tag} for channel, tag in versions]
    for key, value in (
            ("matrix", json.dumps({"include": matrix}, separators=(",", ":"))),
            ("wsl", json.dumps({"include": wsl}, separators=(",", ":"))),
            ("latest", latest)):
        print(f"{key}={value}")


if __name__ == "__main__":
    main()
