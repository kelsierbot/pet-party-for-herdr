"""Record observed agent lifecycle metadata without reading agent transcripts."""

import datetime as dt
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import time

from .herdr import display_text
from .paths import read_json, state_dir, write_json


HISTORY_LIMIT = 400
GRACE = 20


class AgentLog:
    def __init__(self, path=None):
        self.path = path or state_dir() / "agent-log.json"
        self.data = read_json(self.path, {"active": {}, "history": []})

    def step(self, snapshots, now=None):
        now = time.time() if now is None else now
        active, history = self.data["active"], self.data["history"]
        dirty = False
        for machine, label, agents, _ in snapshots:
            if agents is None:
                continue
            seen = set()
            for agent in agents:
                identity = agent.get("terminal_id")
                if not identity:
                    continue
                key = f"{machine or 'local'}/{identity}"
                seen.add(key)
                row = active.setdefault(key, {"start": now})
                public = {
                    "machine": display_text(label),
                    "name": display_text(agent.get("name") or "agent"),
                    "kind": display_text(agent.get("agent") or "unknown", 28),
                    "status": display_text(agent.get("agent_status") or "unknown", 20),
                }
                changed = any(row.get(field) != value for field, value in public.items())
                if "missing_since" in row:
                    del row["missing_since"]
                    changed = True
                row.update(public, source=machine)
                dirty |= changed
            for key in list(active):
                row = active[key]
                if row["source"] != machine or key in seen:
                    continue
                if "missing_since" not in row:
                    row["missing_since"] = now
                    dirty = True
                elif now - row["missing_since"] >= GRACE:
                    row["stop"] = row.pop("missing_since")
                    history.append(active.pop(key))
                    dirty = True
        if dirty:
            del history[:-HISTORY_LIMIT]
            write_json(self.path, self.data)


DEMO = [
    {"machine": "demo", "name": "sample-build", "kind": "codex", "status": "working",
     "start": 1781260800},
    {"machine": "build-host", "name": "sample-review", "kind": "claude", "status": "done",
     "start": 1781260500, "stop": 1781260780},
]


def render(demo=False, limit=40):
    if demo:
        entries = DEMO
        now = 1781260860
    else:
        data = read_json(state_dir() / "agent-log.json", {"active": {}, "history": []})
        entries = sorted([*data["active"].values(), *data["history"]],
                         key=lambda row: row["start"], reverse=True)
        now = time.time()
    lines = ["PET PARTY / AGENT LOG",
             f"{'START (LOCAL)':17} {'DURATION':10} {'STATE':9} {'AGENT':24} MACHINE"]
    for row in entries[:limit]:
        start = dt.datetime.fromtimestamp(row["start"]).strftime("%m-%d %H:%M:%S")
        elapsed = max(0, int(row.get("stop", now) - row["start"]))
        duration = f"{elapsed // 3600:d}:{(elapsed // 60) % 60:02d}:{elapsed % 60:02d}"
        name = display_text(row["name"], 24)
        status = display_text(row["status"], 8)
        machine = display_text(row["machine"])
        lines.append(f"{start:17} {duration:10} {status:9} {name:24} {machine}")
    if not entries:
        lines.append("No observations yet. Run setup to start the agent log service.")
    return "\n".join(lines)


def service_logger():
    directory = state_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    handler = RotatingFileHandler(Path(directory) / "service.log", maxBytes=128_000,
                                  backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log = logging.getLogger("pet_party.service")
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    return log
