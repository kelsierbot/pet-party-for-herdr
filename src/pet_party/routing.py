"""Skip model slots whose plan limit is full and remember the preferred model.

Each job has a first slot (``code``) and backups (``code-b1``, ``code-b2``...).
The router walks them in order and uses the first slot whose plan has room.
When it skips a slot, it records that slot as ``preferred`` next to the slot
in use, with the reason and the reset time. A one-shot re-run at each reset
time + 5 minutes brings the preferred model back the same day.
"""

import re
import time

from .limits import collect
from .paths import config_dir, read_json, state_dir, write_json
from .slots import PLANS

GRACE = 300            # re-run 5 minutes after a reset
STALE = 3600           # a skip with no known reset time expires after this
BACKUP = re.compile(r"(.+)-b(\d+)")
WINDOW_NAMES = {"five_hour": "5-hour", "seven_day": "weekly", "primary": "short-window",
                "secondary": "weekly", "rolling": "rolling", "weekly": "weekly", "monthly": "monthly"}
DIM, CLEAR = "\x1b[2;9m", "\x1b[0m"


def route_path():
    return state_dir() / "route.json"


def groups(slots):
    """Map each job to its slot names: first slot, then backups in order."""
    jobs = {}
    for name in slots:
        match = BACKUP.fullmatch(name)
        base, order = (match.group(1), int(match.group(2))) if match else (name, 0)
        jobs.setdefault(base, []).append((order, name))
    return {base: [name for _, name in sorted(rows)] for base, rows in jobs.items()}


def plan_status(plan, readings, resets, full_at, now):
    """Return (reason, back_at) when a plan limit is full, else None."""
    full = [(window, value) for window, value in (readings.get(plan) or {}).items()
            if isinstance(value, (int, float)) and value >= full_at]
    if not full:
        return None
    known = [(resets.get(plan) or {}).get(window) for window, _ in full]
    back = max(known) if all(isinstance(stamp, (int, float)) and stamp > now for stamp in known) else None
    labels = ", ".join(WINDOW_NAMES.get(window, window.replace("_", " ")) for window, _ in full)
    return f"{PLANS.get(plan, plan)} {labels} limit full", back


def describe(slot, entry, status):
    reason, back = status
    return {"slot": slot, "model": entry.get("model") or "default", "plan": PLANS.get(entry.get("kind"), "?"),
            "reason": reason, "back_at": back}


def route(slots, readings, resets, full_at=100, now=None):
    """Pick the slot in use for each job. Record every skipped slot."""
    now = time.time() if now is None else now
    jobs = {}
    for job, names in groups(slots).items():
        skipped, in_use = [], None
        for name in names:
            status = plan_status(slots[name].get("kind"), readings, resets, full_at, now)
            if status is None:
                in_use = name
                break
            skipped.append(describe(name, slots[name], status))
        row = {"slots": names, "in_use": in_use}
        if in_use:
            row["model"] = slots[in_use].get("model") or "default"
            row["plan"] = PLANS.get(slots[in_use].get("kind"), "?")
        if skipped:
            row["preferred"] = skipped[0]
            row["skipped"] = skipped
        jobs[job] = row
    return jobs


def reruns(jobs, now=None):
    """Return the sorted epoch times for one-shot re-runs: each reset + GRACE."""
    now = time.time() if now is None else now
    times = {int(skip["back_at"]) + GRACE for row in jobs.values() for skip in row.get("skipped", [])
             if isinstance(skip.get("back_at"), (int, float)) and skip["back_at"] + GRACE > now}
    return sorted(times)


def record(settings, herdr=None, now=None, source=None):
    """Read limits, route every job, and save the result."""
    features = settings.get("features", [])
    if "slots" not in features or "limits" not in features:
        raise RuntimeError("Enable model slots and plan limits in setup first.")
    now = time.time() if now is None else now
    slots = read_json(config_dir() / "slots.json", {}).get("slots", {})
    resets = {}
    readings = source(resets) if source else collect(settings, herdr, resets)
    jobs = route(slots, readings, resets, settings.get("limit_full_at", 100), now)
    state = {"time": now, "jobs": jobs, "reruns": reruns(jobs, now)}
    write_json(route_path(), state)
    return state


def load(now=None):
    """Return the saved route with expired skips removed."""
    now = time.time() if now is None else now
    state = read_json(route_path(), None)
    if not isinstance(state, dict) or not isinstance(state.get("jobs"), dict):
        return None
    for row in state["jobs"].values():
        live = [skip for skip in row.get("skipped", []) if active(skip, state.get("time", 0), now)]
        if live:
            row["skipped"], row["preferred"] = live, live[0]
        else:
            row.pop("skipped", None)
            row.pop("preferred", None)
    return state


def active(skip, routed_at, now):
    back = skip.get("back_at")
    if isinstance(back, (int, float)):
        return now < back
    return now - routed_at < STALE


def resolve(slot, state=None, now=None):
    """Return (slot to start, skip record or None). Follow the route only for a skipped slot."""
    state = load(now) if state is None else state
    if not state:
        return slot, None
    for row in state["jobs"].values():
        for skip in row.get("skipped", []):
            if skip["slot"] == slot and row.get("in_use"):
                return row["in_use"], skip
    return slot, None


def when(stamp, now=None):
    if not isinstance(stamp, (int, float)):
        return "unknown"
    now = time.time() if now is None else now
    local, today = time.localtime(stamp), time.localtime(now)
    same_day = local[:3] == today[:3]
    return time.strftime("%H:%M" if same_day else "%a %H:%M", local)


def skip_text(skip, in_use, style=False, now=None):
    name = f"{skip['model']} ({skip['plan']})"
    if style:
        name = f"{DIM}{name}{CLEAR}"
    else:
        name = f"[skipped] {name}"
    back = f"back {when(skip.get('back_at'), now)}" if skip.get("back_at") else "back after its reset"
    use = f"in use now: {in_use}" if in_use else "no slot has room"
    return f"{name}  limit full, {back}  {use}"


def render(state, style=False, now=None):
    lines = ["ROUTE (preferred model, then the model in use now)"]
    if not state or not state.get("jobs"):
        return "\n".join([*lines, "No route yet. Run pet-party route."])
    width = max(len(job) for job in state["jobs"])
    for job, row in sorted(state["jobs"].items()):
        in_use = f"{row['model']} ({row['plan']})" if row.get("in_use") else None
        if row.get("preferred"):
            lines.append(f"{job:<{width}}  {skip_text(row['preferred'], in_use, style, now)}")
        else:
            lines.append(f"{job:<{width}}  {in_use or 'no slot'}")
    if state.get("reruns"):
        lines.append("Re-run at: " + ", ".join(when(stamp, now) for stamp in state["reruns"]))
    return "\n".join(lines)


def due(state, now=None):
    """True when a planned re-run time has passed since the last route."""
    now = time.time() if now is None else now
    if not state:
        return False
    return any(state.get("time", 0) < stamp <= now for stamp in state.get("reruns", []))


def route_argv(settings):
    """The service command with route in place of service."""
    argv = list(settings.get("service_argv", []))
    if "service" not in argv:
        return []
    argv[argv.index("service")] = "route"
    return argv


def refresh(settings, herdr=None, schedule=True, now=None, source=None):
    """Route now and plan the re-runs. Return (state, scheduled rows)."""
    from . import reruns
    before = read_json(route_path(), {}) or {}
    state = record(settings, herdr, now, source)
    rows = []
    if schedule and state["reruns"] and state["reruns"] != before.get("reruns"):
        rows = reruns.schedule(settings.get("manager", "none"), route_argv(settings), state["reruns"], now)
    elif schedule and settings.get("manager") == "launchd":
        reruns.cleanup_launchd(now)
    return state, rows


def service_step(settings, herdr=None, now=None, every=900):
    """Called by the service each minute: route when a re-run is due or the route is old."""
    now = time.time() if now is None else now
    state = read_json(route_path(), None)
    if not isinstance(state, dict) or due(state, now) or now - state.get("time", 0) >= every:
        return refresh(settings, herdr, now=now)[0]
    return state
