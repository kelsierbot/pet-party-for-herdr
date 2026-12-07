"""Create and launch user-selected model slots."""

from pathlib import Path
import re
from uuid import uuid4

from .agent_watch import forget_or_close, register
from .herdr import HerdrError
from .paths import config_dir, read_json


PLANS = {
    "claude": "Claude Code",
    "codex": "Codex / ChatGPT",
    "agy": "Antigravity",
    "opencode": "OpenCode",
}
JOBS = {
    "plan": "Plan a task",
    "code": "Implement a change",
    "web": "Build a web interface",
    "small": "Make a small change",
    "ops": "Check a local system",
    "ask": "Research a question",
}
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:+-]{0,99}")


def templates(models, scarce, allowed):
    slots = {}
    for job, description in JOBS.items():
        preferred = ([scarce, *[model for model in models if model != scarce]]
                     if scarce and job in allowed else [model for model in models if model != scarce])
        for number, (kind, model) in enumerate(preferred):
            argument = "-m" if kind in {"codex", "opencode"} else "--model"
            name = job if number == 0 else f"{job}-b{number}"
            slots[name] = {"kind": kind, "model": model, "args": [argument, model] if model else [],
                           "job": description}
    return slots


def launch(herdr, settings, slot, base=None, cwd=None, prompt=None):
    if "slots" not in settings.get("features", []):
        raise RuntimeError("Enable model slots in setup first.")
    entry = read_json(config_dir() / "slots.json", {}).get("slots", {}).get(slot)
    if not entry:
        raise RuntimeError("Unknown model slot. Run pet-party slot list.")
    if entry.get("kind") not in PLANS or not re.fullmatch(r"[a-zA-Z0-9][\w-]{0,40}", slot):
        raise RuntimeError("Invalid model slot.")
    arguments = entry.get("args", [])
    if not isinstance(arguments, list) or (arguments and (
            len(arguments) != 2 or arguments[0] not in {"-m", "--model"}
            or not MODEL_ID.fullmatch(arguments[1]))):
        raise RuntimeError("A slot can set only a model ID.")
    if not base:
        current = herdr.json("pane", "current")
        base = current["pane"]["pane_id"]
    flags = ["--cwd", str(Path(cwd).resolve())] if cwd else []
    pane = herdr.mutate("pane", "split", base, "--direction", "right", *flags)["pane"]
    name = f"{slot}@{uuid4().hex[:8]}"
    watch = "agent-watcher" in settings.get("features", [])
    path, row = register(pane, "agent", name=name, watch=watch)
    try:
        herdr.start_agent(name, entry["kind"], pane["pane_id"], arguments)
    except HerdrError:
        # A timed-out launch may have opened an interactive agent. Keep that pane.
        raise RuntimeError("Agent start failed. The new pane is open for inspection.") from None
    if prompt:
        rules = (config_dir() / "rules.txt").read_text(encoding="utf-8").strip()
        herdr.mutate("agent", "prompt", name, f"{rules}\n\nTask\n{prompt}")
    if not watch:
        forget_or_close(herdr, path, row, close=False)
    return name
