"""Regression tests mapped to independent review IDs (PR #8)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "rnd" / "lib"))

from helpers import RepoCase, secret_value  # noqa: E402
import control_gate as cg  # noqa: E402
import dispatch as dispatch_mod  # noqa: E402
import pr_pipeline as pp  # noqa: E402
import rnd_state  # noqa: E402
import rndlib as r  # noqa: E402


def _write_progress(repo: Path, active: str, phase: str = "review", attempt: int = 0):
    body = json.dumps({
        "version": 1,
        "active": active,
        "round_tasks": 0,
        "tasks": {active: {"phase": phase, "attempt": attempt, "branch": "feat/work"}},
    }, indent=2)
    repo.joinpath("docs/rnd/PROGRESS.md").write_text(
        f"# p\n\n<!-- rnd:progress:begin -->\n{body}\n<!-- rnd:progress:end -->\n",
        encoding="utf-8",
    )


class Remediation(RepoCase):
    def init_bare_origin(self):
        bare = Path(self.tmp.name) / "remote.git"
        rnd_state.init_bare_remote_for_tests(bare)
        rnd_state.point_origin_at(self.repo, bare)
        return bare

    def test_P1_1_paused_boot_refuses_resume(self):
        _write_progress(self.repo, "RND-01")
        res = self.run_script("progress.sh", "boot", expect=3)
        self.assertIn("refuse", res.stdout)
        self.assertIn("paused", res.stdout.lower())

    def test_P1_1_paused_dispatch_refuses(self):
        _write_progress(self.repo, "RND-01")
        res = subprocess.run(
            [sys.executable, str(self.repo / "scripts/rnd/lib/dispatch.py"), "once"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 3)
        self.assertIn("refuse", res.stdout)

    def test_P1_1_unauthorized_task_not_resumed(self):
        self.write("docs/rnd/CONTROL.md", "mode: running\nupdated: t\nlast_reason: x\nowner_authorization: ok\n")
        _write_progress(self.repo, "RND-X", phase="blocked")
        text = self.repo.joinpath("docs/rnd/TASK_LEDGER.md").read_text(encoding="utf-8")
        text = text.replace("RND-01", "RND-X", 1)
        self.write("docs/rnd/TASK_LEDGER.md", text)
        self.commit("ledger")
        hint = json.loads(subprocess.run(
            [sys.executable, str(self.repo / "scripts/rnd/lib/progress.py"), "boot"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        ).stdout)
        self.assertNotEqual(hint.get("action"), "resume")

    def test_P2_1_merge_refuses_when_paused(self):
        res = subprocess.run(
            [sys.executable, str(self.repo / "scripts/rnd/lib/pr_pipeline.py"), "merge-if-ready",
             "--task", "T-1", "--match-head-commit"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 2)
        self.assertIn("paused", res.stderr)

    def test_P2_1_analyze_ci_same_name_failure(self):
        checks = [
            {"name": "backend", "conclusion": "FAILURE", "status": "COMPLETED"},
            {"name": "backend", "conclusion": "SUCCESS", "status": "COMPLETED"},
            {"name": "rnd", "conclusion": "SUCCESS", "status": "COMPLETED"},
            {"name": "frontend", "conclusion": "SUCCESS", "status": "COMPLETED"},
        ]
        out = pp.analyze_ci(checks)
        self.assertFalse(out["ok"])
        self.assertIn("failed:backend", out["reason"])

    def test_P2_1_task_auth_change_invalidates_fingerprint(self):
        fp0 = self.fingerprint()
        text = self.repo.joinpath("docs/rnd/TASK_LEDGER.md").read_text(encoding="utf-8")
        text = text.replace("RND-VERIFY | 云端", "RND-TST | 云端", 1)
        text = text.replace("| 待审查 | 已授权 | 闸门与持久化", "| 待审查 | 未授权 | 闸门与持久化", 1)
        self.write("docs/rnd/TASK_LEDGER.md", text)
        self.commit("auth")
        self.assertNotEqual(fp0, self.fingerprint())

    def test_P2_2_dirty_rename_source_outside_ledgers(self):
        import review as rev  # noqa: E402

        self.write("tracked.py", "x=1\n")
        self.commit("add")
        (self.repo / "tracked.py").rename(self.repo / "moved.py")
        self.assertTrue(rev._dirty_outside_ledgers(self.repo))

    def test_P2_3_rnd_state_round_trip(self):
        bare = self.init_bare_origin()
        self.assertTrue(bare.is_dir())

        def editor(s, rev):
            s = dict(s)
            s["progress"] = {"version": 1, "active": "RND-01", "tasks": {}, "round_tasks": 1}
            return s, rev

        rnd_state.mutate(self.repo, editor)
        pulled = rnd_state.load_state(self.repo)
        self.assertEqual(pulled["progress"]["active"], "RND-01")

    def test_P2_4_max_tasks_per_round_zero(self):
        self.write("docs/rnd/LIMITS.json", json.dumps({"max_tasks_per_round": 0}))
        self.write("docs/rnd/CONTROL.md", "mode: running\nupdated: t\nlast_reason: x\nowner_authorization: ok\n")
        res = subprocess.run(
            [sys.executable, str(self.repo / "scripts/rnd/lib/dispatch.py"), "once"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 2)
        self.assertIn("max_tasks_per_round", res.stderr + res.stdout)

    def test_P2_5_deepseek_scan_rejects_secret_in_diff(self):
        import deepseek_review as dr  # noqa: E402

        bad = "+export OPENAI_API_KEY=" + secret_value() + "\n"
        with self.assertRaises(SystemExit) as ctx:
            dr._scan_diff(bad)
        self.assertEqual(ctx.exception.code, 2)

    def test_P3_1_commit_fingerprint_head(self):
        head = subprocess.check_output(["git", "-C", str(self.repo), "rev-parse", "HEAD"], text=True).strip()
        fp = r.commit_fingerprint(self.repo, head)
        self.assertIsNotNone(fp)
        self.assertTrue(fp.startswith("sha256:"))

    def test_P3_2_update_pr_skips_blank_title(self):
        plan = {"decision": "update", "branch": "feat/work", "pr": 9, "url": "http://x"}
        r.state_dir(self.repo).mkdir(parents=True, exist_ok=True)
        r.write_json(r.state_dir(self.repo) / "pr-plan.json", plan)
        with mock.patch.object(pp.r, "ROOT", self.repo), mock.patch.object(pp, "gate_local"), mock.patch.object(
            pp, "gh_run",
        ) as gr, mock.patch("pr_pipeline.subprocess.run", return_value=mock.Mock(returncode=0)):
            pp.cmd_create_or_update(["--task", "RND-01"])
            gr.assert_not_called()

    def test_P1_2_rejects_wrong_api_host(self):
        import deepseek_review as dr  # noqa: E402

        cfg = {"AI_PROVIDER": "deepseek", "AI_API_BASE_URL": "http://evil.example", "AI_API_KEY": "x", "AI_MODEL": "m"}
        with self.assertRaises(SystemExit) as ctx:
            dr._validate_endpoint(cfg)
        self.assertEqual(ctx.exception.code, 2)

    def test_P1_2_rejects_real_calls_without_network(self):
        self.write("docs/rnd/LIMITS.json", json.dumps({"extra_budget_usd": 1, "deepseek_real_calls": True, "max_deepseek_calls_per_day": 3}))
        self.env["RND_AI_REVIEW_ENABLED"] = "true"
        self.env["AI_PROVIDER"] = "deepseek"
        self.env["AI_API_BASE_URL"] = "https://api.deepseek.com"
        self.env["AI_API_" + "KEY"] = "x"
        self.env["AI_MODEL"] = "deepseek-chat"
        out = self.run_script("invoke-ai-review.sh", "run", "--task", "T-1", "--developer", "dev", expect=2)
        self.assertIn("RND_AI_REVIEW_ALLOW_NETWORK", out.stderr + out.stdout)

    def test_P2_6_malformed_deepseek_exit_2(self):
        from test_deepseek_review import DeepseekReview  # noqa: E402

        case = DeepseekReview(methodName="test_bad_format")
        case.setUp()
        bare = Path(case.tmp.name) / "remote.git"
        rnd_state.init_bare_remote_for_tests(bare)
        rnd_state.point_origin_at(case.repo, bare)
        try:
            case.limits_allow()
            case.env["RND_DEEPSEEK_TEST_INJECT"] = "1"
            srv, port = case.start_stub("bad")
            case.env_for_stub(port)
            out = case.run_script(
                "invoke-ai-review.sh", "run",
                "--task", "T-1", "--developer", "dev-a",
                "--output", str(case.repo / "tmp/bad.json"),
                "--timeout", "5",
                expect=2,
            )
            self.assertIn("格式无效", out.stderr + out.stdout)
        finally:
            case.tearDown()

    def test_P3_4_merge_requires_match_head_flag(self):
        self.write("docs/rnd/CONTROL.md", "mode: running\nupdated: t\nlast_reason: x\nowner_authorization: ok\n")
        res = subprocess.run(
            [sys.executable, str(self.repo / "scripts/rnd/lib/pr_pipeline.py"), "merge-if-ready", "--task", "T-1"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 2)
        self.assertIn("match-head-commit", res.stderr)


if __name__ == "__main__":
    unittest.main()