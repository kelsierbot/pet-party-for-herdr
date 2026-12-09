"""Opt-in experimental plan meters."""

import json
import sys
import time

from .machine_watch import TARGET
from .paths import read_json, state_dir, write_json
from .providers import usage
from .slots import PLANS

WINDOWS = {"primary", "secondary", "five_hour", "seven_day", "weekly", "monthly", "rolling"}
DEMO = {"claude": {"five_hour": 100, "seven_day": 42}, "codex": {"primary": 13, "secondary": 55}}
DEMO_SLOTS = {"plan": {"kind": "claude", "model": "big-model"}, "plan-b1": {"kind": "codex", "model": "mid-model"},
              "code": {"kind": "codex", "model": "mid-model"}, "code-b1": {"kind": "claude", "model": "big-model"}}


def demo_route(now=None):
    from .routing import reruns, route
    now = time.time() if now is None else now
    resets = {"claude": {"five_hour": now + 2 * 3600}}
    jobs = route(DEMO_SLOTS, DEMO, resets, now=now)
    return {"time": now, "jobs": jobs, "reruns": reruns(jobs, now)}


def clean_resets(data, plan_names):
    """Keep only epoch reset times for known plans and windows."""
    out = {}
    if not isinstance(data, dict):
        return out
    for name in plan_names:
        row = data.get(name)
        if isinstance(row, dict):
            kept = {window: int(value) for window, value in row.items()
                    if window in WINDOWS and isinstance(value, (int, float)) and not isinstance(value, bool)
                    and 0 < value < 1e11}
            if kept:
                out[name] = kept
    return out


def collect(settings, herdr=None, resets=None):
    """Return {plan: {window: used percent}}. Fill resets with {plan: {window: epoch}}."""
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
        if resets is not None and isinstance(result, dict):
            resets.update(clean_resets(result.get("_resets"), plan_names))
        return {name: {key: value for key, item in result.get(name, {}).items()
                       if key in WINDOWS and (value := usage.percent(item)) is not None}
                for name in plan_names if isinstance(result, dict) and isinstance(result.get(name), dict)}
    readings, found = {}, {}
    for name in plan_names:
        found[name] = {}
        if name == "codex":
            readings[name] = usage.codex(resets=found[name])
        elif name == "claude":
            record = read_json(state_dir() / "claude-usage.json", {})
            fresh = time.time() - record.get("time", 0) < 3600
            readings[name] = record.get("windows", {}) if fresh else {}
            found[name] = record.get("resets", {}) if fresh else {}
        elif name == "agy":
            readings[name] = usage.antigravity(usage.command(["agy", "usage"]))
        elif name == "opencode":
            readings[name] = usage.opencode(usage.command(["opencode", "api", "experimental.usage.limits"]),
                                            resets=found[name])
    if resets is not None:
        resets.update(clean_resets(found, plan_names))
    return readings


def capture(settings):
    if "limits" not in settings.get("features", []) or "claude" not in settings.get("plans", {}):
        raise RuntimeError("Enable the Claude Code limit meter in setup first.")
    data = sys.stdin.buffer.read(128_001)
    if len(data) > 128_000:
        raise RuntimeError("Usage input exceeds the size limit.")
    resets = {}
    meters = usage.claude_snapshot(json.loads(data), resets)
    if meters:
        write_json(state_dir() / "claude-usage.json",
                   {"time": time.time(), "windows": meters, "resets": resets})


def render(readings, route=None, style=False):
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
    if route:
        from .routing import render as render_route
        lines += ["", render_route(route, style=style)]
    return "\n".join(lines)
