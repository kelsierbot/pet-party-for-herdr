"""Check the published installers on clean runners after a release."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from tempfile import mkdtemp

from ci.fetch_herdr import install as install_herdr
from tests.smoke.compatibility import isolated

STOP_UNDER = (
    "Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($env:PP_STOP_UNDER, "
    "[StringComparison]::OrdinalIgnoreCase) } | Stop-Process -Force -ErrorAction SilentlyContinue"
)


def stop_processes_under(top):
    """Windows keeps a running program's file locked, so stop what still runs from the scratch folder."""
    if os.name != "nt":
        return
    env = {**os.environ, "PP_STOP_UNDER": os.path.realpath(top)}
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", STOP_UNDER],
                   env=env, timeout=30, check=False)


def remove_tree(top, attempts=6, delay=0.5):
    """Delete the scratch folder; a file lock left after the checks must not fail the release."""
    for attempt in range(attempts):
        try:
            shutil.rmtree(top)
            return True
        except FileNotFoundError:
            return True
        except OSError as error:
            if attempt == attempts - 1:
                print(f"warning: scratch folder not removed: {error}", file=sys.stderr)
                return False
            time.sleep(delay * 2 ** attempt)
    return False


def run_checks(args, top):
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


def main(argv=None):
    cli = argparse.ArgumentParser()
    cli.add_argument("tag")
    cli.add_argument("repository")
    args = cli.parse_args(argv)
    top = Path(mkdtemp(prefix="pp-install-"))
    try:
        run_checks(args, top)
    finally:
        stop_processes_under(top)
        remove_tree(top)


if __name__ == "__main__":
    main()
