"""Opt-in daily updates for the AI command-line tools on this machine.

Each tool gets only its official update command. A tool that updates itself is
left alone. A tool is skipped while one of its agents works in Herdr. Its idle
processes get TERM before the update, never KILL. Herdr is never updated.
"""

import logging
import os
import plistlib
import re
import shlex
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .herdr import HerdrError
from .paths import atomic_write, state_dir
from .services import (
    LABEL,
    NAME,
    SYSTEMD_MARK,
    ServiceError,
    cron_command,
    cron_update,
    current_cron,
    launchd_domain,
    require,
    systemd_quote,
    unit_path,
    validate_argv,
)
from .services import (
    run as service_run,
)

DEFAULT_TIME = "04:30"
UNIT = f"{NAME}-tool-updates"
JOB_LABEL = f"{LABEL}.tool-updates"
CRON_START = b"# BEGIN Pet Party for Herdr tool updates"
CRON_END = b"# END Pet Party for Herdr tool updates"
MANAGERS = ("systemd", "launchd", "cron")
LOG_NAME = "tool-updates.log"
RESTING = {"idle", "done"}
TERM_WAIT = 10
COMMAND_TIMEOUT = 900
VERSION = re.compile(r"(?:^|\s)v?(\d+\.\d+\.\d+(?:[-+][\w.-]+)?)(?=\s|$)")
CLOCK = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")


@dataclass(frozen=True)
class Tool:
    name: str
    npm: str
    brew: tuple
    processes: tuple


# The Herdr agent kind is also the executable name. Herdr has no entry here.
TOOLS = {
    "claude": Tool("Claude Code", "@anthropic-ai/claude-code", ("claude-code",), ("claude",)),
    "codex": Tool("Codex", "@openai/codex", ("codex",), ("codex", "codex-code-mode-host")),
    "agy": Tool("Antigravity CLI", "", (), ("agy",)),
    "opencode": Tool("OpenCode", "opencode-ai", ("opencode",), ("opencode",)),
}


@dataclass(frozen=True)
class Install:
    kind: str
    executable: str
    method: str
    command: tuple = ()
    reason: str = ""
    stop: bool = True
    package: str = ""
    prefix: str = ""

    @property
    def name(self):
        return TOOLS[self.kind].name


def supported():
    """Windows has no TERM signal, so this part has no safe way to close idle sessions there."""
    return os.name != "nt"


def claude_updates_itself(home):
    if os.environ.get("DISABLE_AUTOUPDATER", "0") not in {"", "0"}:
        return False
    try:
        text = (home / ".claude" / "settings.json").read_text(encoding="utf-8")
    except OSError:
        return True
    return not re.search(r'"DISABLE_AUTOUPDATER"\s*:\s*"?(?:1|true)\b', text)


def opencode_updates_itself(home):
    base = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "opencode"
    for name in ("opencode.json", "opencode.jsonc"):
        try:
            if re.search(r'"autoupdate"\s*:\s*true\b', (base / name).read_text(encoding="utf-8")):
                return True
        except OSError:
            continue
    return False


def detect(kind, path=None, home=None):
    """Return how one tool is installed and its update command, or None when it is missing."""
    tool = TOOLS[kind]
    home = Path(home or Path.home())
    found = shutil.which(kind, path=path)
    if not found:
        return None
    real = Path(os.path.realpath(found))
    parts = real.parts

    def result(method, command=(), reason="", **extra):
        return Install(kind, found, method, tuple(command), reason, **extra)

    if kind == "agy":
        return result("native installer", reason="It updates itself.")
    if kind == "opencode" and opencode_updates_itself(home):
        return result("own updater", reason="It updates itself (autoupdate is on).")
    package = tuple(tool.npm.split("/"))
    for index in range(len(parts) - len(package)):
        if tool.npm and parts[index] == "node_modules" and parts[index + 1:index + 1 + len(package)] == package:
            if index < 2 or parts[index - 1] != "lib":
                break
            prefix = Path(*parts[:index - 1])
            npm = prefix / "bin" / "npm"
            npm = str(npm) if npm.is_file() else shutil.which("npm", path=path)
            if not npm:
                return result("npm", reason="npm is missing from PATH.")
            return result("npm", (npm, "install", "--global", f"{tool.npm}@latest"),
                          package=tool.npm, prefix=str(prefix))
    for folder, flag, label in (("Cellar", "--formula", "Homebrew"), ("Caskroom", "--cask", "Homebrew cask")):
        if folder in parts[:-1]:
            index = parts.index(folder)
            package = parts[index + 1]
            brew = Path(*parts[:index]) / "bin" / "brew"
            if package not in tool.brew or not brew.is_file():
                break
            return result(label, (str(brew), "upgrade", flag, package), package=package,
                          prefix=str(Path(*parts[:index])))
    if kind == "claude" and home / ".local" / "share" / "claude" / "versions" in real.parents:
        if claude_updates_itself(home):
            return result("native installer", reason="It updates itself.")
        return result("native installer", (found, "update"), stop=False)
    if kind == "opencode" and real.parent == home / ".opencode" / "bin":
        return result("install script", (found, "upgrade"))
    return result("unknown", reason="The install method is not recognized. Update it by hand.")


def detect_all(path=None, home=None):
    return [install for kind in TOOLS if (install := detect(kind, path, home))]


def summary(installs):
    """One wizard line: which tools the job would update and which it leaves alone."""
    update = [f"{i.name} ({i.method})" for i in installs if i.command]
    leave = [i.name for i in installs if not i.command]
    text = "Found: " + (", ".join(update) or "no tool that needs this job") + "."
    return text + (f" Left alone: {', '.join(leave)}." if leave else "")


def version(executable):
    try:
        output = subprocess.run([executable, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    match = VERSION.search(output.stdout.decode("utf-8", errors="replace")) if not output.returncode else None
    return match[1] if match else None


def processes(names):
    """Return {pid: command} for this user's processes with one of these names.

    This process and its parents are never in the result. An ended process that
    waits for its parent (a zombie) holds no program file, so it is left out.
    """
    listing = subprocess.run(["ps", "-U", str(os.getuid()), "-o", "pid=", "-o", "ppid=", "-o", "stat=",
                              "-o", "comm="],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=15, check=True).stdout.decode("utf-8", errors="replace")
    rows = {}
    for line in listing.splitlines():
        fields = line.split(None, 3)
        if len(fields) == 4 and fields[0].isdigit() and fields[1].isdigit():
            rows[int(fields[0])] = (int(fields[1]), "" if fields[2].startswith("Z") else fields[3].strip())
    family, pid = set(), os.getpid()
    while pid in rows and pid not in family:
        family.add(pid)
        pid = rows[pid][0]
    family.add(os.getpid())
    # Linux cuts the process name at 15 characters.
    wanted = {name[:15] for name in names}
    return {pid: command for pid, (_, command) in rows.items()
            if pid not in family and os.path.basename(command)[:15] in wanted}


def busy_agents(herdr, kind):
    """Count this tool's local agents that are not at rest. None when Herdr does not answer."""
    try:
        agents = herdr.agents()
        return sum(1 for agent in agents
                   if agent.get("agent") == kind and agent.get("agent_status") not in RESTING)
    except (HerdrError, AttributeError, KeyError, TypeError):
        return None


def stop_idle(install, found, log, dry_run):
    """Send TERM to the tool's processes and wait. KILL is never sent."""
    names = TOOLS[install.kind].processes
    for pid, command in found.items():
        log(f"{install.name}: {'would stop' if dry_run else 'stop'} idle process {pid} "
            f"({os.path.basename(command)})")
    if dry_run:
        return True
    for pid in found:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            continue
    deadline = time.monotonic() + TERM_WAIT
    while True:
        left = processes(names)
        if not left:
            return True
        if time.monotonic() >= deadline:
            break
        time.sleep(1)
    log(f"{install.name}: skip. These processes did not exit after TERM: "
        + " ".join(map(str, sorted(left))))
    return False


def clear_to_update(install, herdr, log, dry_run=False):
    """True when no process of the tool is left that the update could break."""
    try:
        found = processes(TOOLS[install.kind].processes)
    except (OSError, subprocess.SubprocessError):
        log(f"{install.name}: skip. The process check failed.")
        return False
    if not found:
        return True
    busy = busy_agents(herdr, install.kind)
    if busy is None:
        log(f"{install.name}: skip. A process is active and Herdr did not answer. "
            "The next scheduled run tries again.")
        return False
    if busy:
        log(f"{install.name}: skip. {busy} agent(s) of this tool are not idle in Herdr. "
            "The next scheduled run tries again.")
        return False
    log(f"{install.name}: no agent of this tool works. Idle processes stop before the update.")
    try:
        return stop_idle(install, found, log, dry_run)
    except (OSError, subprocess.SubprocessError):
        log(f"{install.name}: skip. The process check failed.")
        return False


def command_env(command):
    env = dict(os.environ)
    folder = os.path.dirname(command[0])
    env["PATH"] = os.pathsep.join(filter(None, [folder, env.get("PATH") or os.defpath]))
    env.update({
        "CI": "1", "NONINTERACTIVE": "1", "npm_config_yes": "true", "npm_config_update_notifier": "false",
        "HOMEBREW_NO_AUTO_UPDATE": "1", "HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK": "1",
        "HOMEBREW_NO_INSTALL_CLEANUP": "1", "HOMEBREW_NO_SUDO": "1", "HOMEBREW_NO_ANALYTICS": "1",
        "HOMEBREW_NO_COLOR": "1",
    })
    return env


def execute(command, env=None, timeout=COMMAND_TIMEOUT):
    """Run one update command without a terminal. Return (exit status or None, output)."""
    try:
        child = subprocess.Popen(list(command), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, env=env or command_env(command))
    except OSError:
        return None, ""
    try:
        output, _ = child.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        child.terminate()
        try:
            child.communicate(timeout=TERM_WAIT)
        except subprocess.TimeoutExpired:
            pass
        return None, ""
    return child.returncode, output.decode("utf-8", errors="replace")


def npm_ready(install, old, log):
    """Check the npm prefix and the registry. False ends this tool's run without an update."""
    npm = install.command[0]
    status, output = execute((npm, "prefix", "--global"), timeout=60)
    if status or os.path.realpath(output.strip()) != os.path.realpath(install.prefix):
        log(f"{install.name}: skip. The package belongs to another npm prefix.")
        return False
    if not os.access(Path(install.prefix) / "lib" / "node_modules", os.W_OK):
        log(f"{install.name}: skip. The npm folder needs administrator rights.")
        return False
    status, output = execute((npm, "view", install.package, "version"), timeout=120)
    if status:
        log(f"{install.name}: skip. npm could not read the latest version.")
        return False
    if output.strip() == old:
        log(f"{install.name}: {old} -> {old} (up to date)")
        return False
    return True


def brew_ready(install, old, log):
    """Preview the upgrade. Continue only when Homebrew plans to change this package alone."""
    brew, _, flag, package = install.command
    env = {**command_env(install.command), "HOMEBREW_FORCE_API_AUTO_UPDATE": "1"}
    env.pop("HOMEBREW_NO_AUTO_UPDATE")
    status, plan = execute((brew, "upgrade", "--dry-run", flag, package), env=env, timeout=300)
    if status:
        log(f"{install.name}: skip. Homebrew could not verify the upgrade plan.")
        return False
    if re.search(r"(?im)Would (?:install|upgrade).*depend|would build from source|^==>.*(?:migrat|reinstall)", plan):
        log(f"{install.name}: skip. Homebrew plans more package changes or a source build.")
        return False
    if not re.search(r"(?m)^(?:\S+/)?" + re.escape(package) + r"\s+\d", plan):
        if re.search(re.escape(package) + r".*(?:already installed|up.to.date|latest version)", plan, re.I) \
                or not plan.strip():
            log(f"{install.name}: {old} -> {old} (up to date)")
        else:
            log(f"{install.name}: skip. Homebrew did not show an upgrade of this package alone.")
        return False
    return True


def update_tool(install, herdr, log, dry_run=False):
    """Update one tool. Return False only when an update was tried and failed."""
    name = install.name
    if not install.command:
        log(f"{name}: skip. {install.reason}")
        return True
    if dry_run:
        log(f"{name}: installed with {install.method}. Planned command: {shlex.join(install.command)}")
        if install.stop:
            clear_to_update(install, herdr, log, dry_run=True)
        return True
    old = version(install.executable)
    if not old:
        log(f"{name}: cannot read the installed version.")
        return False
    if install.method == "npm" and not npm_ready(install, old, log):
        return True
    if install.method.startswith("Homebrew") and not brew_ready(install, old, log):
        return True
    if install.stop and not clear_to_update(install, herdr, log):
        return True
    status, _ = execute(install.command)
    new = version(install.executable) or "unknown"
    outcome = "timed out or did not start" if status is None else f"exit {status}"
    log(f"{name}: {old} -> {new} ({install.method}, {outcome})")
    return status == 0 and new != "unknown"


def file_logger():
    directory = state_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    handler = RotatingFileHandler(directory / LOG_NAME, maxBytes=128_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log = logging.getLogger("pet_party.tool_updates")
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    return log.info


def run(herdr, settings, dry_run=False, log=None):
    """Update every found tool once. A dry run prints the plan and changes nothing."""
    if not supported():
        raise RuntimeError("Daily tool updates are not available on Windows.")
    if not dry_run and not settings.get("tool_updates"):
        raise RuntimeError("Turn on daily tool updates in setup first.")
    os.environ["PATH"] = herdr.env.get("PATH") or os.environ.get("PATH") or os.defpath
    if dry_run:
        log = log or print
        log("Dry run. No process stops and no update runs.")
    else:
        log = log or file_logger()
    installs = detect_all()
    if not installs:
        log("No supported AI command-line tool is on PATH.")
    ok = True
    for install in installs:
        ok = update_tool(install, herdr, log, dry_run) and ok
    return ok


def clock(text):
    match = CLOCK.fullmatch(str(text).strip())
    if not match:
        raise ValueError("Enter a time as HH:MM in 24-hour form.")
    return int(match[1]), int(match[2])


@dataclass(frozen=True)
class Timer:
    """One daily start of the update job with the user's service manager."""
    manager: str
    argv: tuple
    at: str = DEFAULT_TIME

    def __post_init__(self):
        if self.manager in MANAGERS:
            validate_argv(self.argv)
            clock(self.at)

    @property
    def scheduled(self):
        return self.manager in MANAGERS

    def paths(self):
        if self.manager == "systemd":
            folder = unit_path("systemd").parent
            return [folder / f"{UNIT}.service", folder / f"{UNIT}.timer"]
        if self.manager == "launchd":
            return [unit_path("launchd").with_name(f"{JOB_LABEL}.plist")]
        return []

    def describe(self):
        if self.manager == "systemd":
            return f"systemd user timer {UNIT}.timer, each day at {self.at}"
        if self.manager == "launchd":
            return f"LaunchAgent {JOB_LABEL}, each day at {self.at}"
        if self.manager == "cron":
            return f"One marked cron block, each day at {self.at}"
        return "No schedule. Start it with pet-party tool-updates run"

    def contents(self):
        hour, minute = clock(self.at)
        if self.manager == "systemd":
            command = " ".join(map(systemd_quote, self.argv))
            service = f"""{SYSTEMD_MARK}
[Unit]
Description=Pet Party for Herdr daily tool updates

[Service]
Type=oneshot
ExecStart={command}
UMask=0077
"""
            timer = f"""{SYSTEMD_MARK}
[Unit]
Description=Pet Party for Herdr daily tool updates

[Timer]
OnCalendar=*-*-* {hour:02d}:{minute:02d}:00
Persistent=true

[Install]
WantedBy=timers.target
"""
            return [service.encode(), timer.encode()]
        if self.manager == "launchd":
            return [plistlib.dumps({"Label": JOB_LABEL, "ProgramArguments": list(self.argv),
                                    "StartCalendarInterval": {"Hour": hour, "Minute": minute}})]
        return []

    def cron_entry(self):
        hour, minute = clock(self.at)
        return f"{minute} {hour} * * * {cron_command(self.argv)} >/dev/null 2>&1"

    def changed(self):
        return any(path.exists() and path.read_bytes() != content
                   for path, content in zip(self.paths(), self.contents()))

    def install(self, updating=False):
        if not self.scheduled:
            return
        if self.changed() and not updating:
            raise ServiceError("A tool update schedule file with this name already exists.")
        for path, content in zip(self.paths(), self.contents()):
            atomic_write(path, content)
        if self.manager == "systemd":
            require(service_run("systemctl", "--user", "daemon-reload"), "Reload systemd")
            require(service_run("systemctl", "--user", "enable", "--now", f"{UNIT}.timer"), "Enable timer")
        elif self.manager == "launchd":
            require(service_run("launchctl", "bootstrap", launchd_domain(), str(self.paths()[0])),
                    "Load LaunchAgent")
        elif self.manager == "cron":
            old = current_cron()
            if CRON_START in old.splitlines() and not updating:
                raise ServiceError("A cron block for tool updates already exists.")
            require(service_run("crontab", "-", data=cron_update(old, self.cron_entry(), CRON_START, CRON_END)),
                    "Write crontab")

    def remove(self, partial=False):
        if not self.scheduled:
            return
        if self.changed():
            raise ServiceError("The tool update schedule file changed. Keep it or restore its original contents.")
        paths = self.paths()
        if self.manager == "systemd":
            if not any(path.exists() for path in paths):
                return
            result = service_run("systemctl", "--user", "disable", "--now", f"{UNIT}.timer")
            if not partial and paths[1].exists():
                require(result, "Disable timer")
            for path in paths:
                path.unlink(missing_ok=True)
            require(service_run("systemctl", "--user", "daemon-reload"), "Reload systemd")
        elif self.manager == "launchd":
            if not paths[0].exists():
                return
            for domain in (f"gui/{os.getuid()}", f"user/{os.getuid()}"):
                label = f"{domain}/{JOB_LABEL}"
                if not service_run("launchctl", "print", label).returncode:
                    result = service_run("launchctl", "bootout", label)
                    if not partial:
                        require(result, "Unload LaunchAgent")
            paths[0].unlink(missing_ok=True)
        elif self.manager == "cron":
            old = current_cron()
            clean = cron_update(old, None, CRON_START, CRON_END)
            if old != clean and cron_update(clean, self.cron_entry(), CRON_START, CRON_END) != old:
                raise ServiceError("The cron block for tool updates changed. Review it before removal.")
            if old != clean:
                require(service_run("crontab", "-", data=clean), "Remove cron block")


def timer_for(settings):
    """The schedule that these settings ask for. It does nothing when the part is off."""
    if not settings.get("tool_updates"):
        return Timer("none", ())
    return Timer(settings.get("manager", "none"), tuple(settings.get("tool_updates_argv", [])),
                 settings.get("tool_updates_at", DEFAULT_TIME))


def status(settings):
    lines = []
    if not supported():
        return "Daily tool updates are not available on Windows."
    on = bool(settings.get("tool_updates"))
    lines.append("Daily tool updates: " + (f"on. {timer_for(settings).describe()}." if on else
                                           "off. Turn them on in pet-party setup."))
    for install in detect_all():
        plan = shlex.join(install.command) if install.command else f"left alone. {install.reason}"
        lines.append(f"  {install.name}: {install.method}. {plan}")
    lines.append(f"Log: {state_dir() / LOG_NAME}")
    return "\n".join(lines)

