"""Read plan limits through public CLI commands or local usage records."""

import json
import math
import os
import subprocess
import time
from collections import deque
from datetime import datetime
from pathlib import Path

RESET_KEYS = ("resets_at", "resetsAt", "reset_at", "resetAt")
RESET_IN_KEYS = ("resets_in_seconds", "resetInSec", "resetsInSeconds")


def percent(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (ValueError, TypeError):
        return None
    return round(number, 1) if math.isfinite(number) and 0 <= number <= 100 else None


def reset_time(row, now=None):
    """Return the epoch second at which a limit window resets, or None."""
    if not isinstance(row, dict):
        return None
    now = time.time() if now is None else now
    for key in RESET_KEYS:
        value = row.get(key)
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, str):
            try:
                stamp = datetime.fromisoformat(value.strip().replace("Z", "+00:00")).timestamp()
            except ValueError:
                try:
                    stamp = float(value)
                except ValueError:
                    continue
        else:
            try:
                stamp = float(value)
            except (TypeError, ValueError):
                continue
        if math.isfinite(stamp) and stamp > 0:
            # Some providers send milliseconds.
            return round(stamp / 1000 if stamp > 1e11 else stamp)
    for key in RESET_IN_KEYS:
        value = row.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
            return round(now + value)
    return None


def note_reset(resets, window, row):
    if resets is not None and (stamp := reset_time(row)) is not None:
        resets[window] = stamp


def command(args, timeout=25, cap=256_000):
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if result.returncode or len(result.stdout) > cap:
        return ""
    return result.stdout.decode("utf-8", errors="replace")


def codex(root=None, resets=None):
    base = root or Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    try:
        files = [p for p in (base / "sessions").rglob("*.jsonl") if p.is_file() and not p.is_symlink()]
        files = sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)[:8]
    except OSError:
        return {}
    for path in files:
        try:
            if time.time() - path.stat().st_mtime > 7 * 86400:
                break
            with path.open("rb") as file:
                size = file.seek(0, 2)
                file.seek(max(0, size - 1024 * 1024))
                lines = deque(file, maxlen=150)
            for line in reversed(lines):
                if b'"rate_limits"' not in line:
                    continue
                record = json.loads(line).get("payload", {}).get("rate_limits")
                if isinstance(record, dict):
                    out = {}
                    for name in ("primary", "secondary"):
                        value = record.get(name)
                        if isinstance(value, dict) and (usage := percent(value.get("used_percent"))) is not None:
                            out[name] = usage
                            note_reset(resets, name, value)
                    if out:
                        return out
        except (OSError, ValueError, AttributeError):
            continue
    return {}


def claude_snapshot(data, resets=None):
    limits = data.get("rate_limits", {}) if isinstance(data, dict) else {}
    if not isinstance(limits, dict):
        return {}
    out = {}
    for name in ("five_hour", "seven_day"):
        row = limits.get(name)
        if isinstance(row, dict) and (usage := percent(row.get("used_percentage"))) is not None:
            out[name] = usage
            note_reset(resets, name, row)
    return out


def antigravity(text):
    usage = {}
    for line in text.splitlines():
        columns = line.split("\t")
        if len(columns) >= 4:
            window = "weekly" if columns[1].startswith("Weekly") else "rolling"
            remaining = percent(columns[2].strip().rstrip("%"))
            if remaining is not None:
                usage[window] = max(usage.get(window, 0), round(100 - remaining, 1))
    return usage


def opencode(text, resets=None):
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    if isinstance(data.get("limits"), dict):
        data = data["limits"]
    out = {}
    for window in ("rolling", "weekly", "monthly", "rollingUsage", "weeklyUsage", "monthlyUsage"):
        row = data.get(window)
        if not isinstance(row, dict):
            continue
        remaining = row.get("remainingPercent")
        usage = percent(row.get("usedPercent"))
        if usage is None and (left := percent(remaining)) is not None:
            usage = round(100 - left, 1)
        if usage is None:
            try:
                usage = percent(float(row["used"]) / float(row["limit"]) * 100)
            except (KeyError, ValueError, TypeError, ZeroDivisionError):
                continue
        if usage is not None:
            out[window.removesuffix("Usage")] = usage
            note_reset(resets, window.removesuffix("Usage"), row)
    return out
