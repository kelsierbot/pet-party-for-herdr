"""Setup preflight, ownership, service formats and experimental feature fixtures."""

import json
import os
import plistlib
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from pet_party import (
    agent_log,
    agent_watch,
    machine_watch,
    ranking,
    setup_wizard,
    slots,
)
from pet_party.herdr import Herdr, HerdrError
from pet_party.paths import config_dir, state_dir, write_json
from pet_party.providers import usage
from pet_party.services import Service, ServiceError, cron_update, task_xml


class HomeTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        patches = patch.dict(os.environ, {
            "PET_PARTY_CONFIG_DIR": str(self.home / "cfg"),
            "PET_PARTY_STATE_DIR": str(self.home / "state"),
            "PYTHONDONTWRITEBYTECODE": "1",
        })
        patches.start()
        self.addCleanup(patches.stop)


class Setup(HomeTest):
    def test_preserve_custom_slots_and_rules(self):
        rules = config_dir() / "rules.txt"
        entry = {"kind": "codex", "model": "", "args": []}
        write_json(config_dir() / "slots.json", {"slots": {"code": entry, "my-slot": entry}})
        rules.write_text("My rules.\n", encoding="utf-8")
        h = Mock()
        s = {"features": ["slots"], "manager": "none", "service_argv": []}
        setup_wizard.install(s, {"code": {"kind": "agy"}, "small": entry}, {})
        second = s.copy()
        setup_wizard.install(second, {"code": {"kind": "claude"}, "small": entry}, s)
        actual = json.loads((config_dir() / "slots.json").read_text())
        self.assertEqual(actual["generated_slots"], {"small": entry})
        self.assertEqual(actual["slots"]["code"], entry)
        setup_wizard.uninstall(h)
        actual = json.loads((config_dir() / "slots.json").read_text())
        self.assertEqual(actual["slots"], {"code": entry, "my-slot": entry})
        self.assertEqual(rules.read_text(encoding="utf-8"), "My rules.\n")
        h.mutate.assert_not_called()

    def test_rolls_back_when_service_install_fails(self):
        entry = {"code": {"kind": "codex", "model": "", "args": []}}
        s = {"features": ["slots"], "manager": "none", "service_argv": []}
        with patch.object(Service, "install", side_effect=ServiceError("failed")), patch.object(
                Service, "remove") as remove:
            with self.assertRaises(ServiceError):
                setup_wizard.install(s, entry, {})
        remove.assert_called_once_with(partial=True)
        self.assertFalse(setup_wizard.settings_path().exists())
        self.assertFalse((config_dir() / "rules.txt").exists())
        self.assertFalse((state_dir() / "runtime" / "launch.py").exists())

    def test_service_formats_and_cron_ownership(self):
        args = ("/opt/Pet Party/python", "/opt/Pet Party/launch.py", "service")
        xml = ET.fromstring(task_xml(args))
        ns = {"task": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        self.assertEqual(xml.find(".//task:Command", ns).text, args[0])
        self.assertEqual(xml.find(".//task:LogonType", ns).text, "InteractiveToken")
        launchd = Service("launchd", args).content()
        self.assertEqual(plistlib.loads(launchd)["ProgramArguments"], list(args))
        self.assertIn(b'ExecStart="/opt/Pet Party/python"', Service("systemd", args).content())
        original = b"# other job\n0 0 * * * daily-task\n"
        written = cron_update(original, Service("cron", args).cron_entry())
        self.assertEqual(cron_update(written, None), original)
        self.assertEqual(cron_update(written, Service("cron", args).cron_entry()), written)
        with self.assertRaises(ServiceError):
            cron_update(b"# END Pet Party for Herdr\n", None)


class Features(HomeTest):
    def test_slots_reserve_scarce_choice_for_selected_jobs(self):
        output = slots.templates([("codex", "routine"), ("codex", "scarce"), ("claude", "")],
                                 ("codex", "scarce"), ["code"])
        self.assertEqual(output["code"]["model"], "scarce")
        self.assertEqual(output["code-b1"]["model"], "routine")
        self.assertEqual(output["small"]["model"], "routine")
        self.assertEqual(output["small-b1"]["kind"], "claude")

    def test_agent_watcher_checks_identity_and_exact_marker(self):
        h = Mock()
        h.owns.return_value = True
        h.pane_read.return_value = "\x1b[31mJOB DONE\x1b[0m\n"
        path, row = agent_watch.register(
            {"pane_id": "w1:p1", "terminal_id": "term_a", "tab_id": "w1:t1"},
            "agent", name="fixture", watch=True)
        old = {"pane_id": row["pane"], "terminal_id": "term_b", "name": "fixture", "agent_status": "idle"}
        agent_watch.step(h, [old])
        h.close_owned.assert_not_called()
        h.pane_read.return_value = "The phrase JOB DONE is an example.\n"
        old["terminal_id"] = "term_a"
        agent_watch.step(h, [old])
        h.close_owned.assert_not_called()
        h.pane_read.return_value = "\x1b[31m• JOB DONE\x1b[0m\n"
        agent_watch.step(h, [old])
        h.close_owned.assert_called_once_with("w1:p1", "term_a")
        self.assertFalse(path.exists())

    def test_agent_log_does_not_end_agents_when_a_machine_is_offline(self):
        log = agent_log.AgentLog()
        record = {"terminal_id": "term_a", "name": "agent", "agent": "codex", "agent_status": "idle",
                  "terminal_title": "Ignored terminal title"}
        log.step([(None, "local", [record], None)], now=10)
        log.step([(None, "local", None, "offline")], now=50)
        self.assertEqual(len(log.data["active"]), 1)
        log.step([(None, "local", [], None)], now=70)
        log.step([(None, "local", [], None)], now=95)
        self.assertEqual(log.data["history"][0]["stop"], 70)
        self.assertNotIn("Ignored terminal title", log.path.read_text())

    def test_machine_watcher_distinguishes_network_failure_from_authentication(self):
        with patch.object(machine_watch.shutil, "which", return_value="ssh"), patch.object(
                machine_watch.subprocess, "run") as run:
            run.return_value = CompletedProcess([], 255, stderr=b"Permission denied (publickey).")
            self.assertIsNone(machine_watch.reachable("build-host"))
            run.return_value = CompletedProcess([], 255, stderr=b"connect failed: Connection timed out")
            self.assertIs(machine_watch.reachable("build-host"), False)

    def test_machine_watcher_only_restores_its_own_changes(self):
        h = Mock()
        watched = {"id": "build", "target": "build-host", "enabled": True}
        manual = {"id": "notes", "target": "notes-host", "enabled": False}
        h.machines.return_value = [watched, manual]
        for _ in range(3):
            machine_watch.step(h, ["build", "notes"], probe=lambda _target: False)
        h.mutate_text.assert_called_once_with("machine", "disable", "build")
        watched["enabled"] = False
        machine_watch.step(h, ["build", "notes"], probe=lambda _target: True)
        self.assertEqual(h.mutate_text.call_count, 2)
        h.mutate_text.assert_called_with("machine", "enable", "build")

    def test_ranking_only_changes_comparable_generated_slots(self):
        a = {"kind": "codex", "model": "model-one"}
        b = {"kind": "claude", "model": "model-two"}
        custom = {"kind": "opencode", "model": "model-custom"}
        file = config_dir() / "slots.json"
        original = {"slots": {"code": a, "code-b1": b, "code-b2": custom},
                    "generated_slots": {"code": a, "code-b1": b}}
        write_json(file, original)
        settings = {"features": ["ranking"], "ranking_apply": True}
        def board():
            return ranking.scores("model,combined_33\nModel One,1\nModel Two,2\nModel Custom,9\n")

        self.assertEqual(ranking.run(settings, source=board), ["code", "code-b1"])
        self.assertEqual(json.loads(file.read_text()), original)
        ranking.run(settings, apply=True, source=board)
        result = json.loads(file.read_text())
        self.assertEqual(result["slots"], {"code": b, "code-b1": a, "code-b2": custom})

    def test_provider_parsers_return_only_meters(self):
        self.assertEqual(usage.claude_snapshot(
            {"rate_limits": {"five_hour": {"used_percentage": 25}, "other": {"used_percentage": 90}}}),
            {"five_hour": 25})
        self.assertEqual(usage.antigravity("Gemini\tWeekly\t65%\treset"), {"weekly": 35})
        self.assertEqual(usage.opencode('{"rolling": {"used": 4, "limit": 10}}'), {"rolling": 40})
        self.assertEqual(usage.percent(float("nan")), None)

    def test_adapter_blocks_mutation_outside_tested_range(self):
        h = Herdr(binary="unused")
        with patch.object(h, "text", return_value="herdr 0.9.6\n") as call:
            with self.assertRaisesRegex(HerdrError, "outside the tested range"):
                h.mutate("tab", "rename", "w1:t1", "sample")
            call.assert_called_once_with("--version")

    def test_adapter_checks_running_server_before_mutation(self):
        h = Herdr(binary="unused")
        status = '{"running":true,"compatible":true,"version":"0.9.6"}'
        with patch.object(h, "text", side_effect=["herdr 0.9.5\n", status]) as call:
            with self.assertRaisesRegex(HerdrError, "server 0.9.6"):
                h.mutate("tab", "rename", "w1:t1", "sample")
            self.assertEqual(call.call_count, 2)
