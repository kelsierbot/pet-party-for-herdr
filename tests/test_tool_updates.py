"""Daily tool updates: install detection, the Herdr and process checks, schedules and the wizard."""

import os
import plistlib
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

from pet_party import cli, setup_wizard, tool_updates
from pet_party.herdr import HerdrError
from pet_party.paths import read_json, state_dir, write_json
from pet_party.services import Service, ServiceError, cron_update
from pet_party.tool_updates import Install, Timer

ARGV = ("/opt/Pet Party/python", "/opt/Pet Party/launch.py", "tool-updates", "run")
NPM = Install("codex", "/fixture/bin/codex", "npm",
              ("/fixture/bin/npm", "install", "--global", "@openai/codex@latest"),
              package="@openai/codex", prefix="/fixture")
BREW = Install("opencode", "/fixture/bin/opencode", "Homebrew",
               ("/fixture/bin/brew", "upgrade", "--formula", "opencode"), package="opencode", prefix="/fixture")


class HomeTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(os.path.realpath(temp.name))
        patches = patch.dict(os.environ, {
            "PET_PARTY_CONFIG_DIR": str(self.home / "cfg"),
            "PET_PARTY_STATE_DIR": str(self.home / "state"),
            "HOME": str(self.home), "USERPROFILE": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
        })
        patches.start()
        self.addCleanup(patches.stop)
        os.environ.pop("DISABLE_AUTOUPDATER", None)
        self.lines = []

    def log(self, line):
        self.lines.append(line)

    def logged(self):
        return "\n".join(self.lines)


def herdr(*agents, error=False):
    h = Mock()
    h.env = {"PATH": os.defpath}
    if error:
        h.agents.side_effect = HerdrError("Herdr agent list timed out.")
    else:
        h.agents.return_value = [{"agent": kind, "agent_status": status} for kind, status in agents]
    return h


@unittest.skipIf(os.name == "nt", "the part is off on Windows")
class Detection(HomeTest):
    def tool(self, target, name):
        """Put a fake executable at target and link it into the fixture bin folder."""
        target = self.home / target
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("#!/bin/sh\n", encoding="utf-8")
        target.chmod(0o755)
        link = self.home / "prefix" / "bin" / name
        link.parent.mkdir(parents=True, exist_ok=True)
        if link != target:
            link.symlink_to(target)
        return str(link.parent)

    def test_herdr_is_never_a_tool(self):
        self.assertEqual(set(tool_updates.TOOLS), {"claude", "codex", "agy", "opencode"})
        for tool in tool_updates.TOOLS.values():
            self.assertNotIn("herdr", " ".join((tool.npm, *tool.brew, *tool.processes)).casefold())

    def test_missing_tool_is_not_listed(self):
        self.assertIsNone(tool_updates.detect("codex", path=str(self.home / "empty"), home=self.home))

    def test_npm_install_uses_the_npm_of_its_own_prefix(self):
        self.tool("prefix/bin/npm", "npm")
        path = self.tool("prefix/lib/node_modules/@openai/codex/bin/codex.js", "codex")
        found = tool_updates.detect("codex", path=path, home=self.home)
        self.assertEqual(found.method, "npm")
        self.assertEqual(found.command, (str(self.home / "prefix/bin/npm"), "install", "--global",
                                         "@openai/codex@latest"))
        self.assertEqual(found.prefix, str(self.home / "prefix"))
        self.assertTrue(found.stop)

    def test_homebrew_formula_and_cask_name_only_their_own_package(self):
        self.tool("prefix/bin/brew", "brew")
        path = self.tool("prefix/Cellar/opencode/1.2.3/bin/opencode", "opencode")
        found = tool_updates.detect("opencode", path=path, home=self.home)
        self.assertEqual(found.command, (str(self.home / "prefix/bin/brew"), "upgrade", "--formula", "opencode"))
        self.tool("prefix/Caskroom/claude-code/1.2.3/claude", "claude")
        cask = tool_updates.detect("claude", path=path, home=self.home)
        self.assertEqual(cask.command[1:], ("upgrade", "--cask", "claude-code"))
        self.tool("prefix/Cellar/other-formula/1.0.0/bin/codex", "codex")
        self.assertEqual(tool_updates.detect("codex", path=path, home=self.home).command, ())

    def test_self_updating_tools_are_left_alone(self):
        path = self.tool(".local/share/claude/versions/1.2.3", "claude")
        self.tool("prefix/bin/agy", "agy")
        claude = tool_updates.detect("claude", path=path, home=self.home)
        self.assertEqual((claude.command, claude.reason), ((), "It updates itself."))
        self.assertEqual(tool_updates.detect("agy", path=path, home=self.home).command, ())
        (self.home / ".claude").mkdir()
        (self.home / ".claude" / "settings.json").write_text('{"env": {"DISABLE_AUTOUPDATER": "1"}}')
        manual = tool_updates.detect("claude", path=path, home=self.home)
        self.assertEqual(manual.command[1:], ("update",))
        self.assertFalse(manual.stop)

    def test_opencode_autoupdate_and_unknown_install(self):
        self.tool("prefix/bin/brew", "brew")
        path = self.tool("prefix/Cellar/opencode/1.2.3/bin/opencode", "opencode")
        config = self.home / ".config" / "opencode" / "opencode.json"
        config.parent.mkdir(parents=True)
        config.write_text('{"autoupdate": true}')
        self.assertEqual(tool_updates.detect("opencode", path=path, home=self.home).command, ())
        config.write_text('{"autoupdate": "notify"}')
        self.assertTrue(tool_updates.detect("opencode", path=path, home=self.home).command)
        self.tool("elsewhere/codex", "codex")
        unknown = tool_updates.detect("codex", path=path, home=self.home)
        self.assertEqual((unknown.method, unknown.command), ("unknown", ()))
        self.assertIn("Left alone: Codex", tool_updates.summary([unknown]))


@unittest.skipIf(os.name == "nt", "the part is off on Windows")
class Checks(HomeTest):
    def test_no_process_means_no_herdr_question_and_no_signal(self):
        h = herdr()
        with patch.object(tool_updates, "processes", return_value={}), patch.object(os, "kill") as kill:
            self.assertTrue(tool_updates.clear_to_update(NPM, h, self.log))
        h.agents.assert_not_called()
        kill.assert_not_called()

    def test_skip_while_an_agent_of_the_tool_works(self):
        h = herdr(("codex", "working"), ("opencode", "idle"))
        with patch.object(tool_updates, "processes", return_value={41: "codex"}), patch.object(os, "kill") as kill:
            self.assertFalse(tool_updates.clear_to_update(NPM, h, self.log))
            self.assertFalse(tool_updates.clear_to_update(NPM, herdr(("codex", "blocked")), self.log))
        kill.assert_not_called()
        self.assertIn("1 agent(s) of this tool are not idle", self.logged())

    def test_herdr_without_answer_falls_back_to_skip_while_running(self):
        with patch.object(tool_updates, "processes", return_value={41: "codex"}), patch.object(os, "kill") as kill:
            self.assertFalse(tool_updates.clear_to_update(NPM, herdr(error=True), self.log))
            bad = herdr()
            bad.agents.return_value = None
            self.assertFalse(tool_updates.clear_to_update(NPM, bad, self.log))
        kill.assert_not_called()
        self.assertIn("Herdr did not answer", self.logged())

    def test_idle_processes_get_term_only_and_other_tools_are_untouched(self):
        h = herdr(("codex", "idle"), ("codex", "done"), ("claude", "working"))
        with patch.object(tool_updates, "processes", side_effect=[{41: "codex", 42: "codex-code-mode-host"}, {}]), \
                patch.object(os, "kill") as kill:
            self.assertTrue(tool_updates.clear_to_update(NPM, h, self.log))
        self.assertEqual([call.args for call in kill.call_args_list],
                         [(41, signal.SIGTERM), (42, signal.SIGTERM)])
        self.assertIn("stop idle process 41 (codex)", self.logged())

    def test_skip_when_a_process_stays_after_term(self):
        with patch.object(tool_updates, "processes", return_value={41: "codex"}), \
                patch.object(tool_updates, "TERM_WAIT", 0), patch.object(os, "kill") as kill:
            self.assertFalse(tool_updates.clear_to_update(NPM, herdr(), self.log))
        self.assertEqual({call.args[1] for call in kill.call_args_list}, {signal.SIGTERM})
        self.assertIn("did not exit after TERM: 41", self.logged())

    def test_dry_run_lists_processes_and_sends_no_signal(self):
        with patch.object(tool_updates, "processes", return_value={41: "codex"}), patch.object(os, "kill") as kill, \
                patch.object(tool_updates, "execute") as execute:
            self.assertTrue(tool_updates.update_tool(NPM, herdr(), self.log, dry_run=True))
        kill.assert_not_called()
        execute.assert_not_called()
        self.assertIn("Planned command: /fixture/bin/npm install --global @openai/codex@latest", self.logged())
        self.assertIn("would stop idle process 41", self.logged())

    def test_real_process_stops_on_term_and_this_process_is_never_listed(self):
        name = "ppfix" + uuid4().hex[:8]
        link = self.home / name
        link.symlink_to(sys.executable)
        child = subprocess.Popen([str(link), "-c", "import time; time.sleep(60)"])
        self.addCleanup(child.wait)
        self.addCleanup(child.terminate)
        found = tool_updates.processes((name,))
        if child.pid not in found:
            self.skipTest("this Python starts under another process name")
        self.assertEqual(list(found), [child.pid])
        self.assertEqual(tool_updates.processes((os.path.basename(sys.executable),)).get(os.getpid()), None)
        fixture = Install("codex", str(link), "npm", ("npm",))
        with patch.dict(tool_updates.TOOLS, {"codex": tool_updates.Tool("Fixture", "", (), (name,))}):
            self.assertTrue(tool_updates.stop_idle(fixture, found, self.log, dry_run=False))
        self.assertEqual(child.wait(timeout=5), -signal.SIGTERM)

    def test_ended_process_that_waits_for_its_parent_is_not_listed(self):
        name = "ppfix" + uuid4().hex[:8]
        link = self.home / name
        link.symlink_to(sys.executable)
        child = subprocess.Popen([str(link), "-c", "import time; time.sleep(60)"])
        self.addCleanup(child.wait)
        if child.pid not in tool_updates.processes((name,)):
            child.terminate()
            self.skipTest("this Python starts under another process name")
        os.kill(child.pid, signal.SIGTERM)
        # The child is not collected here, so it stays as a zombie until the cleanup.
        deadline = time.monotonic() + 5
        while tool_updates.processes((name,)) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertEqual(tool_updates.processes((name,)), {})


@unittest.skipIf(os.name == "nt", "the part is off on Windows")
class Updates(HomeTest):
    def run_tool(self, install, versions, results, processes=None):
        calls = []

        def execute(command, env=None, timeout=None):
            calls.append(tuple(command))
            return results[tuple(command)[1:3]]

        with patch.object(tool_updates, "version", side_effect=versions), \
                patch.object(tool_updates, "execute", side_effect=execute), \
                patch.object(tool_updates, "processes", return_value=processes or {}), \
                patch.object(os, "access", return_value=True), patch.object(os, "kill") as kill:
            ok = tool_updates.update_tool(install, herdr(("codex", "working")), self.log)
        return ok, calls, kill

    def test_npm_update_logs_old_and_new_version(self):
        ok, calls, _ = self.run_tool(NPM, ["1.0.0", "1.1.0"], {
            ("prefix", "--global"): (0, "/fixture\n"), ("view", "@openai/codex"): (0, "1.1.0\n"),
            ("install", "--global"): (0, "")})
        self.assertTrue(ok)
        self.assertEqual(calls[-1], NPM.command)
        self.assertIn("Codex: 1.0.0 -> 1.1.0 (npm, exit 0)", self.logged())

    def test_up_to_date_tool_keeps_its_sessions(self):
        ok, calls, kill = self.run_tool(NPM, ["1.1.0"], {
            ("prefix", "--global"): (0, "/fixture\n"), ("view", "@openai/codex"): (0, "1.1.0\n")},
            processes={41: "codex"})
        self.assertTrue(ok)
        self.assertNotIn(NPM.command, calls)
        kill.assert_not_called()
        self.assertIn("Codex: 1.1.0 -> 1.1.0 (up to date)", self.logged())

    def test_working_agent_blocks_the_update_command(self):
        ok, calls, kill = self.run_tool(NPM, ["1.0.0"], {
            ("prefix", "--global"): (0, "/fixture\n"), ("view", "@openai/codex"): (0, "1.1.0\n")},
            processes={41: "codex"})
        self.assertTrue(ok)
        self.assertNotIn(NPM.command, calls)
        kill.assert_not_called()

    def test_foreign_npm_prefix_and_failed_update(self):
        ok, calls, _ = self.run_tool(NPM, ["1.0.0"], {("prefix", "--global"): (0, "/another\n")})
        self.assertTrue(ok)
        self.assertEqual(len(calls), 1)
        self.assertIn("another npm prefix", self.logged())
        ok, _, _ = self.run_tool(NPM, ["1.0.0", "1.0.0"], {
            ("prefix", "--global"): (0, "/fixture\n"), ("view", "@openai/codex"): (0, "1.1.0\n"),
            ("install", "--global"): (1, "")})
        self.assertFalse(ok)
        self.assertIn("Codex: 1.0.0 -> 1.0.0 (npm, exit 1)", self.logged())

    def test_homebrew_upgrades_only_a_plan_for_this_package_alone(self):
        plan = "==> Would upgrade 1 outdated package:\nopencode 1.0.0 -> 1.1.0\n"
        ok, calls, _ = self.run_tool(BREW, ["1.0.0", "1.1.0"], {
            ("upgrade", "--dry-run"): (0, plan), ("upgrade", "--formula"): (0, "")})
        self.assertTrue(ok)
        self.assertEqual(calls, [("/fixture/bin/brew", "upgrade", "--dry-run", "--formula", "opencode"),
                                 BREW.command])
        self.assertIn("OpenCode: 1.0.0 -> 1.1.0 (Homebrew, exit 0)", self.logged())
        for text, expected in (
                (plan + "==> Would upgrade 2 dependents:\nother 1 -> 2\n", "more package changes"),
                ("Warning: opencode 1.0.0 already installed\n", "(up to date)"),
                ("something new\n", "did not show an upgrade of this package alone")):
            ok, calls, _ = self.run_tool(BREW, ["1.0.0"], {("upgrade", "--dry-run"): (0, text)})
            self.assertTrue(ok)
            self.assertEqual(len(calls), 1)
            self.assertIn(expected, self.lines[-1])

    def test_run_needs_the_opt_in_and_a_dry_run_writes_no_log(self):
        with self.assertRaisesRegex(RuntimeError, "Turn on daily tool updates"):
            tool_updates.run(herdr(), {})
        with patch.object(tool_updates, "detect_all", return_value=[Install("agy", "/fixture/agy", "native installer",
                                                                            reason="It updates itself.")]):
            self.assertTrue(tool_updates.run(herdr(), {}, dry_run=True, log=self.log))
            self.assertFalse((state_dir() / tool_updates.LOG_NAME).exists())
            self.assertTrue(tool_updates.run(herdr(), {"tool_updates": True}))
        text = (state_dir() / tool_updates.LOG_NAME).read_text(encoding="utf-8")
        self.assertIn("Antigravity CLI: skip. It updates itself.", text)
        for handler in list(tool_updates.logging.getLogger("pet_party.tool_updates").handlers):
            handler.close()
            tool_updates.logging.getLogger("pet_party.tool_updates").removeHandler(handler)


class Schedules(HomeTest):
    def test_schedule_formats(self):
        service, timer = Timer("systemd", ARGV, "04:30").contents()
        self.assertIn(b'ExecStart="/opt/Pet Party/python" "/opt/Pet Party/launch.py" "tool-updates" "run"', service)
        self.assertIn(b"Type=oneshot", service)
        self.assertIn(b"OnCalendar=*-*-* 04:30:00\nPersistent=true", timer)
        plist = plistlib.loads(Timer("launchd", ARGV, "23:05").contents()[0])
        self.assertEqual(plist["StartCalendarInterval"], {"Hour": 23, "Minute": 5})
        self.assertEqual(plist["ProgramArguments"], list(ARGV))
        self.assertNotIn("RunAtLoad", plist)
        self.assertTrue(Timer("cron", ARGV, "4:07").cron_entry().startswith("7 4 * * * "))
        for bad in ("24:00", "4", "04:60", "soon"):
            with self.assertRaises(ValueError):
                Timer("cron", ARGV, bad)
        self.assertFalse(Timer("windows", ARGV).scheduled)
        self.assertFalse(tool_updates.timer_for({"manager": "launchd", "tool_updates_argv": list(ARGV)}).scheduled)

    def test_cron_block_is_separate_from_the_service_block(self):
        main = cron_update(b"0 0 * * * daily-task\n", Service("cron", ARGV).cron_entry())
        entry = Timer("cron", ARGV).cron_entry()
        both = cron_update(main, entry, tool_updates.CRON_START, tool_updates.CRON_END)
        self.assertEqual(cron_update(both, None, tool_updates.CRON_START, tool_updates.CRON_END), main)
        self.assertEqual(cron_update(both, None),
                         cron_update(b"0 0 * * * daily-task\n", entry, tool_updates.CRON_START,
                                     tool_updates.CRON_END))

    def test_launchd_install_and_remove_own_only_their_file(self):
        timer = Timer("launchd", ARGV)
        path = timer.paths()[0]
        calls = []

        def run(*args, data=None):
            calls.append(args)
            return CompletedProcess(args, 0, b"", b"")

        with patch.object(tool_updates, "service_run", side_effect=run), \
                patch.object(tool_updates, "launchd_domain", return_value="gui/501"), \
                patch.object(os, "getuid", create=True, return_value=501):
            timer.install()
            self.assertEqual(path.name, "dev.pet-party.service.tool-updates.plist")
            self.assertEqual(calls[-1], ("launchctl", "bootstrap", "gui/501", str(path)))
            with self.assertRaises(ServiceError):
                Timer("launchd", ARGV, "05:00").install()
            Timer("launchd", ARGV, "05:00").install(updating=True)
            with self.assertRaises(ServiceError):
                timer.remove()
            Timer("launchd", ARGV, "05:00").remove()
        self.assertFalse(path.exists())
        self.assertIn(("launchctl", "bootout", "gui/501/dev.pet-party.service.tool-updates"), calls)

    def test_systemd_install_enables_the_timer_and_remove_deletes_both_units(self):
        timer = Timer("systemd", ARGV)
        calls = []

        def run(*args, data=None):
            calls.append(args)
            return CompletedProcess(args, 0, b"", b"")

        with patch.object(tool_updates, "service_run", side_effect=run):
            timer.install()
            self.assertEqual([path.name for path in timer.paths()],
                             ["pet-party-tool-updates.service", "pet-party-tool-updates.timer"])
            self.assertTrue(all(path.exists() for path in timer.paths()))
            self.assertEqual(calls[-1], ("systemctl", "--user", "enable", "--now", "pet-party-tool-updates.timer"))
            timer.remove()
        self.assertFalse(any(path.exists() for path in timer.paths()))
        self.assertIn(("systemctl", "--user", "disable", "--now", "pet-party-tool-updates.timer"), calls)


class Wizard(HomeTest):
    def test_question_is_off_by_default_and_explains_the_part(self):
        with patch.object(tool_updates, "supported", return_value=True), \
                patch.object(tool_updates, "detect_all", return_value=[NPM]), patch("builtins.print") as out:
            self.assertEqual(setup_wizard.tool_update_choice({}, "launchd", True), (False, "04:30"))
        text = "\n".join(str(call.args[0]) for call in out.call_args_list)
        self.assertIn("official update command", text)
        self.assertIn("Herdr is never updated", text)
        self.assertIn("Found: Codex (npm).", text)

    def test_yes_asks_for_a_time_and_windows_gets_no_question(self):
        with patch.object(tool_updates, "supported", return_value=True), \
                patch.object(tool_updates, "detect_all", return_value=[]), patch("builtins.print"), \
                patch("builtins.input", side_effect=["yes", "25:00", "6:15"]) as answers:
            self.assertEqual(setup_wizard.tool_update_choice({}, "systemd", False), (True, "06:15"))
            self.assertEqual(answers.call_count, 3)
        with patch.object(tool_updates, "supported", return_value=True), \
                patch.object(tool_updates, "detect_all", return_value=[]), patch("builtins.print"), \
                patch("builtins.input", side_effect=["yes"]):
            self.assertEqual(setup_wizard.tool_update_choice({}, "none", False), (True, "04:30"))
        with patch.object(tool_updates, "supported", return_value=False), patch("builtins.print"), \
                patch("builtins.input") as answers:
            self.assertEqual(setup_wizard.tool_update_choice({"tool_updates": True}, "windows", False),
                             (False, "04:30"))
            answers.assert_not_called()

    def test_setup_installs_the_schedule_and_off_and_uninstall_remove_it(self):
        settings = {"features": [], "manager": "none", "service_argv": [], "tool_updates": True,
                    "tool_updates_at": "04:30", "tool_updates_argv": list(ARGV)}
        with patch.object(Timer, "install") as install, patch.object(Timer, "remove") as remove:
            setup_wizard.install(settings, {}, {})
            install.assert_called_once_with()
            remove.assert_not_called()
            self.assertTrue(setup_wizard.tool_updates_off())
            remove.assert_called_once_with()
            self.assertFalse(setup_wizard.tool_updates_off())
        self.assertFalse(read_json(setup_wizard.settings_path())["tool_updates"])
        write_json(setup_wizard.settings_path(), settings)
        with patch.object(Timer, "remove") as remove:
            setup_wizard.uninstall(Mock())
            remove.assert_called_once_with()

    def test_failed_schedule_rolls_setup_back(self):
        settings = {"features": [], "manager": "none", "service_argv": [], "tool_updates": True,
                    "tool_updates_argv": list(ARGV)}
        with patch.object(Timer, "install", side_effect=ServiceError("failed")), \
                patch.object(Timer, "remove") as remove:
            with self.assertRaises(ServiceError):
                setup_wizard.install(settings, {}, {})
        remove.assert_called_once_with(partial=True)
        self.assertFalse(setup_wizard.settings_path().exists())

    def test_commands_parse(self):
        args = cli.parser().parse_args(["tool-updates", "run", "--dry-run"])
        self.assertEqual((args.command, args.operation, args.dry_run), ("tool-updates", "run", True))
        self.assertEqual(cli.parser().parse_args(["tool-updates", "off"]).operation, "off")
        with patch.object(tool_updates, "supported", return_value=True), \
                patch.object(tool_updates, "detect_all", return_value=[NPM]):
            text = tool_updates.status({"tool_updates": True, "manager": "launchd",
                                        "tool_updates_argv": list(ARGV)})
        self.assertIn("LaunchAgent dev.pet-party.service.tool-updates, each day at 04:30", text)
        self.assertIn("Codex: npm. /fixture/bin/npm install --global @openai/codex@latest", text)
