"""Registration for one supervised service per user."""

import getpass
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from .paths import atomic_write, state_dir

NAME = "pet-party"
LABEL = "dev.pet-party.service"
TASK = "Pet Party for Herdr"
CRON_START = b"# BEGIN Pet Party for Herdr"
CRON_END = b"# END Pet Party for Herdr"
SYSTEMD_MARK = "# Managed by Pet Party for Herdr"
MANAGERS = {"windows", "launchd", "systemd", "cron", "none"}


class ServiceError(RuntimeError):
    pass


def run(*args, data=None):
    try:
        return subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise ServiceError(f"Could not run {args[0]}.") from None


def launchd_domain():
    gui = f"gui/{os.getuid()}"
    return gui if not run("launchctl", "print", gui).returncode else f"user/{os.getuid()}"


def require(result, operation):
    if result.returncode:
        raise ServiceError(f"{operation} failed (exit {result.returncode}).")


def default_manager():
    if os.name == "nt":
        return "windows" if shutil.which("schtasks") else "none"
    if sys.platform == "darwin":
        return "launchd" if shutil.which("launchctl") else "none"
    if sys.platform.startswith("linux"):
        if shutil.which("systemctl") and not run(
                "systemctl", "--user", "show", "--property=Version").returncode:
            return "systemd"
        if shutil.which("crontab"):
            return "cron"
    return "none"


def supported_managers():
    return (("windows", "none") if os.name == "nt" else
            ("launchd", "none") if sys.platform == "darwin" else
            ("systemd", "cron", "none") if sys.platform.startswith("linux") else ("none",))


def unit_path(manager):
    if manager == "systemd":
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        return base / "systemd" / "user" / f"{NAME}.service"
    if manager == "launchd":
        return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    if manager == "windows":
        return state_dir() / "task.xml"
    return None


def systemd_quote(part):
    return '"' + part.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'


def validate_argv(argv):
    if not argv or any(not arg or any(ord(c) < 32 for c in arg) for arg in argv):
        raise ServiceError("The service command contains an invalid path or argument.")


def cron_command(argv):
    # crond treats unescaped percent signs as newlines, even inside shell quotes.
    return shlex.join(argv).replace("%", "\\%")


def cron_update(old, line, begin=CRON_START, finish=CRON_END):
    lines = old.splitlines(keepends=True)
    start = [i for i, row in enumerate(lines) if row.rstrip(b"\r\n") == begin]
    end = [i for i, row in enumerate(lines) if row.rstrip(b"\r\n") == finish]
    if start or end:
        if len(start) != 1 or len(end) != 1 or end[0] < start[0]:
            raise ServiceError("The managed cron block needs manual repair.")
        del lines[start[0]:end[0] + 1]
    preserved = b"".join(lines)
    if line is None:
        return preserved
    if preserved and not preserved.endswith(b"\n"):
        preserved += b"\n"
    return preserved + b"\n".join([begin, line.encode(), finish, b""])


def current_cron():
    result = run("crontab", "-l")
    if not result.returncode:
        return result.stdout
    if b"no crontab" in result.stderr.lower():
        return b""
    require(result, "Read crontab")


def task_user():
    account = os.environ.get("USERNAME") or getpass.getuser()
    domain = os.environ.get("USERDOMAIN")
    return escape(f"{domain}\\{account}" if domain else account)


def task_xml(argv):
    command, args = escape(argv[0]), escape(subprocess.list2cmdline(argv[1:]))
    user = task_user()
    return f'''<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Managed by Pet Party for Herdr</Description></RegistrationInfo>
  <Triggers><LogonTrigger><Enabled>true</Enabled><UserId>{user}</UserId></LogonTrigger></Triggers>
  <Principals><Principal id="Owner"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <RestartOnFailure><Interval>PT1M</Interval><Count>3</Count></RestartOnFailure>
  </Settings>
  <Actions Context="Owner"><Exec><Command>{command}</Command><Arguments>{args}</Arguments></Exec></Actions>
</Task>'''.encode("utf-16")


@dataclass(frozen=True)
class Service:
    manager: str
    argv: tuple

    def __post_init__(self):
        if self.manager not in MANAGERS:
            raise ServiceError("Unknown service manager.")
        if self.manager != "none":
            validate_argv(self.argv)

    def describe(self):
        spec = {
            "systemd": "systemd user unit pet-party.service",
            "launchd": "LaunchAgent dev.pet-party.service",
            "windows": "Task Scheduler logon task Pet Party for Herdr",
            "cron": "One marked cron block, each minute",
            "none": "Manual start with pet-party service",
        }[self.manager]
        return f"{spec} ({unit_path(self.manager)})" if unit_path(self.manager) else spec

    def content(self):
        if self.manager == "systemd":
            command = " ".join(map(systemd_quote, self.argv))
            return f"""{SYSTEMD_MARK}
[Unit]
Description=Pet Party for Herdr

[Service]
ExecStart={command}
Restart=on-failure
RestartSec=5s
UMask=0077

[Install]
WantedBy=default.target
""".encode()
        if self.manager == "launchd":
            return plistlib.dumps({"Label": LABEL, "ProgramArguments": list(self.argv),
                                   "RunAtLoad": True, "KeepAlive": {"SuccessfulExit": False}})
        if self.manager == "windows":
            return task_xml(self.argv)
        return None

    def ensure_owned(self, path, updating):
        if path and path.exists() and path.read_bytes() != self.content() and not updating:
            raise ServiceError("A service file with this name already exists.")
        if self.manager == "systemd":
            result = run("systemctl", "--user", "show", f"{NAME}.service",
                         "--property=FragmentPath", "--value")
            fragment = os.fsdecode(result.stdout.strip())
            if not result.returncode and fragment and Path(fragment).resolve() != path.resolve():
                raise ServiceError("A different systemd unit already uses the service name.")
        if self.manager == "windows" and not updating:
            if run("schtasks", "/Query", "/TN", TASK).returncode == 0:
                raise ServiceError("A scheduled task with this name already exists.")

    def cron_entry(self):
        return f"* * * * * {cron_command(self.argv)} --once >/dev/null 2>&1"

    def install(self, updating=False):
        path = unit_path(self.manager)
        self.ensure_owned(path, updating)
        if path:
            atomic_write(path, self.content())
        if self.manager == "systemd":
            require(run("systemctl", "--user", "daemon-reload"), "Reload systemd")
            require(run("systemctl", "--user", "enable", "--now", f"{NAME}.service"), "Enable service")
        elif self.manager == "launchd":
            require(run("launchctl", "bootstrap", launchd_domain(), str(path)),
                    "Load LaunchAgent")
        elif self.manager == "windows":
            require(run("schtasks", "/Create", "/TN", TASK, "/XML", str(path), "/F"), "Register task")
            require(run("schtasks", "/Run", "/TN", TASK), "Start task")
        elif self.manager == "cron":
            old = current_cron()
            if CRON_START in old.splitlines() and not updating:
                raise ServiceError("A cron block with this name already exists.")
            require(run("crontab", "-", data=cron_update(old, self.cron_entry())), "Write crontab")

    def remove(self, partial=False):
        path = unit_path(self.manager)
        if path and path.exists() and path.read_bytes() != self.content():
            raise ServiceError("The service file changed. Keep it or restore its original contents.")
        if self.manager == "systemd":
            if not path.exists():
                return
            self.ensure_owned(path, updating=True)
            result = run("systemctl", "--user", "disable", "--now", f"{NAME}.service")
            if not partial and path.exists():
                require(result, "Disable service")
            path.unlink(missing_ok=True)
            require(run("systemctl", "--user", "daemon-reload"), "Reload systemd")
        elif self.manager == "launchd":
            if not path.exists():
                return
            for domain in (f"gui/{os.getuid()}", f"user/{os.getuid()}"):
                label = f"{domain}/{LABEL}"
                if not run("launchctl", "print", label).returncode:
                    result = run("launchctl", "bootout", label)
                    if not partial:
                        require(result, "Unload LaunchAgent")
            path.unlink(missing_ok=True)
        elif self.manager == "windows":
            if not run("schtasks", "/Query", "/TN", TASK).returncode:
                if not path.exists():
                    raise ServiceError("The task registration has no Pet Party ownership file.")
                run("schtasks", "/End", "/TN", TASK)
                require(run("schtasks", "/Delete", "/TN", TASK, "/F"), "Remove task")
            path.unlink(missing_ok=True)
        elif self.manager == "cron":
            old = current_cron()
            clean = cron_update(old, None)
            if old != clean and cron_update(clean, self.cron_entry()) != old:
                raise ServiceError("The managed cron block changed. Review it before removal.")
            if old != clean:
                require(run("crontab", "-", data=clean), "Remove cron block")
