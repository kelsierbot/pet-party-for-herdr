"""Build one standalone archive with its license files and a build receipt."""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from importlib.metadata import distribution, version
from pathlib import Path
from tempfile import TemporaryDirectory


def standard_library_license():
    root = Path(sys.base_prefix)
    for name in ("LICENSE.txt", "LICENSE"):
        license_file = root / name
        if license_file.is_file():
            return license_file.read_bytes()
    tag = "v" + platform.python_version()
    request = f"https://raw.githubusercontent.com/python/cpython/{tag}/LICENSE"
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read(256_000)


def bootloader_license():
    package = distribution("pyinstaller")
    for item in package.files or ():
        if item.name in {"COPYING.txt", "LICENSE.txt", "LICENSE"}:
            candidate = package.locate_file(item)
            if candidate.is_file():
                return candidate.read_bytes()
    raise RuntimeError("PyInstaller license is missing.")


def package(platform_id, out):
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="pp-build-", dir=os.environ.get("PET_PARTY_BUILD_TMP")) as directory:
        scratch = Path(directory)
        subprocess.run(
            [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", "--onefile",
             "--noupx", "--name", "pet-party", "--paths", "src", "--add-data",
             f"{Path('src/pet_party/compatibility.json').resolve()}:pet_party", "--add-data",
             f"{Path('src/pet_party/rules.example.txt').resolve()}:pet_party", "--specpath", str(scratch),
             "--distpath", str(scratch / "dist"), "--workpath", str(scratch / "build"),
             "release/standalone.py"], check=True)
        executable = "pet-party.exe" if os.name == "nt" else "pet-party"
        binary = scratch / "dist" / executable
        subprocess.run([str(binary.resolve()), "--version"], check=True)
        subprocess.run([str(binary.resolve()), "demo", "--plain"], check=True)
        stage = scratch / "archive"
        stage.mkdir()
        shutil.copy2(binary, stage)
        shutil.copy2("LICENSE", stage)
        shutil.copy2("release/THIRD-PARTY-NOTICES", stage)
        (stage / "PYTHON-LICENSE").write_bytes(standard_library_license())
        (stage / "PYINSTALLER-LICENSE").write_bytes(bootloader_license())
        build = {"platform": platform_id, "python": platform.python_version(),
                 "pyinstaller": version("pyinstaller"), "os": platform.system()}
        (out / f"build-{platform_id}.json").write_text(json.dumps(build, indent=2) + "\n", encoding="utf-8")
        if os.name == "nt":
            archive = out / f"pet-party-{platform_id}.zip"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as target:
                for file in sorted(stage.iterdir()):
                    target.write(file, file.name)
        else:
            archive = out / f"pet-party-{platform_id}.tar.gz"
            with tarfile.open(archive, "w:gz") as target:
                for file in sorted(stage.iterdir()):
                    info = target.gettarinfo(str(file), file.name)
                    info.uname = info.gname = ""
                    info.uid = info.gid = 0
                    with file.open("rb") as content:
                        target.addfile(info, content)
        print(archive)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("platform")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    package(args.platform, args.folder)
