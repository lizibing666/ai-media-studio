"""Regression tests for bootstrap-from-git.sh exit codes."""

import json
import unittest

from helpers import RepoCase


class BootstrapFromGit(RepoCase):
    def test_paused_bootstrap_exits_with_boot_code(self):
        before = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        res = self.run_script("bootstrap-from-git.sh", expect=3)
        self.assertIn("boot_exit: 3", res.stdout)
        self.assertIn("refuse", res.stdout)
        self.assertIn("停止自动推进", res.stdout)
        self.assertNotIn("scripts/rnd/dispatch-plan.sh", res.stdout)
        self.assertNotIn("scripts/rnd/dispatch.sh once", res.stdout)
        after = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(before, after)
        self.assertEqual(after["control"]["mode"], "paused")

    def test_running_bootstrap_exits_zero_and_lists_dispatch(self):
        self.resume_control()
        res = self.run_script("bootstrap-from-git.sh", expect=0)
        self.assertIn("boot_exit: 0", res.stdout)
        self.assertIn("scripts/rnd/dispatch-plan.sh", res.stdout)
        self.assertIn("scripts/rnd/agent-handoff.sh plan", res.stdout)
        self.assertIn("scripts/rnd/dispatch.sh once", res.stdout)
        shown = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(shown["control"]["mode"], "running")


if __name__ == "__main__":
    unittest.main()
