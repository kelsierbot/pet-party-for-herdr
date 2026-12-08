"""The compatibility smoke must reach its fake agent inside Herdr panes on Windows."""

import unittest
from unittest.mock import Mock, patch

from tests.smoke import compatibility


class Stop(Exception):
    pass


class WindowsAgentPath(unittest.TestCase):
    def herdr(self):
        h = Mock()
        h.env = {"PET_PARTY_TEST_BIN": "C:\\Temp\\pp-x\\it's\\bin"}
        h.pane_read.return_value = "PET_PARTY_PATH_READY"
        h.start_agent.side_effect = Stop
        return h

    def test_agent_pane_gets_fake_agent_path_before_start(self):
        h = self.herdr()
        with patch.object(compatibility, "WINDOWS", True, create=True), self.assertRaises(Stop):
            compatibility.check_agent(h, {"pane_id": "w1:p2", "tab_id": "w1:t1"})
        names = [call[0] for call in h.method_calls]
        self.assertIn("mutate_text", names)
        self.assertLess(names.index("mutate_text"), names.index("start_agent"))
        args = h.mutate_text.call_args.args
        self.assertEqual(args[:3], ("pane", "run", "w1:p2"))
        self.assertIn("$env:PATH = 'C:\\Temp\\pp-x\\it''s\\bin;' + $env:PATH", args[3])
        self.assertNotIn("PET_PARTY_PATH_READY", args[3])

    def test_wizard_tabs_get_fake_agent_path(self):
        h = self.herdr()
        h.new_tab.return_value = {"pane_id": "w1:p9"}
        with patch.object(compatibility, "WINDOWS", True, create=True):
            with compatibility.agent_tabs(h):
                self.assertEqual(h.new_tab("Pet Party test"), {"pane_id": "w1:p9"})
        self.assertEqual(h.mutate_text.call_args.args[:3], ("pane", "run", "w1:p9"))

    def test_other_systems_keep_the_pane_unchanged(self):
        h = self.herdr()
        with patch.object(compatibility, "WINDOWS", False, create=True), self.assertRaises(Stop):
            compatibility.check_agent(h, {"pane_id": "w1:p2", "tab_id": "w1:t1"})
        h.mutate_text.assert_not_called()


if __name__ == "__main__":
    unittest.main()
