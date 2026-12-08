"""Exercise real Herdr against a fresh local session and a fake agent."""

import argparse
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pet_party import agent_log, agent_watch, pane, setup_wizard, tabnames
from pet_party.herdr import Herdr, HerdrError

ROOT = Path(__file__).resolve().parents[2]
REQUIRED = {
    "workspace.list", "workspace.create", "tab.list", "tab.create", "tab.rename",
    "pane.list", "pane.get", "pane.close", "pane.split", "pane.move", "pane.read",
    "pane.process_info", "agent.list", "agent.start", "agent.prompt", "agent.wait",
    "plugin.pane.open", "plugin.action.invoke",
}
WINDOWS = os.name == "nt"


def wait_until(check, message, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            result = check()
        except HerdrError:
            result = None
        if result:
            return result
        time.sleep(0.20)
    raise AssertionError(message)


def stage_agent(home):
    directory = home / "bin"
    directory.mkdir()
    if os.name == "nt":
        from pip._vendor.distlib.scripts import ScriptMaker
        maker = ScriptMaker(None, str(directory))
        maker.variants = {""}
        maker.make("pi = tests.smoke.fake_agent:main")
    else:
        path = directory / "pi"
        path.write_text('#!/bin/sh\n"$PET_PARTY_TEST_PYTHON" -m tests.smoke.fake_agent\n',
                        encoding="utf-8")
        path.chmod(0o700)
    return directory


def setup_environment(home, binary, command_dir):
    config = home / "herdr.toml"
    config.write_text(
        'onboarding = false\n[terminal]\nshell_mode = "non_login"\n'
        '[ui.sound]\nenabled = false\n[ui.toast]\ndelivery = "off"\n', encoding="utf-8")
    profile = {key: os.environ[key] for key in (
        "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP",
        "TERM", "LANG", "PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432")
               if key in os.environ}
    profile.update(
        HOME=str(home), USERPROFILE=str(home), APPDATA=str(home / "roaming"),
        LOCALAPPDATA=str(home / "app"), XDG_CONFIG_HOME=str(home / "config"),
        XDG_STATE_HOME=str(home / "state"), XDG_DATA_HOME=str(home / "data"),
        XDG_CACHE_HOME=str(home / "cache"), ZDOTDIR=str(home),
        HERDR_CONFIG_PATH=str(config), HERDR_SOCKET_PATH=str(home / "h.sock"),
        HERDR_BIN_PATH=str(binary), HERDR_DISABLE_SOUND="1",
        PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))),
        PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PET_PARTY_TEST_PYTHON=sys.executable,
        PET_PARTY_TEST_BIN=str(command_dir),
    )
    profile["PATH"] = os.pathsep.join((str(command_dir), str(binary.parent), profile.get("PATH", os.defpath)))
    if os.name != "nt":
        profile.update(SHELL="/bin/bash", TMPDIR=str(home))
    return profile


def expose_agent(h, pane_id):
    """Herdr rebuilds the PATH of Windows panes from the registry, so add the fake agent."""
    if not WINDOWS:
        return
    directory = h.env["PET_PARTY_TEST_BIN"].replace("'", "''")
    h.mutate_text("pane", "run", pane_id,
                  f"$env:PATH = '{directory};' + $env:PATH; 'PET_PARTY_' + 'PATH_READY'")
    wait_until(lambda: "PET_PARTY_PATH_READY" in h.pane_read(pane_id),
               "fake agent PATH was not set in the pane")


@contextmanager
def agent_tabs(h):
    create = h.new_tab

    def new_tab(*args, **kwargs):
        record = create(*args, **kwargs)
        expose_agent(h, record["pane_id"])
        return record

    with patch.object(h, "new_tab", new_tab):
        yield


@contextmanager
def isolated(binary):
    scratch = os.environ.get("PET_PARTY_TEST_TMP")
    with TemporaryDirectory(prefix="pp-", dir=scratch) as tmp:
        home = Path(tmp).resolve()
        profile = setup_environment(home, binary, stage_agent(home))
        h = Herdr(env=profile, allow_untested=True)
        with patch.dict(os.environ, profile, clear=True):
            server = h.start_test_server()
            try:
                wait_until(lambda: h.json("status", "server", "--json").get("running"),
                           "isolated server did not start")
                yield home, h, profile
            finally:
                if server.poll() is None:
                    try:
                        h.text("server", "stop", timeout=4)
                        server.wait(timeout=8)
                    except (HerdrError, subprocess.TimeoutExpired):
                        server.terminate()
                        try:
                            server.wait(timeout=4)
                        except subprocess.TimeoutExpired:
                            server.kill()
                            server.wait(timeout=4)


def check_setup(home, h, profile, manager=None):
    args = [sys.executable, "-m", "pet_party", "--allow-untested-herdr", "setup",
            "--dry-run", "--defaults"]
    args += ["--service", manager or "none"]
    before = setup_wizard.config_dir().exists(), setup_wizard.state_dir().exists()
    result = subprocess.run(args, env=profile, capture_output=True,
                            stdin=subprocess.DEVNULL, text=True, encoding="utf-8", timeout=25, check=False)
    assert result.returncode == 0, "default wizard dry run failed"
    assert "Server: ready" in result.stdout and "Dry run complete." in result.stdout, "wizard missed preflight"
    assert (setup_wizard.config_dir().exists(), setup_wizard.state_dir().exists()) == before
    questions = [part for part in args if part != "--defaults"]
    answers = "2\nSample plan\ngpt-demo,gpt-scarce\n2\n2,3\n1,2,3,4,5,6,7,8\nno\n"
    result = subprocess.run(questions, input=answers, env=profile, capture_output=True,
                            encoding="utf-8", timeout=25, check=False)
    assert result.returncode == 0, "interactive wizard dry run failed"
    assert "8 proposed entries" in result.stdout, "interactive wizard lost the proposed slots"
    assert "Dry run complete." in result.stdout
    assert (setup_wizard.config_dir().exists(), setup_wizard.state_dir().exists()) == before
    settings = {
        "features": ["slots"], "service_argv": [], "manager": "none",
        "herdr_env": {"HERDR_BIN_PATH": str(h.binary)}, "allow_untested": True,
    }
    setup_wizard.install(settings, {"code": {"kind": "codex", "model": "", "args": []}}, {})
    assert (setup_wizard.config_dir() / "slots.json").is_file()
    setup_wizard.uninstall(h)
    assert not (setup_wizard.config_dir() / "slots.json").exists()
    assert not setup_wizard.settings_path().exists()


def check_plugin(h):
    h.mutate("plugin", "link", str(ROOT), "--enabled")
    rows = h.json("plugin", "list", "--plugin", setup_wizard.PLUGIN_ID, "--json")
    assert rows, "plugin missing from registry"
    suffix = "-windows" if os.name == "nt" else ""
    h.mutate("plugin", "action", "invoke", "doctor" + suffix, "--plugin", setup_wizard.PLUGIN_ID)
    opened = h.open_display(setup_wizard.PLUGIN_ID, "agent-log" + suffix)
    wait_until(lambda: "PET PARTY / AGENT LOG" in h.pane_read(opened["pane_id"]),
               "plugin pane did not render")
    assert h.close_owned(opened["pane_id"], opened["terminal_id"])
    h.mutate("plugin", "unlink", setup_wizard.PLUGIN_ID)


def check_panes(home, h):
    workspace = h.mutate("workspace", "create", "--cwd", str(home), "--label", "Smoke")
    wid = workspace["workspace"]["workspace_id"]
    tab = h.new_tab("Smoke tab", cwd=home, workspace=wid)
    assert h.json("tab", "get", tab["tab_id"])["tab"]["label"] == "Smoke tab"
    renamed = h.mutate("tab", "rename", tab["tab_id"], "Smoke renamed")
    assert renamed["tab"]["label"] == "Smoke renamed"
    split = h.mutate("pane", "split", tab["pane_id"], "--direction", "right")["pane"]
    h.mutate_text("pane", "run", split["pane_id"], "echo", "PET_PARTY_FIXTURE")
    wait_until(lambda: "PET_PARTY_FIXTURE" in h.pane_read(split["pane_id"]), "missing pane output")
    assert h.json("pane", "process-info", "--pane", split["pane_id"])["process_info"]
    moved = h.mutate("pane", "move", split["pane_id"], "--new-tab", "--label", "Smoke move")
    assert moved
    assert h.close_owned(split["pane_id"], split["terminal_id"])
    assert not h.close_owned(tab["pane_id"], "wrong-terminal")
    return tab


def check_agent(h, tab):
    name = "fixture-agent"
    expose_agent(h, tab["pane_id"])
    h.start_agent(name, "pi", tab["pane_id"])
    path, owned = agent_watch.register(tab, "agent", name=name, watch=True)
    current = h.agents()
    assert any(row.get("name") == name for row in current)
    log = agent_log.AgentLog()
    log.step([(None, "local", current, None)])
    assert name in agent_log.render()
    tabnames.Namer(h).step(0)
    assert name in h.json("tab", "get", tab["tab_id"])["tab"]["label"]
    h.mutate("agent", "focus", name)
    h.mutate("agent", "prompt", name, "Return the fixture marker.", "--wait", "--timeout", "12000",
             timeout=18)
    h.json("agent", "wait", name, "--until", "idle", "--until", "done", "--timeout", "5000")
    result = h.text("agent", "read", name, "--source", "recent-unwrapped", "--lines", "40")
    assert agent_watch.marker(result) == "done"
    assert agent_watch.inspect(h, path, owned, next(row for row in h.agents() if row["name"] == name)) == "done"
    agent_watch.step(h, h.agents())
    assert not path.exists(), "watcher did not close its test pane"
    assert all(row["pane_id"] != tab["pane_id"] for row in h.json("pane", "list")["panes"])


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--herdr", type=Path, required=True)
    cli.add_argument("--report", type=Path)
    cli.add_argument("--service", choices=["systemd", "launchd", "windows", "cron", "none"])
    args = cli.parse_args()
    stage = "server startup"
    report = {"result": "failed"}
    try:
        with isolated(args.herdr.resolve()) as (home, herdr, profile):
            stage = "API schema"
            report["version"] = "".join(part or "" for part in herdr.version())
            report["methods"] = sorted(herdr.schema_methods())
            missing = sorted(REQUIRED - set(report["methods"]))
            if missing:
                report["missing"] = missing
                raise AssertionError("required API methods are missing")
            assert herdr.machines() == []
            stage = "setup and uninstall"
            check_setup(home, herdr, profile, args.service)
            stage = "workspace, tab, and pane"
            tab = check_panes(home, herdr)
            stage = "fake agent and watcher"
            check_agent(herdr, tab)
            stage = "wizard smoke agent"
            with agent_tabs(herdr):
                setup_wizard.smoke_agent(herdr, "pi", {"features": [], "manager": "none"})
            stage = "Herdr plugin"
            check_plugin(herdr)
            stage = "demo"
            assert "sample-design" in pane.demo(plain=True), "plain demonstration is missing its fixture"
            assert "\x1b[" in pane.demo(), "colour demonstration emitted no ANSI cells"
            report["result"] = "passed"
    except (AssertionError, HerdrError, OSError, ValueError, KeyError) as error:
        report["stage"] = stage
        report["error"] = str(error) if isinstance(error, (AssertionError, HerdrError)) else type(error).__name__
    finally:
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Compatibility smoke passed." if report["result"] == "passed" else
          f"Compatibility smoke failed during {stage}. {report['error']}")
    return report["result"] != "passed"


if __name__ == "__main__":
    raise SystemExit(main())
