"""Regression tests for paused read-only coordinator inspection."""

import json
import os
import stat
import subprocess
import unittest
from pathlib import Path

from helpers import ROOT, RepoCase
import rnd_state  # noqa: E402


SUCCESS_CI = [
    {"name": "rnd", "conclusion": "SUCCESS", "status": "COMPLETED"},
    {"name": "backend", "conclusion": "SUCCESS", "status": "COMPLETED"},
    {"name": "frontend", "conclusion": "SUCCESS", "status": "COMPLETED"},
]


class Inspect(RepoCase):
    AUTH = "owner authorized init-paused shared state for inspect 2026-12-30"

    def show(self):
        return json.loads(self.run_script("rnd-state.sh", "show").stdout)

    def remote_sha(self):
        res = subprocess.run(
            ["git", "-C", str(self.repo), "ls-remote", "--heads", "origin", "rnd-state"],
            env=self.env, capture_output=True, text=True, check=True,
        )
        return res.stdout.strip()

    def write_prs(self, prs):
        path = Path(self.tmp.name) / "open-prs.json"
        path.write_text(json.dumps(prs), encoding="utf-8")
        return path

    def inspect(self, prs, expect=0):
        path = self.write_prs(prs)
        return self.run_script("inspect.sh", "--open-prs", str(path), expect=expect)

    def seed_paused_leftovers(self):
        self.run_script("set-control.sh", "init-paused", "--owner-authorization", self.AUTH)

        def editor(state, review):
            state = dict(state)
            tasks = dict(state.get("tasks") or {})
            tasks["ZZ-LEFT"] = {
                "id": "ZZ-LEFT",
                "title": "leftover authorized",
                "priority": "P0",
                "status": "待审查",
                "auth": "已授权",
                "note": "paused leftover",
            }
            tasks["ZZ-DONE"] = {
                "id": "ZZ-DONE",
                "title": "done",
                "priority": "P1",
                "status": "已完成",
                "auth": "已授权",
                "note": "",
            }
            state["tasks"] = tasks
            state["active"] = {
                "task": "ZZ-LEFT",
                "phase": "pr",
                "branch": "feat/work",
                "head": "",
                "fingerprint": "",
                "owner": "paused-owner",
                "lease_until": "2099-01-01 00:00:00 Asia/Shanghai",
                "attempt": 0,
            }
            return state, review

        rnd_state.mutate(self.repo, editor)

    def test_paused_inspect_succeeds_without_side_effects(self):
        self.seed_paused_leftovers()
        before = self.show()
        before_sha = self.remote_sha()
        self.assertEqual(before["control"]["mode"], "paused")
        boot = self.run_script("progress.sh", "boot", expect=3)
        bootstrap = self.run_script("bootstrap-from-git.sh", expect=3)
        self.assertIn("refuse", boot.stdout)
        self.assertIn("停止自动推进", bootstrap.stdout)

        prs = [{
            "number": 17,
            "title": "RND leftover PR",
            "body": "ZZ-LEFT",
            "headRefName": "feat/work",
            "url": "https://github.com/example/repo/pull/17",
            "headRefOid": "abc123",
            "statusCheckRollup": SUCCESS_CI,
        }]
        res = self.inspect(prs)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["action"], "inspect")
        self.assertEqual(payload["control"], "paused")
        self.assertIs(payload["readonly"], True)
        self.assertIs(payload["writes_shared_state"], False)
        self.assertIs(payload["dispatches"], False)
        self.assertIs(payload["creates_cloud_agents"], False)
        self.assertIs(payload["creates_prs"], False)
        self.assertIs(payload["merges_prs"], False)
        self.assertIs(payload["resumes"], False)
        self.assertEqual(payload["active"]["task"], "ZZ-LEFT")
        leftover_ids = [row["id"] for row in payload["leftover_tasks"]]
        self.assertIn("ZZ-LEFT", leftover_ids)
        self.assertNotIn("ZZ-DONE", leftover_ids)
        self.assertEqual(payload["open_prs"][0]["number"], 17)
        self.assertEqual(payload["ci"][0]["ok"], True)
        self.assertEqual(payload["scheduling_gates"]["progress_boot"]["exit"], 3)
        self.assertEqual(payload["scheduling_gates"]["progress_boot"]["action"], "refuse")
        self.assertIs(payload["scheduling_gates"]["progress_boot"]["treated_as_inspect_success"], False)
        self.assertEqual(payload["scheduling_gates"]["bootstrap_from_git"]["exit"], 3)
        self.assertIs(payload["scheduling_gates"]["bootstrap_from_git"]["treated_as_inspect_success"], False)
        self.assertIn("不是只读巡检成功", payload["scheduling_gates"]["note"])

        after = self.show()
        self.assertEqual(before, after)
        self.assertEqual(after["control"]["mode"], "paused")
        self.assertEqual(self.remote_sha(), before_sha)

        self.run_script("dispatch.sh", "once", expect=3)
        self.run_script("dispatch-plan.sh", expect=3)
        self.run_script("pr-pipeline.sh", "create-or-update", "--task", "ZZ-LEFT", expect=2)
        merge = subprocess.run(
            ["bash", str(self.repo / "scripts/rnd/pr-pipeline.sh"), "merge-if-ready", "--task", "ZZ-LEFT"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(merge.returncode, 2)
        self.assertIn("paused", merge.stderr)
        resume = subprocess.run(
            ["bash", str(self.repo / "scripts/rnd/set-control.sh"), "resume"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertNotEqual(resume.returncode, 0)
        self.assertEqual(self.show()["control"]["mode"], "paused")
        self.assertEqual(self.remote_sha(), before_sha)

    def test_inspect_does_not_treat_missing_gh_fixture_as_success(self):
        self.seed_paused_leftovers()
        before = self.show()
        bindir = Path(self.tmp.name) / "fail-gh"
        bindir.mkdir()
        gh = bindir / "gh"
        gh.write_text("#!/bin/sh\necho gh-fail >&2\nexit 1\n", encoding="utf-8")
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
        env = dict(self.env)
        env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
        res = subprocess.run(
            ["bash", str(self.repo / "scripts/rnd/inspect.sh")],
            cwd=self.repo, env=env, capture_output=True, text=True,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(self.show(), before)
        self.assertEqual(before["control"]["mode"], "paused")

    def test_running_dispatch_still_works_and_inspect_is_readonly(self):
        self.resume_control()
        self.run_script(
            "ledger.sh", "add-task", "ZZ-RUN", "running inspect", "--priority", "P0", "--note", "run",
            "--owner-authorization", "owner authorized ZZ-RUN task",
        )
        before = self.show()
        inspect = json.loads(self.inspect([]).stdout)
        self.assertEqual(inspect["action"], "inspect")
        self.assertEqual(inspect["control"], "running")
        self.assertIs(inspect["writes_shared_state"], False)
        self.assertEqual(self.show(), before)
        plan = json.loads(self.run_script("dispatch-plan.sh").stdout)
        self.assertEqual(plan["action"], "plan")
        self.assertEqual(plan["spawn"]["role"], "developer")
        boot = json.loads(self.run_script("progress.sh", "boot").stdout)
        self.assertIn(boot["action"], ("idle", "resume"))
        self.assertEqual(self.show()["control"]["mode"], "running")

    def test_inspect_source_never_writes_or_resumes(self):
        text = (ROOT / "scripts" / "rnd" / "lib" / "inspect.py").read_text(encoding="utf-8")
        self.assertNotIn("rnd_state.mutate", text)
        self.assertNotIn("CreateAgent", text)
        self.assertNotIn("set-control.sh\", \"resume\"", text)
        self.assertNotIn('observe_script(root, "dispatch.sh"', text)
        self.assertNotIn("create-or-update", text)
        self.assertNotIn("merge-if-ready", text)
        self.assertIn("treated_as_inspect_success", text)
        script = ROOT / "scripts" / "rnd" / "inspect.sh"
        self.assertTrue(script.is_file())
        self.assertTrue(script.stat().st_mode & stat.S_IXUSR)

    def test_coordinator_prompt_names_independent_inspect_path(self):
        text = (ROOT / "docs" / "rnd" / "AUTOMATION_COORDINATOR.md").read_text(encoding="utf-8")
        self.assertIn("scripts/rnd/inspect.sh", text)
        self.assertIn("不要忽略这两个退出码，也不要把它们改写成 0", text)
        self.assertIn("独立只读巡检", text)
        self.assertNotIn("若开关为 paused，或 bootstrap / boot 退出码非 0", text)


if __name__ == "__main__":
    unittest.main()
