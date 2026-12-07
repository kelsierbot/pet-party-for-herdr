"""Tab label rules (local configuration). Run: python3 -m unittest tests.test_tabnames"""
import unittest

from pet_party import tabnames as tn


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


class Step(unittest.TestCase):
    def setUp(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "tabs.json"

    def test_keep_tabs_untouched_and_job_tab_follows_agents(self):
        tabs = [{"tab_id": "w1:t1", "workspace_id": "w1", "number": 1, "label": "1"},
                {"tab_id": "w1:t2", "workspace_id": "w1", "number": 2, "label": "pets"},
                {"tab_id": "w1:t3", "workspace_id": "w1", "number": 3, "label": "agent log"},
                {"tab_id": "w1:t4", "workspace_id": "w1", "number": 4, "label": "sample-status"}]
        h = FakeHerdr(tabs, [ag("main", "idle", tab="w1:t1"),
                             ag("sample-review", "done", pane="w1:p9", tab="w1:t4")])
        n = tn.Namer(h, path=self.path)
        n.save = lambda: None
        n.step(0)
        self.assertEqual(dict(h.renames), {"w1:t1": "1 ◦", "w1:t4": "✓ sample-review"})

    def test_owner_rename_pins_until_agents_change(self):
        tabs = [{"tab_id": "w1:t1", "workspace_id": "w1", "number": 1, "label": "1"},
                {"tab_id": "w1:t4", "workspace_id": "w1", "number": 4, "label": "job"}]
        agents = [ag("a", "done", pane="w1:p5", tab="w1:t4")]
        h = FakeHerdr(tabs, agents)
        n = tn.Namer(h, path=self.path)
        n.save = lambda: None
        n.step(0)
        tabs[1]["label"] = "my notes"               # the owner renames it
        n.step(1)
        self.assertEqual(tabs[1]["label"], "✓ my notes")
        agents.append(ag("b", "idle", pane="w1:p6", tab="w1:t4"))
        n.step(2)
        self.assertEqual(tabs[1]["label"], "✓ a ◦ b")


if __name__ == "__main__":
    unittest.main()
