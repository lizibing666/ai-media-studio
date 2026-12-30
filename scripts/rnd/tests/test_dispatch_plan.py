"""Regression tests for the read-only coordinator dispatch plan."""

import json
import stat
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import ROOT, RepoCase
import rnd_state  # noqa: E402


class DispatchPlan(RepoCase):
    def plan(self, expect=0):
        return self.run_script("dispatch-plan.sh", expect=expect)

    def show(self):
        return json.loads(self.run_script("rnd-state.sh", "show").stdout)

    def test_paused_refuses_without_write(self):
        before = self.show()
        res = self.plan(expect=3)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["action"], "refuse")
        self.assertEqual(payload["control"], "paused")
        self.assertIs(payload["creates_cloud_agents"], False)
        self.assertIs(payload["resumes"], False)
        self.assertIs(payload["writes_shared_state"], False)
        self.assertEqual(payload["spawn"]["role"], "none")
        self.assertEqual(payload["spawn"]["must_separate_from"], [])
        self.assertIn("collect_command", payload["spawn"])
        self.assertIn("forbidden", payload["spawn"])
        self.assertEqual(self.show(), before)
        self.assertEqual(before["control"]["mode"], "paused")
        loop1 = next(step for step in payload["loop"] if step["id"] == 1)
        self.assertIn("退出码 3", loop1["paused"])
        self.assertNotIn("允许只安装依赖和读取状态", loop1["paused"])
        loop2 = next(step for step in payload["loop"] if step["id"] == 2)
        self.assertIn("agent-handoff.sh plan", loop2["paused"])

    def test_paused_create_or_update_and_merge_still_refuse(self):
        self.run_script("pr-pipeline.sh", "create-or-update", "--task", "T-1", expect=2)
        res = subprocess.run(
            [sys.executable, str(self.repo / "scripts/rnd/lib/pr_pipeline.py"), "merge-if-ready", "--task", "T-1"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 2)
        self.assertIn("paused", res.stderr)

    def test_running_idle_plan_does_not_write_or_resume(self):
        self.resume_control()
        self.run_script(
            "ledger.sh", "add-task", "ZZ-PLAN", "infra plan", "--priority", "P0", "--note", "plan",
            "--owner-authorization", "owner authorized ZZ-PLAN task",
        )
        before = self.show()
        payload = json.loads(self.plan().stdout)
        after = self.show()
        self.assertEqual(before, after)
        self.assertEqual(after["control"]["mode"], "running")
        self.assertIsNone(after.get("active"))
        self.assertEqual(payload["action"], "plan")
        self.assertEqual(payload["kind"], "next")
        self.assertEqual(payload["task"], "ZZ-PLAN")
        self.assertEqual(payload["spawn"]["role"], "developer")
        self.assertIn("must_separate_from", payload["spawn"])
        self.assertTrue(payload["spawn"]["checkout"])
        self.assertTrue(payload["spawn"]["prompt"])
        self.assertIn("agent-handoff.sh collect", payload["spawn"]["collect_command"])
        self.assertTrue(payload["spawn"]["forbidden"])
        self.assertIs(payload["creates_cloud_agents"], False)
        self.assertIs(payload["resumes"], False)
        self.assertIs(payload["writes_shared_state"], False)
        self.assertIn("dispatch.sh once", " ".join(payload["steps"]))
        self.assertTrue(any(step["id"] == 7 and "create-or-update" in " ".join(step["commands"]) for step in payload["loop"]))

    def test_review_phase_spawns_independent_reviewer(self):
        self.resume_control()
        self.run_script(
            "ledger.sh", "add-task", "ZZ-REV", "review plan", "--priority", "P0", "--note", "plan",
            "--owner-authorization", "owner authorized ZZ-REV task",
        )
        self.run_script("ledger.sh", "task-status", "ZZ-REV", "待审查")

        def editor(state, review):
            state = dict(state)
            state["active"] = {
                "task": "ZZ-REV",
                "phase": "review",
                "branch": "feat/work",
                "head": "",
                "fingerprint": "",
                "owner": "test-agent",
                "lease_until": "2099-01-01 00:00:00 Asia/Shanghai",
                "attempt": 0,
            }
            return state, review

        rnd_state.mutate(self.repo, editor)
        before = self.show()
        payload = json.loads(self.plan().stdout)
        self.assertEqual(self.show(), before)
        self.assertEqual(payload["action"], "plan")
        self.assertEqual(payload["kind"], "resume")
        self.assertEqual(payload["spawn"]["role"], "independent-reviewer")
        self.assertTrue(payload["spawn"]["separate_from_developer"])
        self.assertTrue(payload["spawn"]["developer_must_not_review"])
        self.assertIn("developer", payload["spawn"]["must_separate_from"])
        self.assertIn("feat/work", payload["spawn"]["checkout"])
        self.assertTrue(payload["spawn"]["prompt"])
        self.assertIn("independent-reviewer", payload["spawn"]["collect_command"])
        self.assertIn("独立审查", payload["on_review_failure"]["reviewer"])
        self.assertIn("不得自行宣布复审通过", payload["on_review_failure"]["developer"])

    def test_product_preview_is_blocked(self):
        self.resume_control()
        self.run_script(
            "ledger.sh", "add-task", "P-99-SUB", "字幕生成", "--priority", "P0", "--note", "product",
            "--owner-authorization", "owner authorized P-99-SUB task",
        )
        before = self.show()
        res = self.plan(expect=2)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["action"], "blocked")
        self.assertEqual(self.show(), before)
        self.assertIsNone(before.get("active"))

    def test_cloud_bootstrap_script_is_present(self):
        script = ROOT / "scripts" / "rnd" / "cloud-bootstrap.sh"
        self.assertTrue(script.is_file())
        self.assertTrue(script.stat().st_mode & stat.S_IXUSR)
        text = script.read_text(encoding="utf-8")
        self.assertIn("setup-worktree.sh", text)
        self.assertNotIn("set-control.sh resume", text)

    def test_plan_script_source_never_creates_agents_or_resumes(self):
        text = (ROOT / "scripts" / "rnd" / "lib" / "dispatch_plan.py").read_text(encoding="utf-8")
        self.assertNotIn("rnd_state.mutate", text)
        self.assertNotIn("CreateAgent", text)
        self.assertNotIn("cursor.com", text)
        self.assertIn("creates_cloud_agents", text)
        self.assertIn("must_separate_from", text)
        self.assertIn("collect_command", text)
        self.assertNotIn('["bash", str(root / "scripts/rnd/set-control.sh")', text)
        self.assertNotIn("set-control.sh\", \"resume\"", text)


if __name__ == "__main__":
    unittest.main()
