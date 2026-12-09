"""One-shot router re-runs at limit reset times.

Linux: a transient systemd user timer (systemd-run --on-calendar).
macOS: a LaunchAgent with one calendar time; the next route run removes it.
Windows: a Task Scheduler task with a time trigger that deletes itself.
Cron or manual service: the Pet Party service runs the route when a saved
re-run time passes (it checks each minute), so no extra job is needed.
"""

import os
import plistlib
import re
import time
from pathlib import Path
from xml.sax.saxutils import escape

from .paths import atomic_write, state_dir
from .services import LABEL, TASK, launchd_domain, run, task_user, validate_argv

PREFIX = "pet-party-route"
ROUTE_LABEL = f"{LABEL}.route"


def stamp_id(stamp):
    return time.strftime("%Y%m%d%H%M", time.localtime(stamp))


def launchd_dir():
    return Path.home() / "Library" / "LaunchAgents"


def launchd_job(argv, stamp):
    local = time.localtime(stamp)
    return plistlib.dumps({
        "Label": f"{ROUTE_LABEL}.{stamp_id(stamp)}",
        "ProgramArguments": list(argv),
        "StartCalendarInterval": {"Month": local.tm_mon, "Day": local.tm_mday,
                                  "Hour": local.tm_hour, "Minute": local.tm_min},
    })


def task_xml(argv, stamp):
    import subprocess
    start = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(stamp))
    end = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(stamp + 3600))
    command, args = escape(argv[0]), escape(subprocess.list2cmdline(argv[1:]))
    return f'''<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Managed by Pet Party for Herdr: one router re-run</Description></RegistrationInfo>
  <Triggers><TimeTrigger><StartBoundary>{start}</StartBoundary><EndBoundary>{end}</EndBoundary><Enabled>true</Enabled></TimeTrigger></Triggers>
  <Principals><Principal id="Owner"><UserId>{task_user()}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <DeleteExpiredTaskAfter>PT0S</DeleteExpiredTaskAfter>
    <ExecutionTimeLimit>PT10M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Owner"><Exec><Command>{command}</Command><Arguments>{args}</Arguments></Exec></Actions>
</Task>'''.encode("utf-16")


def cleanup_launchd(now=None):
    """Remove route LaunchAgents whose time has passed."""
    now = time.time() if now is None else now
    folder = launchd_dir()
    if not folder.is_dir():
        return []
    removed = []
    for path in folder.glob(f"{ROUTE_LABEL}.*.plist"):
        match = re.fullmatch(re.escape(ROUTE_LABEL) + r"\.(\d{12})\.plist", path.name)
        if not match or time.mktime(time.strptime(match.group(1), "%Y%m%d%H%M")) > now:
            continue
        label = path.name.removesuffix(".plist")
        if os.name != "nt" and not run("launchctl", "print", f"{launchd_domain()}/{label}").returncode:
            run("launchctl", "bootout", f"{launchd_domain()}/{label}")
        path.unlink(missing_ok=True)
        removed.append(label)
    return removed


def schedule(manager, argv, stamps, now=None):
    """Plan one re-run per time. Return (time, method, ok) rows."""
    now = time.time() if now is None else now
    argv = tuple(argv)
    if manager in {"systemd", "launchd", "windows"}:
        validate_argv(argv)
    if manager == "launchd":
        cleanup_launchd(now)
    rows = []
    for stamp in stamps:
        if stamp <= now:
            continue
        key = stamp_id(stamp)
        if manager == "systemd":
            unit = f"{PREFIX}-{key}"
            for suffix in ("timer", "service"):
                run("systemctl", "--user", "stop", f"{unit}.{suffix}")
            calendar = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp))
            result = run("systemd-run", "--user", f"--on-calendar={calendar}", f"--unit={unit}",
                         "--collect", "--quiet", "--", *argv)
            rows.append((stamp, f"systemd timer {unit}", not result.returncode))
        elif manager == "launchd":
            label = f"{ROUTE_LABEL}.{key}"
            path = launchd_dir() / f"{label}.plist"
            domain = launchd_domain()
            if not run("launchctl", "print", f"{domain}/{label}").returncode:
                run("launchctl", "bootout", f"{domain}/{label}")
            atomic_write(path, launchd_job(argv, stamp))
            result = run("launchctl", "bootstrap", domain, str(path))
            rows.append((stamp, f"LaunchAgent {label}", not result.returncode))
        elif manager == "windows":
            name = f"{TASK} route {key}"
            path = state_dir() / f"route-{key}.xml"
            atomic_write(path, task_xml(argv, stamp))
            try:
                result = run("schtasks", "/Create", "/TN", name, "/XML", str(path), "/F")
            finally:
                path.unlink(missing_ok=True)
            rows.append((stamp, f"scheduled task {name}", not result.returncode))
        else:
            rows.append((stamp, "service check each minute", True))
    return rows
