"""Watch only agents launched by Pet Party. Use terminal IDs to bind ownership."""

import re
import time
from uuid import uuid4

from .herdr import HerdrError
from .paths import read_json, state_dir, write_json

MARKER = re.compile(r"NEEDS OWNER: .+")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
RESPONSE_BULLET = re.compile(r"^[•●] +")
GONE = {"pane_not_found", "agent_not_found"}


def gone(error):
    return any(f"({code})" in str(error) for code in GONE)


def directory():
    return state_dir() / "owned"


def records(kind=None):
    for path in sorted(directory().glob("*.json")):
        row = read_json(path)
        if row and (kind is None or row["kind"] == kind):
            yield path, row


def register(pane, kind, **metadata):
    path = directory() / f"{uuid4().hex}.json"
    data = {"pane": pane["pane_id"], "terminal": pane["terminal_id"],
            "tab": pane["tab_id"], "kind": kind, **metadata}
    write_json(path, data)
    return path, data


def forget_or_close(herdr, path, row, *, close):
    if close:
        try:
            herdr.close_owned(row["pane"], row["terminal"])
        except HerdrError as error:
            if not gone(error):
                raise
    path.unlink(missing_ok=True)


def marker(output, challenge=None):
    lines = [RESPONSE_BULLET.sub("", ANSI.sub("", line).strip()) for line in output.splitlines()]
    for line in reversed(lines):
        if line == (challenge or "JOB DONE"):
            return "done"
        if MARKER.fullmatch(line):
            return "blocked"
    return None


def inspect(herdr, path, row, agent=None):
    """Require the same terminal, named agent and a quiet semantic state."""
    try:
        if not herdr.owns(row["pane"], row["terminal"]):
            path.unlink(missing_ok=True)
            return "gone"
    except HerdrError as error:
        if gone(error):
            path.unlink(missing_ok=True)
            return "gone"
        raise
    if not agent or agent.get("name") != row["name"] or agent.get("terminal_id") != row["terminal"]:
        return "pending"
    status = agent.get("agent_status")
    if status == "blocked":
        return "blocked"
    if status not in {"idle", "done"}:
        return "pending"
    return marker(herdr.pane_read(row["pane"]), row.get("challenge")) or "pending"


def step(herdr, agents):
    by_pane = {row.get("pane_id"): row for row in agents}
    for path, row in records("agent"):
        if not row.get("watch"):
            continue
        result = inspect(herdr, path, row, by_pane.get(row["pane"]))
        if result == "done":
            forget_or_close(herdr, path, row, close=True)
        elif result == "blocked" and row.get("status") != "blocked":
            write_json(path, {**row, "status": "blocked"})


def wait_for_smoke(herdr, path, row, timeout=90):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        agent = next((a for a in herdr.agents() if a.get("pane_id") == row["pane"]), None)
        result = inspect(herdr, path, row, agent)
        if result != "pending":
            return result
        time.sleep(1)
    return "timeout"
