"""Monitor selected saved SSH machines. Only re-enable machines we disabled."""

import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

from .paths import read_json, state_dir, write_json

# Herdr stores a destination, not shell syntax. OpenSSH resolves the user's aliases.
TARGET = re.compile(
    r"(?:ssh://)?(?:[\w.-]+@)?(?:[\w.-]+(?::\d{1,5})?|\[[a-fA-F0-9:]+\](?::\d{1,5})?|[a-fA-F0-9:]+)"
)
NETWORK_ERROR = (b"could not resolve hostname", b"connection timed out", b"operation timed out",
                 b"connection refused", b"no route to host", b"network is unreachable")


def reachable(target):
    ssh = shutil.which("ssh")
    if not ssh or not isinstance(target, str) or not TARGET.fullmatch(target):
        return None
    argv = [ssh, "-n", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
            "-o", "StrictHostKeyChecking=yes", "-o", "ConnectionAttempts=1",
            "--", target, "true"]
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE, timeout=8, check=False,
                                env={**os.environ, "LC_ALL": "C"})
        if not result.returncode:
            return True
        if any(message in result.stderr.lower() for message in NETWORK_ERROR):
            return False
        return None
    except subprocess.TimeoutExpired:
        return False
    except OSError:
        return None


def step(herdr, selected, path=None, probe=reachable):
    path = path or state_dir() / "machines.json"
    state = read_json(path, {})
    all_rows = herdr.machines()
    for row in all_rows:
        mark = state.get(row["id"], {})
        if row["id"] not in selected and mark.get("disabled_by_us") and mark.get("target") == row.get("target"):
            if not row["enabled"]:
                herdr.mutate_text("machine", "enable", row["id"])
            state.pop(row["id"])
            write_json(path, state)
    rows = [row for row in all_rows if row["id"] in selected]
    current = {}
    candidates = []
    for row in rows:
        machine = row["id"]
        previous = state.get(machine, {})
        if previous.get("target") != row.get("target"):
            previous = {"target": row.get("target"), "failures": 0, "disabled_by_us": False}
        current[machine] = previous
        # A manual re-enable cancels our earlier ownership of the disabled state.
        if row["enabled"] and previous["disabled_by_us"]:
            previous.update(failures=0, disabled_by_us=False)
        if row["enabled"] or previous["disabled_by_us"]:
            candidates.append(row)
        else:
            previous["failures"] = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(probe, (row.get("target") for row in candidates)))
    for row, reply in zip(candidates, results):
        machine = row["id"]
        mark = current[machine]
        if reply is None:
            continue
        if reply:
            mark["failures"] = 0
            if not row["enabled"] and mark["disabled_by_us"]:
                herdr.mutate_text("machine", "enable", machine)
                mark["disabled_by_us"] = False
                write_json(path, current)
        elif row["enabled"]:
            mark["failures"] += 1
            if mark["failures"] >= 3:
                herdr.mutate_text("machine", "disable", machine)
                mark.update(disabled_by_us=True, failures=0)
                write_json(path, current)
    if current != state or rows:
        write_json(path, current)


def restore(herdr, path=None):
    path = path or state_dir() / "machines.json"
    records = read_json(path, {})
    if any(record.get("disabled_by_us") for record in records.values()):
        for row in herdr.machines():
            mark = records.get(row["id"], {})
            if mark.get("disabled_by_us") and mark.get("target") == row.get("target"):
                if not row["enabled"]:
                    herdr.mutate_text("machine", "enable", row["id"])
                mark["disabled_by_us"] = False
                write_json(path, records)
    path.unlink(missing_ok=True)
