"""Router: skip full plans, keep the preferred model, and plan re-runs at reset times."""

import json
import os
import plistlib
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pet_party import limits, reruns, routing
from pet_party.paths import config_dir, write_json
from pet_party.providers import usage

NOW = 1_800_000_000
SLOTS = {
    "code": {"kind": "claude", "model": "model-big"},
    "code-b1": {"kind": "codex", "model": "model-mid"},
    "code-b2": {"kind": "opencode", "model": "model-small"},
    "ask": {"kind": "codex", "model": "model-mid"},
    "ask-b1": {"kind": "agy", "model": "model-ask"},
}
SETTINGS = {"features": ["slots", "limits"], "manager": "none",
            "service_argv": ["/py", "/launch.py", "service", "--config-dir", "/c", "--state-dir", "/s"]}


class RouteTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        patches = patch.dict(os.environ, {"PET_PARTY_CONFIG_DIR": str(self.home / "cfg"),
                                          "PET_PARTY_STATE_DIR": str(self.home / "state")})
        patches.start()
        self.addCleanup(patches.stop)

    def test_first_slot_full_records_preferred_and_uses_backup(self):
        jobs = routing.route(SLOTS, {"claude": {"five_hour": 100, "seven_day": 40}},
                             {"claude": {"five_hour": NOW + 3600}}, now=NOW)
        code = jobs["code"]
        self.assertEqual(code["in_use"], "code-b1")
        self.assertEqual(code["model"], "model-mid")
        self.assertEqual(code["preferred"], {"slot": "code", "model": "model-big", "plan": "Claude Code",
                                             "reason": "Claude Code 5-hour limit full",
                                             "back_at": NOW + 3600})
        self.assertNotIn("preferred", jobs["ask"])

    def test_backup_slot_full_is_recorded_too(self):
        jobs = routing.route(SLOTS, {"claude": {"seven_day": 100}, "codex": {"primary": 100}},
                             {"codex": {"primary": NOW + 600}}, now=NOW)
        code = jobs["code"]
        self.assertEqual(code["in_use"], "code-b2")
        self.assertEqual([skip["slot"] for skip in code["skipped"]], ["code", "code-b1"])
        self.assertIsNone(code["skipped"][0]["back_at"])        # weekly reset unknown
        self.assertEqual(code["skipped"][1]["back_at"], NOW + 600)
        self.assertEqual(jobs["ask"]["in_use"], "ask-b1")
        self.assertEqual(jobs["ask"]["preferred"]["slot"], "ask")

    def test_two_full_windows_wait_for_the_later_reset(self):
        status = routing.plan_status("claude", {"claude": {"five_hour": 100, "seven_day": 100}},
                                     {"claude": {"five_hour": NOW + 60, "seven_day": NOW + 9000}}, 100, NOW)
        self.assertEqual(status, ("Claude Code 5-hour, weekly limit full", NOW + 9000))

    def test_reruns_are_reset_plus_five_minutes(self):
        jobs = routing.route(SLOTS, {"claude": {"five_hour": 100}, "codex": {"primary": 100}},
                             {"claude": {"five_hour": NOW + 3600}, "codex": {"primary": NOW + 600}}, now=NOW)
        self.assertEqual(routing.reruns(jobs, NOW), [NOW + 900, NOW + 3900])

    def test_record_and_resolve_follow_the_route_until_reset(self):
        write_json(config_dir() / "slots.json", {"slots": SLOTS})

        def source(resets):
            resets["claude"] = {"five_hour": NOW + 3600}
            return {"claude": {"five_hour": 100}}

        state = routing.record(SETTINGS, now=NOW, source=source)
        self.assertEqual(state["reruns"], [NOW + 3900])
        self.assertEqual(routing.resolve("code", now=NOW)[0], "code-b1")
        self.assertEqual(routing.resolve("code-b1", now=NOW), ("code-b1", None))
        # After the reset the preferred slot is back.
        self.assertEqual(routing.resolve("code", now=NOW + 3601), ("code", None))
        self.assertTrue(routing.due(state, NOW + 3900))
        self.assertFalse(routing.due(state, NOW + 3899))

    def test_service_step_routes_again_when_a_rerun_is_due(self):
        write_json(config_dir() / "slots.json", {"slots": SLOTS})
        calls = []

        def source(resets):
            calls.append(1)
            resets["claude"] = {"five_hour": NOW + 60}
            return {"claude": {"five_hour": 100}}

        with patch.object(routing, "collect", side_effect=lambda s, h, r: source(r)):
            routing.service_step(SETTINGS, now=NOW)
            routing.service_step(SETTINGS, now=NOW + 120)
            self.assertEqual(len(calls), 1)
            routing.service_step(SETTINGS, now=NOW + 360)
            self.assertEqual(len(calls), 2)

    def test_display_shows_preferred_dimmed_and_model_in_use(self):
        jobs = routing.route(SLOTS, {"claude": {"five_hour": 100}}, {"claude": {"five_hour": NOW + 3600}}, now=NOW)
        state = {"time": NOW, "jobs": jobs, "reruns": routing.reruns(jobs, NOW)}
        styled = routing.render(state, style=True, now=NOW)
        self.assertIn(f"{routing.DIM}model-big (Claude Code){routing.CLEAR}", styled)
        self.assertIn("limit full, back ", styled)
        self.assertIn("in use now: model-mid (Codex / ChatGPT)", styled)
        plain = routing.render(state, style=False, now=NOW)
        self.assertIn("[skipped] model-big", plain)
        self.assertNotIn("\x1b", plain)
        page = limits.render({"claude": {"five_hour": 100}}, state, style=False)
        self.assertIn("in use now: model-mid", page)

    def test_route_argv_replaces_the_service_command(self):
        self.assertEqual(routing.route_argv(SETTINGS),
                         ["/py", "/launch.py", "route", "--config-dir", "/c", "--state-dir", "/s"])


class ResetParserTest(unittest.TestCase):
    def test_reset_formats(self):
        self.assertEqual(usage.reset_time({"resets_at": 1796953880}), 1796953880)
        self.assertEqual(usage.reset_time({"resetAt": 1796953880000}), 1796953880)
        self.assertEqual(usage.reset_time({"resets_at": "2026-12-08T12:00:00Z"}), 1796731200)
        self.assertEqual(usage.reset_time({"resets_in_seconds": 30}, now=100), 130)
        self.assertIsNone(usage.reset_time({"resets_at": True}))

    def test_claude_and_codex_readers_fill_resets(self):
        resets = {}
        usage.claude_snapshot({"rate_limits": {"five_hour": {"used_percentage": 100, "resets_at": NOW}}}, resets)
        self.assertEqual(resets, {"five_hour": NOW})
        with TemporaryDirectory() as folder:
            day = Path(folder) / "sessions" / "2026" / "12" / "08"
            day.mkdir(parents=True)
            row = {"payload": {"rate_limits": {"primary": {"used_percent": 100, "resets_at": NOW}}}}
            (day / "s.jsonl").write_text(json.dumps(row) + "\n")
            found = {}
            self.assertEqual(usage.codex(Path(folder), found), {"primary": 100})
            self.assertEqual(found, {"primary": NOW})

    def test_remote_resets_are_cleaned(self):
        self.assertEqual(limits.clean_resets({"codex": {"primary": NOW, "bad": 1, "secondary": "x"},
                                              "other": {"primary": 5}}, ["codex"]),
                         {"codex": {"primary": NOW}})


def ok(*args, **kwargs):
    return CompletedProcess(args, 0, b"", b"")


class RerunScheduleTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        patches = patch.dict(os.environ, {"PET_PARTY_STATE_DIR": str(self.home / "state")})
        patches.start()
        self.addCleanup(patches.stop)
        self.argv = ["/py", "/launch.py", "route"]

    def test_systemd_one_shot_timer(self):
        with patch.object(reruns, "run", side_effect=ok) as call:
            rows = reruns.schedule("systemd", self.argv, [NOW + 900], now=NOW)
        self.assertTrue(rows[0][2])
        create = [c.args for c in call.call_args_list if c.args[0] == "systemd-run"][0]
        self.assertIn("--user", create)
        self.assertTrue(any(a.startswith("--on-calendar=") for a in create))
        self.assertEqual(list(create[-3:]), self.argv)

    def test_past_times_are_skipped(self):
        with patch.object(reruns, "run", side_effect=ok) as call:
            self.assertEqual(reruns.schedule("systemd", self.argv, [NOW - 1], now=NOW), [])
        call.assert_not_called()

    def test_launchd_job_runs_once_and_is_cleaned(self):
        with patch.object(reruns, "launchd_dir", return_value=self.home / "agents"), \
                patch.object(reruns, "launchd_domain", return_value="gui/1"), \
                patch.object(reruns, "run", side_effect=ok):
            reruns.schedule("launchd", self.argv, [NOW + 900], now=NOW)
            files = list((self.home / "agents").glob("*.plist"))
            self.assertEqual(len(files), 1)
            job = plistlib.loads(files[0].read_bytes())
            self.assertEqual(job["ProgramArguments"], self.argv)
            self.assertEqual(set(job["StartCalendarInterval"]), {"Month", "Day", "Hour", "Minute"})
            reruns.cleanup_launchd(now=NOW + 1000)
            self.assertEqual(list((self.home / "agents").glob("*.plist")), [])

    def test_windows_task_deletes_itself(self):
        seen = {}

        def capture(*args, **kwargs):
            if args[0] == "schtasks":
                seen["xml"] = Path(args[args.index("/XML") + 1]).read_bytes()
            return ok(*args)

        with patch.object(reruns, "run", side_effect=capture):
            rows = reruns.schedule("windows", self.argv, [NOW + 900], now=NOW)
        self.assertTrue(rows[0][2])
        root = ET.fromstring(seen["xml"].decode("utf-16"))
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        self.assertIsNotNone(root.find("t:Triggers/t:TimeTrigger/t:StartBoundary", ns))
        self.assertEqual(root.find("t:Settings/t:DeleteExpiredTaskAfter", ns).text, "PT0S")
        self.assertEqual(list((self.home / "state").glob("route-*.xml")), [])

    def test_cron_and_manual_use_the_service_check(self):
        with patch.object(reruns, "run", side_effect=ok) as call:
            rows = reruns.schedule("cron", self.argv, [NOW + 900], now=NOW)
        call.assert_not_called()
        self.assertEqual(rows, [(NOW + 900, "service check each minute", True)])


if __name__ == "__main__":
    unittest.main()
