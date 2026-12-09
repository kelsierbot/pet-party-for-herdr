"""Tab label rules (local configuration). Run: python3 -m unittest tests.test_tabnames"""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pet_party import pets, slots
from pet_party import tabnames as tn
from pet_party.paths import config_dir, write_json

CORAL, GREEN, BLUE, VIOLET = (pets.RAMP_MARK[r] for r in (pets.CORAL, pets.GREEN, pets.BLUE, pets.VIOLET))


def ag(name, st, kind="claude", pane="w1:p1", tab="w1:t2"):
    return {"name": name, "agent_status": st, "agent": kind, "pane_id": pane, "tab_id": tab}


class FakeHerdr:
    def __init__(self, tabs, agents):
        self.tabs, self.agent_rows, self.renames = tabs, agents, []

    def json(self, *args):
        if args == ("tab", "list"):
            return {"tabs": self.tabs}
        raise AssertionError(args)

    def agents(self):
        return self.agent_rows

    def mutate(self, area, action, tab_id, label):
        assert (area, action) == ("tab", "rename")
        self.renames.append((tab_id, label))
        for tab in self.tabs:
            if tab["tab_id"] == tab_id:
                tab["label"] = label


class Render(unittest.TestCase):
    def test_one_agent_states(self):
        self.assertEqual(tn.render(None, [ag("job", "done")], 0, False), "✓ job")
        self.assertEqual(tn.render(None, [ag("job", "blocked")], 0, False), "! job")
        self.assertEqual(tn.render(None, [ag("job", "idle")], 0, False), "◦ job")
        self.assertEqual(tn.render(None, [ag("job", "working")], 2, False), "⠹ job")

    def test_kind_spinners_differ(self):
        frames = {k: tn.render(None, [ag("j", "working", kind=k)], 1, False)[0]
                  for k in ("claude", "codex", "opencode")}
        self.assertEqual(len(set(frames.values())), 3)

    def test_two_agents_and_short_form(self):
        two = [ag("sample-build", "done"), ag("sample-review", "blocked", pane="w1:p2")]
        self.assertEqual(tn.render(None, two, 0, False), "✓ sample-build ! sample-review")
        three = two + [ag("a-very-long-agent-name", "idle", pane="w1:p3")]
        self.assertEqual(tn.render(None, three, 0, False), "✓!◦ sample-build +2")

    def test_main_and_empty(self):
        self.assertEqual(tn.render("1", [ag("x", "done"), ag("y", "idle")], 0, True), "1 ✓◦")
        self.assertEqual(tn.render("1", [], 0, True), "1")
        self.assertEqual(tn.render(None, [], 0, False), tn.EMPTY)

    def test_strip_icons(self):
        self.assertEqual(tn.strip_icons("⠹⣯✓ sample-build +2"), "sample-build")
        self.assertEqual(tn.strip_icons("1 ◦⠋⠋"), "1")
        self.assertEqual(tn.strip_icons(CORAL + GREEN + " ✓ sample-build"), "sample-build")


class Colour(unittest.TestCase):
    def test_marker_has_the_pet_colour_of_each_kind(self):
        marks = {kind: tn.render(None, [ag("job", "done", kind=kind)], 0, False, {})
                 for kind in ("claude", "codex", "agy", "opencode")}
        self.assertEqual(marks, {"claude": CORAL + " ✓ job", "codex": GREEN + " ✓ job",
                                 "agy": BLUE + " ✓ job", "opencode": VIOLET + " ✓ job"})

    def test_marker_and_pet_use_the_same_ramp(self):
        from pet_party.fleet import agent_species
        for kind, ramp in (("claude", pets.CORAL), ("codex", pets.GREEN),
                           ("agy", pets.BLUE), ("opencode", pets.VIOLET)):
            species = agent_species({"agent": kind, "name": "job"}, {})
            self.assertEqual(tuple(pets.SPECIES[species]["ramp"]), ramp)
            self.assertEqual(pets.tab_mark(species), pets.RAMP_MARK[ramp])

    def test_slot_model_decides_like_the_pets_pane(self):
        saved = {"code": {"kind": "agy", "model": "gpt-sample"}}
        row = ag("code@1a2b3c4d", "idle", kind="agy")
        self.assertEqual(tn.render(None, [row], 0, False, saved), GREEN + " ◦ code@1a2b3c4d")
        self.assertEqual(tn.render(None, [row], 0, False, {}), BLUE + " ◦ code@1a2b3c4d")

    def test_one_marker_for_each_colour_and_main_tab(self):
        rows = [ag("a", "done"), ag("b", "idle", pane="w1:p2"), ag("c", "done", kind="codex", pane="w1:p3")]
        self.assertEqual(tn.render(None, rows, 0, False, {}), CORAL + GREEN + " ✓ a ◦ b ✓ c")
        self.assertEqual(tn.render("1", rows[:1], 0, True, {}), CORAL + " 1 ✓")
        self.assertEqual(tn.render(None, [], 0, False, {}), tn.EMPTY)

    def test_unknown_kind_and_colour_off_have_no_marker(self):
        self.assertEqual(pets.tab_mark("no-such-pet"), "")
        self.assertEqual(tn.render(None, [ag("job", "done")], 0, False, None), "✓ job")


class Step(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "tabs.json"
        home = patch.dict(os.environ, {"PET_PARTY_CONFIG_DIR": str(Path(temp.name) / "cfg")})
        home.start()
        self.addCleanup(home.stop)

    def test_keep_tabs_untouched_and_job_tab_follows_agents(self):
        tabs = [{"tab_id": "w1:t1", "workspace_id": "w1", "number": 1, "label": "1"},
                {"tab_id": "w1:t2", "workspace_id": "w1", "number": 2, "label": "pets"},
                {"tab_id": "w1:t3", "workspace_id": "w1", "number": 3, "label": "agent log"},
                {"tab_id": "w1:t4", "workspace_id": "w1", "number": 4, "label": "sample-status"}]
        h = FakeHerdr(tabs, [ag("main", "idle", tab="w1:t1"),
                             ag("sample-review", "done", pane="w1:p9", tab="w1:t4")])
        n = tn.Namer(h, path=self.path, colour=True)
        n.save = lambda: None
        n.step(0)
        self.assertEqual(dict(h.renames), {"w1:t1": CORAL + " 1 ◦", "w1:t4": CORAL + " ✓ sample-review"})

    def test_colour_off_keeps_plain_labels(self):
        tabs = [{"tab_id": "w1:t1", "workspace_id": "w1", "number": 1, "label": "1"},
                {"tab_id": "w1:t4", "workspace_id": "w1", "number": 4, "label": "sample-status"}]
        h = FakeHerdr(tabs, [ag("sample-review", "done", pane="w1:p9", tab="w1:t4")])
        n = tn.Namer(h, path=self.path)          # the default: no colour marker
        n.save = lambda: None
        n.step(0)
        self.assertEqual(dict(h.renames), {"w1:t4": "✓ sample-review"})

    def test_new_slot_tab_label_follows_its_agent(self):
        tabs = [{"tab_id": "w1:t1", "workspace_id": "w1", "number": 1, "label": "1"},
                {"tab_id": "w1:t5", "workspace_id": "w1", "number": 5, "label": GREEN + " code@1a2b3c4d"}]
        agents = []
        h = FakeHerdr(tabs, agents)
        n = tn.Namer(h, path=self.path, colour=True)
        n.save = lambda: None
        n.step(0)                                   # the agent has not started yet
        self.assertEqual(tabs[1]["label"], GREEN + " code@1a2b3c4d")
        agents.append(ag("code@1a2b3c4d", "working", kind="codex", pane="w1:p7", tab="w1:t5"))
        n.step(1)
        self.assertEqual(tabs[1]["label"], GREEN + " " + tn.SPIN["codex"][1] + " code@1a2b3c4d")

    def test_owner_rename_pins_until_agents_change(self):
        tabs = [{"tab_id": "w1:t1", "workspace_id": "w1", "number": 1, "label": "1"},
                {"tab_id": "w1:t4", "workspace_id": "w1", "number": 4, "label": "job"}]
        agents = [ag("a", "done", pane="w1:p5", tab="w1:t4")]
        h = FakeHerdr(tabs, agents)
        n = tn.Namer(h, path=self.path, colour=True)
        n.save = lambda: None
        n.step(0)
        tabs[1]["label"] = "my notes"               # the owner renames it
        n.step(1)
        self.assertEqual(tabs[1]["label"], CORAL + " ✓ my notes")
        agents.append(ag("b", "idle", pane="w1:p6", tab="w1:t4"))
        n.step(2)
        self.assertEqual(tabs[1]["label"], CORAL + " ✓ a ◦ b")


class LaunchHerdr:
    """Records the Herdr calls of slots.launch."""

    def __init__(self):
        self.calls = []

    def json(self, *args):
        self.calls.append(("json", *args))
        return {"pane": {"pane_id": "w1:p1"}}

    def new_tab(self, label, cwd=None, workspace=None):
        self.calls.append(("new_tab", label, cwd))
        return {"pane_id": "w1:p7", "terminal_id": "term_7", "tab_id": "w1:t5"}

    def mutate(self, *args):
        self.calls.append(("mutate", *args))
        return {"pane": {"pane_id": "w1:p8", "terminal_id": "term_8", "tab_id": "w1:t1"}}

    def start_agent(self, name, kind, pane, args=()):
        self.calls.append(("start_agent", kind, pane))


class Launch(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = patch.dict(os.environ, {"PET_PARTY_CONFIG_DIR": str(Path(temp.name) / "cfg"),
                                       "PET_PARTY_STATE_DIR": str(Path(temp.name) / "state")})
        home.start()
        self.addCleanup(home.stop)
        write_json(config_dir() / "slots.json", {"slots": {
            "code": {"kind": "codex", "model": "", "args": []}}})

    def test_default_is_a_new_tab_and_no_split(self):
        h = LaunchHerdr()
        name = slots.launch(h, {"features": ["slots"]}, "code")
        self.assertEqual(h.calls, [("new_tab", name, None), ("start_agent", "codex", "w1:p7")])

    def test_colour_on_gives_the_tab_the_pet_colour(self):
        h = LaunchHerdr()
        name = slots.launch(h, {"features": ["slots"], "tab_colours": True}, "code")
        self.assertEqual(h.calls[0], ("new_tab", GREEN + " " + name, None))

    def test_pane_option_and_split_setting_keep_the_old_layout(self):
        h = LaunchHerdr()
        slots.launch(h, {"features": ["slots"]}, "code", base="w1:p3")
        self.assertEqual(h.calls, [("mutate", "pane", "split", "w1:p3", "--direction", "right"),
                                   ("start_agent", "codex", "w1:p8")])
        h = LaunchHerdr()
        slots.launch(h, {"features": ["slots"], "agent_layout": "split"}, "code")
        self.assertEqual(h.calls, [("json", "pane", "current"),
                                   ("mutate", "pane", "split", "w1:p1", "--direction", "right"),
                                   ("start_agent", "codex", "w1:p8")])


if __name__ == "__main__":
    unittest.main()
