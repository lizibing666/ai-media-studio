"""Regression tests for Cloud Agent lifecycle handoff."""

import json
import unittest
from pathlib import Path

from helpers import ROOT, RepoCase
import rnd_state  # noqa: E402


class AgentHandoff(RepoCase):
    def show(self):
        return json.loads(self.run_script("rnd-state.sh", "show").stdout)

    def add_task(self, task_id, title="handoff"):
        self.run_script(
            "ledger.sh", "add-task", task_id, title, "--priority", "P0", "--note", "handoff",
            "--owner-authorization", f"owner authorized {task_id} task",
        )

    def set_active(self, task_id, **fields):
        def editor(state, review):
            state = dict(state)
            active = {
                "task": task_id,
                "phase": "develop",
                "branch": "feat/work",
                "head": "",
                "fingerprint": "",
                "owner": "test-agent",
                "lease_until": "2099-01-01 00:00:00 Asia/Shanghai",
                "attempt": 0,
            }
            active.update(fields)
            state["active"] = active
            return state, review

        rnd_state.mutate(self.repo, editor)

    def write_result(self, name, payload):
        path = Path(self.out)
        path.mkdir(parents=True, exist_ok=True)
        file = path / name
        file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return str(file)

    def test_paused_plan_and_next_refuse_without_write(self):
        before = self.show()
        plan = json.loads(self.run_script("agent-handoff.sh", "plan", expect=3).stdout)
        nxt = json.loads(self.run_script("agent-handoff.sh", "next", expect=3).stdout)
        self.assertEqual(plan["action"], "refuse")
        self.assertEqual(nxt["action"], "refuse")
        self.assertEqual(plan["spawn"]["role"], "none")
        self.assertIs(plan["creates_cloud_agents"], False)
        self.assertEqual(self.show(), before)

    def test_paused_writes_refuse(self):
        before = self.show()
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "developer", "--agent-id", "dev-1", "--task", "T-1",
            expect=2,
        )
        result = self.write_result("paused.json", {
            "role": "developer", "agent_id": "dev-1", "task": "T-1",
            "conclusion": "develop_complete",
        })
        self.run_script(
            "agent-handoff.sh", "collect",
            "--role", "developer", "--agent-id", "dev-1", "--result-file", result,
            expect=2,
        )
        self.run_script("agent-handoff.sh", "heartbeat", expect=2)
        self.run_script("agent-handoff.sh", "timeout-recover", expect=2)
        self.assertEqual(self.show(), before)
        self.assertEqual(before["control"]["mode"], "paused")

    def test_running_plan_does_not_write(self):
        self.resume_control()
        self.add_task("ZZ-HO")
        before = self.show()
        payload = json.loads(self.run_script("agent-handoff.sh", "plan").stdout)
        self.assertEqual(self.show(), before)
        self.assertEqual(payload["action"], "spawn")
        self.assertEqual(payload["spawn"]["role"], "developer")
        self.assertIs(payload["creates_cloud_agents"], False)
        self.assertIs(payload["writes_shared_state"], False)

    def test_reviewer_must_differ_from_developer(self):
        self.resume_control()
        self.add_task("ZZ-SEP")
        self.set_active("ZZ-SEP")
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "developer", "--agent-id", "dev-1", "--task", "ZZ-SEP",
        )
        res = self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "independent-reviewer", "--agent-id", "dev-1", "--task", "ZZ-SEP",
            expect=2,
        )
        self.assertIn("审查者", res.stderr)
        shown = self.show()
        self.assertEqual(shown["active"]["agents"]["developer"], "dev-1")
        self.assertNotEqual(shown["active"].get("agents", {}).get("independent-reviewer"), "dev-1")

    def test_develop_complete_spawns_independent_reviewer(self):
        self.resume_control()
        self.add_task("ZZ-DEV")
        self.set_active("ZZ-DEV")
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "developer", "--agent-id", "dev-1", "--task", "ZZ-DEV",
        )
        result = self.write_result("dev.json", {
            "role": "developer",
            "agent_id": "dev-1",
            "task": "ZZ-DEV",
            "head": "abc123",
            "branch": "feat/work",
            "conclusion": "develop_complete",
        })
        self.run_script(
            "agent-handoff.sh", "collect",
            "--role", "developer", "--agent-id", "dev-1", "--result-file", result,
        )
        payload = json.loads(self.run_script("agent-handoff.sh", "next").stdout)
        self.assertEqual(payload["action"], "spawn")
        self.assertEqual(payload["spawn"]["role"], "independent-reviewer")
        self.assertIn("developer", payload["spawn"]["must_separate_from"])
        self.assertIn("dev-1", payload["spawn"]["must_separate_from"])

    def test_developer_cannot_claim_independent_review(self):
        self.resume_control()
        self.add_task("ZZ-SELF")
        self.set_active("ZZ-SELF")
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "developer", "--agent-id", "dev-1", "--task", "ZZ-SELF",
        )
        before = self.show()
        result = self.write_result("self.json", {
            "role": "developer",
            "agent_id": "dev-1",
            "task": "ZZ-SELF",
            "conclusion": "approved",
            "independent_review_passed": True,
        })
        res = self.run_script(
            "agent-handoff.sh", "collect",
            "--role", "developer", "--agent-id", "dev-1", "--result-file", result,
            expect=2,
        )
        self.assertIn("独立审查", res.stderr)
        self.assertEqual(self.show()["active"].get("last_result"), before["active"].get("last_result"))

    def test_review_failure_then_rereview(self):
        self.resume_control()
        self.add_task("ZZ-FIX")
        self.set_active("ZZ-FIX", phase="review")
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "developer", "--agent-id", "dev-1", "--task", "ZZ-FIX",
        )
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "independent-reviewer", "--agent-id", "rev-1", "--task", "ZZ-FIX",
        )
        fail = self.write_result("fail.json", {
            "role": "independent-reviewer",
            "agent_id": "rev-1",
            "task": "ZZ-FIX",
            "conclusion": "changes_requested",
        })
        self.run_script(
            "agent-handoff.sh", "collect",
            "--role", "independent-reviewer", "--agent-id", "rev-1", "--result-file", fail,
        )
        nxt = json.loads(self.run_script("agent-handoff.sh", "next").stdout)
        self.assertEqual(nxt["spawn"]["role"], "developer")
        self.assertEqual(nxt["kind"], "remediate")
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "developer", "--agent-id", "dev-1", "--task", "ZZ-FIX",
        )
        done = self.write_result("fix.json", {
            "role": "developer",
            "agent_id": "dev-1",
            "task": "ZZ-FIX",
            "conclusion": "remediation_complete",
            "head": "def456",
            "branch": "feat/work",
        })
        self.run_script(
            "agent-handoff.sh", "collect",
            "--role", "developer", "--agent-id", "dev-1", "--result-file", done,
        )
        rereview = json.loads(self.run_script("agent-handoff.sh", "next").stdout)
        self.assertEqual(rereview["spawn"]["role"], "independent-reviewer")
        self.assertEqual(rereview["kind"], "rereview")
        self.assertIn("不得宣布通过", rereview["reason"])

    def test_review_approved_names_pr_pipeline(self):
        self.resume_control()
        self.add_task("ZZ-PR")
        self.set_active("ZZ-PR", phase="review")
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "developer", "--agent-id", "dev-1", "--task", "ZZ-PR",
        )
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "independent-reviewer", "--agent-id", "rev-1", "--task", "ZZ-PR",
        )
        ok = self.write_result("ok.json", {
            "role": "independent-reviewer",
            "agent_id": "rev-1",
            "task": "ZZ-PR",
            "conclusion": "approved",
            "head": "abc123",
            "fingerprint": "sha256:deadbeef",
            "pr": 21,
        })
        self.run_script(
            "agent-handoff.sh", "collect",
            "--role", "independent-reviewer", "--agent-id", "rev-1", "--result-file", ok,
        )
        payload = json.loads(self.run_script("agent-handoff.sh", "next").stdout)
        text = " ".join(payload["sync"]["commands"])
        self.assertEqual(payload["action"], "sync")
        self.assertIn("pr-pipeline.sh create-or-update --task ZZ-PR", text)
        self.assertIn("monitor-ci", text)
        self.assertIn("merge-if-ready --task ZZ-PR", text)
        self.assertIn("expected_head_sha", text)
        self.assertIn("paused", text)

    def test_merged_points_to_ledger_and_dispatch(self):
        self.resume_control()
        self.add_task("ZZ-DONE")
        self.set_active("ZZ-DONE", phase="pr")
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "coordinator", "--agent-id", "coord-1", "--task", "ZZ-DONE",
        )
        merged = self.write_result("merged.json", {
            "role": "coordinator",
            "agent_id": "coord-1",
            "task": "ZZ-DONE",
            "conclusion": "merged",
            "pr": 21,
        })
        self.run_script(
            "agent-handoff.sh", "collect",
            "--role", "coordinator", "--agent-id", "coord-1", "--result-file", merged,
        )
        payload = json.loads(self.run_script("agent-handoff.sh", "next").stdout)
        text = " ".join(payload["sync"]["commands"])
        self.assertEqual(payload["kind"], "ledger")
        self.assertIn("ledger.sh task-status ZZ-DONE 已完成", text)
        self.assertIn("dispatch.sh once", text)

    def test_heartbeat_only_lease_holder(self):
        self.resume_control()
        self.add_task("ZZ-HB")
        self.set_active("ZZ-HB", owner="holder-1")
        self.env["RND_AGENT_ID"] = "other-agent"
        res = self.run_script("agent-handoff.sh", "heartbeat", expect=2)
        self.assertIn("租约持有者", res.stderr)
        self.env["RND_AGENT_ID"] = "holder-1"
        before = self.show()["active"]["lease_until"]
        payload = json.loads(self.run_script("agent-handoff.sh", "heartbeat").stdout)
        self.assertEqual(payload["action"], "heartbeat")
        self.assertEqual(payload["owner"], "holder-1")
        self.assertTrue(payload["lease_until"])
        self.assertNotEqual(payload["lease_until"], "")
        self.assertEqual(self.show()["control"]["mode"], "running")
        self.assertTrue(before)

    def test_timeout_recover_and_expired_lease_takeover(self):
        self.resume_control()
        self.add_task("ZZ-TO")
        self.run_script("ledger.sh", "task-status", "ZZ-TO", "进行中")
        self.set_active(
            "ZZ-TO",
            owner="old-agent",
            lease_until="2000-01-01 00:00:00 Asia/Shanghai",
            attempt=0,
        )
        self.env["RND_AGENT_ID"] = "new-agent"
        recovered = json.loads(self.run_script("agent-handoff.sh", "timeout-recover").stdout)
        self.assertEqual(recovered["action"], "recoverable")
        self.assertTrue(self.show()["active"]["recoverable"])
        plan = json.loads(self.run_script("dispatch-plan.sh").stdout)
        self.assertEqual(plan["action"], "plan")
        self.assertEqual(plan["kind"], "resume")
        self.assertNotEqual(plan["action"], "wait")

    def test_timeout_recover_blocks_after_max_retries(self):
        self.resume_control()
        self.add_task("ZZ-MAX")
        self.run_script("ledger.sh", "task-status", "ZZ-MAX", "进行中")
        self.set_active(
            "ZZ-MAX",
            owner="old-agent",
            lease_until="2000-01-01 00:00:00 Asia/Shanghai",
            attempt=3,
        )
        res = self.run_script("agent-handoff.sh", "timeout-recover", expect=2)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["action"], "blocked")
        self.assertEqual(self.show()["active"]["phase"], "blocked")

    def test_collect_failure_increments_attempt(self):
        self.resume_control()
        self.add_task("ZZ-ERR")
        self.set_active("ZZ-ERR", attempt=0)
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "developer", "--agent-id", "dev-1", "--task", "ZZ-ERR",
        )
        result = self.write_result("err.json", {
            "role": "developer",
            "agent_id": "dev-1",
            "task": "ZZ-ERR",
            "conclusion": "checks_failed",
            "error": "checks failed",
        })
        self.run_script(
            "agent-handoff.sh", "collect",
            "--role", "developer", "--agent-id", "dev-1", "--result-file", result,
        )
        self.assertEqual(self.show()["active"]["attempt"], 1)
        nxt = json.loads(self.run_script("agent-handoff.sh", "next").stdout)
        self.assertEqual(nxt["kind"], "retry")
        self.assertEqual(nxt["spawn"]["role"], "developer")

    def test_deferred_plan_does_not_write(self):
        self.resume_control()
        self.add_task("ZZ-DAY")

        def editor(state, review):
            state = dict(state)
            state["day"] = "2026-12-30"
            state["tasks_started_today"] = 1
            state["active"] = None
            return state, review

        rnd_state.mutate(self.repo, editor)
        self.env["RND_TODAY"] = "2026-12-30"
        before = self.show()
        payload = json.loads(self.run_script("agent-handoff.sh", "plan").stdout)
        self.assertEqual(self.show(), before)
        self.assertEqual(payload["action"], "deferred")
        self.assertEqual(payload["spawn"]["role"], "none")

    def test_same_id_reviewer_rejected_without_developer_spawn(self):
        self.resume_control()
        self.add_task("ZZ-OWN")
        self.set_active("ZZ-OWN", owner="dev-1", phase="develop")
        before = self.show()
        res = self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "independent-reviewer", "--agent-id", "dev-1", "--task", "ZZ-OWN",
            expect=2,
        )
        self.assertIn("审查者", res.stderr)
        after = self.show()
        self.assertEqual(after["active"].get("agents"), before["active"].get("agents"))
        self.assertNotEqual((after["active"].get("agents") or {}).get("independent-reviewer"), "dev-1")

    def test_collect_requires_record_spawn(self):
        self.resume_control()
        self.add_task("ZZ-NOSPAWN")
        self.set_active("ZZ-NOSPAWN", owner="dev-1")
        before = self.show()
        result = self.write_result("nospawn.json", {
            "role": "developer",
            "agent_id": "dev-1",
            "task": "ZZ-NOSPAWN",
            "conclusion": "develop_complete",
            "head": "abc123",
            "branch": "feat/work",
        })
        res = self.run_script(
            "agent-handoff.sh", "collect",
            "--role", "developer", "--agent-id", "dev-1", "--result-file", result,
            expect=2,
        )
        self.assertIn("record-spawn", res.stderr)
        self.assertEqual(self.show()["active"].get("last_result"), before["active"].get("last_result"))

    def test_timeout_recover_next_does_not_wait_collect(self):
        self.resume_control()
        self.add_task("ZZ-LOST")
        self.run_script("ledger.sh", "task-status", "ZZ-LOST", "进行中")
        self.set_active("ZZ-LOST", owner="dev-1")
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "developer", "--agent-id", "dev-1", "--task", "ZZ-LOST",
        )

        def expire(state, review):
            state = dict(state)
            active = dict(state.get("active") or {})
            active["lease_until"] = "2000-01-01 00:00:00 Asia/Shanghai"
            state["active"] = active
            return state, review

        rnd_state.mutate(self.repo, expire)
        recovered = json.loads(self.run_script("agent-handoff.sh", "timeout-recover").stdout)
        self.assertEqual(recovered["action"], "recoverable")
        active = self.show()["active"]
        self.assertFalse(active.get("spawned_role"))
        self.assertFalse(active.get("spawned_agent_id"))
        nxt = json.loads(self.run_script("agent-handoff.sh", "next").stdout)
        self.assertNotEqual(nxt["action"], "collect")
        self.assertIsNone(nxt.get("collect"))

    def test_reviewer_collect_rejects_developer_owner(self):
        self.resume_control()
        self.add_task("ZZ-COL")
        self.set_active("ZZ-COL", owner="dev-1", phase="review")
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "developer", "--agent-id", "dev-1", "--task", "ZZ-COL",
        )
        done = self.write_result("done.json", {
            "role": "developer",
            "agent_id": "dev-1",
            "task": "ZZ-COL",
            "conclusion": "develop_complete",
            "head": "abc123",
            "branch": "feat/work",
        })
        self.run_script(
            "agent-handoff.sh", "collect",
            "--role", "developer", "--agent-id", "dev-1", "--result-file", done,
        )
        nxt = json.loads(self.run_script("agent-handoff.sh", "next").stdout)
        self.assertIn("dev-1", nxt["spawn"]["must_separate_from"])
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "independent-reviewer", "--agent-id", "rev-1", "--task", "ZZ-COL",
        )
        bad = self.write_result("bad-rev.json", {
            "role": "independent-reviewer",
            "agent_id": "dev-1",
            "task": "ZZ-COL",
            "conclusion": "approved",
            "head": "abc123",
            "fingerprint": "sha256:deadbeef",
        })
        res = self.run_script(
            "agent-handoff.sh", "collect",
            "--role", "independent-reviewer", "--agent-id", "dev-1", "--result-file", bad,
            expect=2,
        )
        self.assertTrue("登记" in res.stderr or "审查者" in res.stderr)

    def test_approved_collect_requires_head_and_fingerprint(self):
        self.resume_control()
        self.add_task("ZZ-HEAD")
        self.set_active("ZZ-HEAD", phase="review")
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "developer", "--agent-id", "dev-1", "--task", "ZZ-HEAD",
        )
        self.run_script(
            "agent-handoff.sh", "record-spawn",
            "--role", "independent-reviewer", "--agent-id", "rev-1", "--task", "ZZ-HEAD",
        )
        missing = self.write_result("nohead.json", {
            "role": "independent-reviewer",
            "agent_id": "rev-1",
            "task": "ZZ-HEAD",
            "conclusion": "approved",
        })
        res = self.run_script(
            "agent-handoff.sh", "collect",
            "--role", "independent-reviewer", "--agent-id", "rev-1", "--result-file", missing,
            expect=2,
        )
        self.assertIn("head", res.stderr)

    def test_handoff_source_never_creates_agents(self):
        text = (ROOT / "scripts" / "rnd" / "lib" / "agent_handoff.py").read_text(encoding="utf-8")
        self.assertNotIn("CreateAgent", text)
        self.assertNotIn("cursor.com", text)
        self.assertIn("creates_cloud_agents", text)
        self.assertNotIn("set-control.sh resume", text)
        script = ROOT / "scripts" / "rnd" / "agent-handoff.sh"
        self.assertTrue(script.is_file())


if __name__ == "__main__":
    unittest.main()
