"""Opt-in experimental plan meters."""

import json
import sys
import time

from .machine_watch import TARGET
from .paths import read_json, state_dir, write_json
from .providers import usage
from .slots import PLANS


WINDOWS = {"primary", "secondary", "five_hour", "seven_day", "weekly", "monthly", "rolling"}
DEMO = {"claude": {"five_hour": 20, "seven_day": 42}, "codex": {"primary": 13, "secondary": 55}}


def collect(settings, herdr=None):
    if "limits" not in settings.get("features", []):
        raise RuntimeError("Enable experimental plan limits in setup first.")
    plan_names = [name for name in settings.get("plans", {}) if name in PLANS]
    collector = settings.get("limits_collector")
    if collector and herdr:
        result = {}
        row = next((machine for machine in herdr.machines() if machine["id"] == collector), None)
        if row and row.get("enabled") and TARGET.fullmatch(row.get("target") or ""):
            text = usage.command(["ssh", "-n", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                                  "-o", "ConnectTimeout=5", "--", row["target"],
                                  "pet-party", "limits", "--json", "--local"], timeout=15)
            try:
                result = json.loads(text)
            except ValueError:
                pass
        return {name: {key: value for key, item in result.get(name, {}).items()
                       if key in WINDOWS and (value := usage.percent(item)) is not None}
                for name in plan_names if isinstance(result, dict) and isinstance(result.get(name), dict)}
    readings = {}
    for name in plan_names:
        if name == "codex":
            readings[name] = usage.codex()
        elif name == "claude":
            record = read_json(state_dir() / "claude-usage.json", {})
            readings[name] = record.get("windows", {}) if time.time() - record.get("time", 0) < 3600 else {}
        elif name == "agy":
            readings[name] = usage.antigravity(usage.command(["agy", "usage"]))
        elif name == "opencode":
            readings[name] = usage.opencode(usage.command(["opencode", "api", "experimental.usage.limits"]))
    return readings


def capture(settings):
    if "limits" not in settings.get("features", []) or "claude" not in settings.get("plans", {}):
        raise RuntimeError("Enable the Claude Code limit meter in setup first.")
    data = sys.stdin.buffer.read(128_001)
    if len(data) > 128_000:
        raise RuntimeError("Usage input exceeds the size limit.")
    meters = usage.claude_snapshot(json.loads(data))
    if meters:
        write_json(state_dir() / "claude-usage.json", {"time": time.time(), "windows": meters})


def render(readings):
    lines = ["PET PARTY / PLAN LIMITS (EXPERIMENTAL)"]
    for name, windows in readings.items():
        meters = []
        for window, value in windows.items():
            if window in WINDOWS and (number := usage.percent(value)) is not None:
                fill = round(number / 10)
                meters.append(f"{window.replace('_', ' ')} [{'#' * fill}{'.' * (10-fill)}] {number:g}%")
        lines.append(f"{PLANS[name]}   " + ("  ".join(meters) if meters else "no recent usage data"))
    if not readings:
        lines.append("No usage data. Check setup and the selected collector.")
    return "\n".join(lines)
