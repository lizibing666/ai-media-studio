"""Regression tests mapped to independent review IDs."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "rnd" / "lib"))

from helpers import RepoCase, secret_value  # noqa: E402
import deepseek_review as dr  # noqa: E402
import pr_pipeline as pp  # noqa: E402
import rnd_state  # noqa: E402
import rndlib as r  # noqa: E402


class Remediation(RepoCase):
    def resume(self):
        self.run_script("set-control.sh", "resume", "--owner-authorization", "owner resume for tests 2026")

    def test_P1_1_paused_boot_refuses_resume(self):
        res = self.run_script("progress.sh", "boot", expect=3)
        self.assertIn("refuse", res.stdout)
        self.assertIn("paused", res.stdout.lower())

    def test_P1_1_paused_dispatch_refuses_without_write(self):
        before = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        res = subprocess.run(
            [sys.executable, str(self.repo / "scripts/rnd/lib/dispatch.py"), "once"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 3)
        self.assertIn("refuse", res.stdout)
        after = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(before, after)

    def test_P1_1_unauthorized_in_progress_not_resumed(self):
        self.resume()
        self.run_script("ledger.sh", "add-task", "ZZ-U", "未授权进行中", "--priority", "P0", "--note", "n")
        self.run_script("ledger.sh", "task-status", "ZZ-U", "进行中", "--owner-authorization", "owner force ZZ-U auth")
        # Force unauthorized while in progress by rewriting ledger auth column.
        text = (self.repo / "docs/rnd/TASK_LEDGER.md").read_text(encoding="utf-8")
        text = text.replace("| ZZ-U | 未授权进行中 | P0 | 进行中 | 已授权 |",
                            "| ZZ-U | 未授权进行中 | P0 | 进行中 | 未授权 |")
        self.write("docs/rnd/TASK_LEDGER.md", text)
        self.commit("unauth")

        def editor(state, review):
            state = dict(state)
            state["active"] = {
                "task": "ZZ-U", "phase": "develop", "branch": "feat/work",
                "attempt": 0, "owner": "local-agent", "lease_until": "2099-01-01 00:00:00 Asia/Shanghai",
            }
            return state, review

        rnd_state.mutate(self.repo, editor)
        hint = json.loads(self.run_script("progress.sh", "boot").stdout)
        self.assertNotEqual(hint.get("action"), "resume")
        self.assertIn(hint.get("action"), ("blocked", "idle"))

    def test_P2_1_resume_without_active_task(self):
        self.run_script("set-control.sh", "resume", "--owner-authorization", "owner said resume with no active task")
        shown = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(shown["control"]["mode"], "running")

    def test_P2_1_merge_refuses_when_paused(self):
        res = subprocess.run(
            [sys.executable, str(self.repo / "scripts/rnd/lib/pr_pipeline.py"), "merge-if-ready", "--task", "T-1"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 2)
        self.assertIn("paused", res.stderr)

    def test_P2_1_status_change_keeps_fingerprint(self):
        fp0 = self.fingerprint()
        self.run_script("ledger.sh", "task-status", "RND-01", "待审查")
        self.commit("status only")
        self.assertEqual(fp0, self.fingerprint())

    def test_P2_1_auth_change_invalidates_fingerprint(self):
        fp0 = self.fingerprint()
        text = (self.repo / "docs/rnd/TASK_LEDGER.md").read_text(encoding="utf-8")
        text = text.replace("| RND-VERIFY | 云端研发体系真实验证 | P0 | 待审查 | 已授权 |",
                            "| RND-VERIFY | 云端研发体系真实验证 | P0 | 待审查 | 未授权 |")
        self.write("docs/rnd/TASK_LEDGER.md", text)
        self.commit("auth")
        self.assertNotEqual(fp0, self.fingerprint())

    def test_P2_2_rename_marks_dirty(self):
        import review as rev  # noqa: E402

        self.write("tracked.py", "x=1\n")
        self.commit("add")
        self.git("mv", "tracked.py", "moved.py")
        self.assertTrue(rev._dirty_outside_ledgers(self.repo))
        porcelain = self.git("status", "--porcelain")
        self.assertIn("tracked.py", porcelain)
        self.assertIn("moved.py", porcelain)

    def test_P2_3_rnd_state_round_trip_and_conflict_reapply(self):
        def editor(s, rev):
            s = dict(s)
            usage = dict(s.get("usage") or {})
            usage["calls"] = int(usage.get("calls") or 0) + 1
            s["usage"] = usage
            return s, rev

        rnd_state.mutate(self.repo, editor)
        rnd_state.mutate(self.repo, editor)
        pulled = rnd_state.load_state(self.repo)
        self.assertEqual(pulled["usage"]["calls"], 2)

    def test_P2_4_max_tasks_per_day_zero(self):
        self.write("docs/rnd/LIMITS.json", json.dumps({"max_tasks_per_day": 0, "extra_budget_usd": 0}))
        self.resume()
        res = subprocess.run(
            [sys.executable, str(self.repo / "scripts/rnd/lib/dispatch.py"), "once"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 2)
        self.assertIn("max_tasks_per_day", res.stderr + res.stdout)

    def test_P2_5_scan_rejects_any_hit(self):
        bad = "+token sk-" + secret_value() + "\n"
        with self.assertRaises(SystemExit) as ctx:
            dr._scan_or_die(bad, "diff")
        self.assertEqual(ctx.exception.code, 2)

    def test_P2_6_output_path_escape_rejected_before_call(self):
        self.write("docs/rnd/LIMITS.json", json.dumps({
            "extra_budget_usd": 1, "deepseek_real_calls": False, "max_deepseek_calls_per_day": 3,
        }))
        self.env["RND_DEEPSEEK_TEST_INJECT"] = "1"
        self.env["RND_AI_REVIEW_ENABLED"] = "true"
        self.env["AI_PROVIDER"] = "deepseek"
        self.env["AI_API_BASE_URL"] = "http://127.0.0.1:9"
        self.env["AI_API_" + "KEY"] = "stub-secret-value"
        self.env["AI_MODEL"] = "deepseek-chat"
        out = self.run_script(
            "invoke-ai-review.sh", "run", "--task", "T-1", "--developer", "dev",
            "--output", str(self.repo / "tmp" / ".." / "escape.json"),
            expect=2,
        )
        self.assertIn("tmp/", out.stderr)

    def test_P1_2_rejects_wrong_api_host(self):
        cfg = {"AI_PROVIDER": "deepseek", "AI_API_BASE_URL": "http://evil.example", "AI_API_KEY": "x", "AI_MODEL": "m"}
        with self.assertRaises(SystemExit) as ctx:
            dr._validate_endpoint(cfg)
        self.assertEqual(ctx.exception.code, 2)

    def test_P1_2_rejects_real_calls_without_network(self):
        self.write("docs/rnd/LIMITS.json", json.dumps({
            "extra_budget_usd": 1, "deepseek_real_calls": True, "max_deepseek_calls_per_day": 3,
        }))
        self.env["RND_AI_REVIEW_ENABLED"] = "true"
        self.env["AI_PROVIDER"] = "deepseek"
        self.env["AI_API_BASE_URL"] = "https://api.deepseek.com"
        self.env["AI_API_" + "KEY"] = "x"
        self.env["AI_MODEL"] = "deepseek-chat"
        out = self.run_script("invoke-ai-review.sh", "run", "--task", "T-1", "--developer", "dev", expect=2)
        self.assertIn("RND_AI_REVIEW_ALLOW_NETWORK", out.stderr + out.stdout)

    def test_P3_budget_nan_rejected(self):
        with self.assertRaises(SystemExit) as ctx:
            dr._budget({"extra_budget_usd": "nan"})
        self.assertEqual(ctx.exception.code, 2)

    def test_P3_fetch_failure_is_not_empty_state(self):
        self.git("remote", "set-url", "origin", str(self.repo / "missing-remote.git"))
        res = self.run_script("rnd-state.sh", "show", expect=2)
        self.assertIn("无法获取", res.stderr)

    def test_fingerprint_uses_ledger_parser_column_order(self):
        text = (self.repo / "docs/rnd/TASK_LEDGER.md").read_text(encoding="utf-8")
        bind = r._auth_bind_from_text(text)
        self.assertIn(b"RND-VERIFY|", bind)
        self.assertNotIn("待审查".encode("utf-8"), bind)


if __name__ == "__main__":
    unittest.main()
