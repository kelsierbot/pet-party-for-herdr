"""Run one compatibility lane and leave a sanitized result even on failure."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from fetch_herdr import install


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("tag")
    cli.add_argument("channel")
    cli.add_argument("platform")
    cli.add_argument("service")
    cli.add_argument("--report", type=Path, default=Path("compat-result.json"))
    args = cli.parse_args()
    record = {"tag": args.tag, "channel": args.channel, "platform": args.platform}
    report = args.report
    report.parent.mkdir(parents=True, exist_ok=True)
    code = 1
    details = {"result": "failed", "stage": "prepare compatibility lane"}
    try:
        with TemporaryDirectory(prefix="pp-ci-") as directory:
            binary = install(args.tag, Path(directory) / "herdr")
            with subprocess.Popen([sys.executable, "plugin_entry.py", "build"]) as build:
                if build.wait(timeout=60):
                    raise RuntimeError("Plugin build failed")
            env = {**os.environ, "PYTHONPATH": "src", "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
            proxy = Path(directory) / "smoke.json"
            result = subprocess.run(
                [sys.executable, "-m", "tests.smoke.compatibility", "--herdr", str(binary),
                 "--service", args.service, "--report", str(proxy)], env=env, timeout=180, check=False)
            code = result.returncode
            if proxy.exists():
                details = json.loads(proxy.read_text(encoding="utf-8"))
            if details.get("result") != "passed":
                code = 1
    except (OSError, RuntimeError, ValueError, KeyError, StopIteration, subprocess.TimeoutExpired) as error:
        details["error"] = type(error).__name__
    finally:
        report.write_text(json.dumps({**details, **record}, indent=2) + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
