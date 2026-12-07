"""Check the published installers on clean runners after a release."""

import argparse
import json
import os
import subprocess
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory

from ci.fetch_herdr import install as install_herdr
from tests.smoke.compatibility import isolated


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("tag")
    cli.add_argument("repository")
    args = cli.parse_args()
    with TemporaryDirectory(prefix="pp-install-") as directory:
        top = Path(directory)
        dest = top / "Pet Party"
        windows = os.name == "nt"
        filename = "pet-party-installer.ps1" if windows else "pet-party-installer.sh"
        installer = top / filename
        url = f"https://github.com/{args.repository}/releases/download/{args.tag}/{filename}"
        with urllib.request.urlopen(url, timeout=45) as response:
            installer.write_bytes(response.read(128_000))
        version = "v" + json.loads(Path("compatibility.json").read_text())["minimum"]
        upstream = install_herdr(version, top / "herdr")
        with isolated(upstream) as (_, _, env):
            env["PET_PARTY_INSTALL_DIR"] = str(dest)
            shell_args = (["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                           str(installer), "-Version", args.tag, "-InstallDir", str(dest), "-NoPathChange"]
                          if windows else ["sh", str(installer), args.tag])
            subprocess.run(shell_args, env=env, timeout=120, check=True)
            custom = str(dest / ("pet-party.exe" if windows else "pet-party"))
            for command in (["demo", "--plain"], ["doctor"],
                            ["setup", "--dry-run", "--defaults", "--service", "none"],
                            ["uninstall", "--dry-run"]):
                subprocess.run([custom, *command], env=env, timeout=30, check=True)


if __name__ == "__main__":
    main()
