"""Prepare the tagged source archive, release notes, manifest and checksums."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import tomllib

PLATFORMS = ("linux-x64", "linux-arm64", "macos-x64", "macos-arm64", "windows-x64")


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def assemble(tag, folder):
    version = tag.removeprefix("v")
    package = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    manifest = tomllib.loads(Path("herdr-plugin.toml").read_text())["version"]
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag) or version != package or version != manifest:
        raise RuntimeError("The tag does not match package and plugin versions.")
    if f'VERSION = "{version}"' not in Path("src/pet_party/cli.py").read_text():
        raise RuntimeError("The CLI version does not match the tag.")
    builds = []
    for platform in PLATFORMS:
        file = folder / f"build-{platform}.json"
        builds.append(json.loads(file.read_text()))
        file.unlink()
        suffix = "zip" if platform.startswith("windows") else "tar.gz"
        if not (folder / f"pet-party-{platform}.{suffix}").is_file():
            raise RuntimeError(f"The {platform} archive is missing.")
    for item in ("pet-party-installer.sh", "pet-party-installer.ps1", "THIRD-PARTY-NOTICES"):
        shutil.copy2(Path("release") / item, folder)
    source = folder / f"pet-party-{tag}-source.tar.gz"
    subprocess.run(["git", "archive", "--format=tar.gz", f"--prefix=pet-party-{tag}/",
                    "-o", str(source), tag], check=True)
    records = [{"name": path.name, "sha256": digest(path), "size": path.stat().st_size}
               for path in sorted(folder.iterdir()) if path.is_file()]
    metadata = {"version": version, "builds": builds, "assets": records}
    dist = folder / "dist-manifest.json"
    dist.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    records.append({"name": dist.name, "sha256": digest(dist)})
    lines = []
    for row in records:
        line = f"{row['sha256']}  {row['name']}\n"
        (folder / (row["name"] + ".sha256")).write_text(line, encoding="ascii")
        lines.append(line)
    (folder / "SHA256SUMS").write_text("".join(lines), encoding="ascii")
    notes = Path("CHANGELOG.md").read_text(encoding="utf-8")
    heading = re.search(rf"^## {re.escape(version)}[^\n]*$([\s\S]*?)(?=^## |\Z)", notes, re.M)
    if heading is None:
        raise RuntimeError("The changelog has no matching release notes.")
    Path("release-notes.md").write_text(heading[1].strip() + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tag")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    assemble(args.tag, args.folder)
