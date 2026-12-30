"""End-to-end LOOP.md regression with two clones, bare remote, and a gh stub."""

import json
import os
import stat
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

from helpers import ROOT, RepoCase


GH_STUB = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
store = Path(os.environ["GH_STUB_STORE"])
store.mkdir(parents=True, exist_ok=True)
prs_path = store / "prs.json"
prs = json.loads(prs_path.read_text()) if prs_path.exists() else []

def save():
    prs_path.write_text(json.dumps(prs))

args = sys.argv[1:]
if args[:2] == ["pr", "list"]:
    state = "open"
    head = None
    if "--state" in args:
        state = args[args.index("--state") + 1]
    if "--head" in args:
        head = args[args.index("--head") + 1]
    out = []
    for pr in prs:
        if pr.get("state") != state:
            continue
        if head and pr.get("headRefName") != head:
            continue
        out.append(pr)
    print(json.dumps(out))
    raise SystemExit(0)
if args[:2] == ["pr", "create"]:
    title = args[args.index("--title") + 1] if "--title" in args else "pr"
    body = args[args.index("--body") + 1] if "--body" in args else ""
    head = args[args.index("--head") + 1] if "--head" in args else "feat/work"
    num = len(prs) + 1
    pr = {
        "number": num, "title": title, "body": body, "headRefName": head,
        "url": f"https://github.com/example/repo/pull/{num}",
        "state": "open", "headRefOid": os.environ.get("GH_STUB_HEAD", ""),
        "baseRefName": "main",
        "statusCheckRollup": [
            {"name": "rnd", "conclusion": "SUCCESS", "status": "COMPLETED"},
            {"name": "backend", "conclusion": "SUCCESS", "status": "COMPLETED"},
            {"name": "frontend", "conclusion": "SUCCESS", "status": "COMPLETED"},
        ],
    }
    prs.append(pr)
    save()
    print(pr["url"])
    raise SystemExit(0)
if args[:2] == ["pr", "view"]:
    num = int(args[2])
    for pr in prs:
        if pr["number"] == num:
            pr = dict(pr)
            pr["headRefOid"] = os.environ.get("GH_STUB_HEAD", pr.get("headRefOid"))
            print(json.dumps(pr))
            raise SystemExit(0)
    raise SystemExit(1)
if args[:2] == ["pr", "edit"]:
    raise SystemExit(0)
print("unsupported", args, file=sys.stderr)
raise SystemExit(1)
'''


class LoopE2E(RepoCase):
    def install_gh(self):
        bindir = Path(self.tmp.name) / "bin"
        bindir.mkdir()
        gh = bindir / "gh"
        gh.write_text(GH_STUB)
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        store = Path(self.tmp.name) / "gh-store"
        store.mkdir()
        self.env["PATH"] = str(bindir) + os.pathsep + self.env.get("PATH", "")
        self.env["GH_STUB_STORE"] = str(store)
        return store

    def run_rnd_checks(self):
        res = subprocess.run(
            ["bash", str(self.repo / "scripts/rnd/run-checks.sh"), "--rnd"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        latest = json.loads((self.repo / "tmp/rnd-logs/latest.json").read_text())
        self.assertEqual(latest["result"], "PASS")
        self.assertEqual(latest["scope"], "rnd")
        self.assertIs(latest["simulated"], False)
        self.assertTrue(latest.get("checks"))
        self.assertTrue(latest["checks"][0].get("log_sha256"))

    def test_loop_two_clones(self):
        self.install_gh()
        self.env["RND_TODAY"] = "2026-12-29"
        limits = json.loads((self.repo / "docs/rnd/LIMITS.json").read_text())
        self.assertEqual(limits["max_tasks_per_day"], 1)
        self.git("push", "-u", "origin", "feat/work")

        missing = subprocess.run(
            ["git", "-C", str(self.repo), "ls-remote", "--heads", "origin", "rnd-state"],
            env=self.env, capture_output=True, text=True, check=True,
        )
        self.assertEqual(missing.stdout.strip(), "")

        # paused refuses
        self.run_script("progress.sh", "boot", expect=3)
        self.run_script("dispatch.sh", "once", expect=3)
        self.run_script("dispatch-plan.sh", expect=3)

        # resume creates shared branch
        self.run_script("set-control.sh", "resume", "--owner-authorization", "owner resume e2e loop 2026-12-29")
        created = subprocess.run(
            ["git", "-C", str(self.repo), "ls-remote", "--heads", "origin", "rnd-state"],
            env=self.env, capture_output=True, text=True, check=True,
        )
        self.assertIn("refs/heads/rnd-state", created.stdout)
        shown = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(shown["control"]["mode"], "running")
        self.run_script("ledger.sh", "add-task", "ZZ-E2E", "e2e task", "--priority", "P0", "--note", "e2e",
                        "--owner-authorization", "owner authorized ZZ-E2E task")
        self.run_script("ledger.sh", "add-task", "ZZ-NEXT", "next task", "--priority", "P1", "--note", "next",
                        "--owner-authorization", "owner authorized ZZ-NEXT task")
        self.commit("tasks")
        self.git("push", "origin", "feat/work")

        plan = json.loads(self.run_script("dispatch-plan.sh").stdout)
        self.assertEqual(plan["action"], "plan")
        self.assertIs(plan["creates_cloud_agents"], False)
        self.assertEqual(plan["spawn"]["role"], "developer")
        dispatched = json.loads(self.run_script("dispatch.sh", "once").stdout.splitlines()[-1])
        self.assertEqual(dispatched["action"], "next")
        self.assertEqual(dispatched["task"], "ZZ-E2E")

        self.run_script("ledger.sh", "task-status", "ZZ-E2E", "进行中")
        self.run_script("progress.sh", "update", "--task", "ZZ-E2E", "--phase", "develop")
        self.write("README.md", "developed\n")
        self.commit("develop")
        self.run_rnd_checks()
        self.run_script("ledger.sh", "task-status", "ZZ-E2E", "待审查")
        self.run_script("ledger.sh", "refresh-status")
        self.run_script("ledger.sh", "delivery-report", "--task", "ZZ-E2E")
        self.commit("status writeback")
        self.git("push", "origin", "feat/work")
        self.env["GH_STUB_HEAD"] = self.git("rev-parse", "HEAD").strip()

        reviewer = Path(self.tmp.name) / "reviewer"
        subprocess.run(["git", "clone", "-q", str(self.bare), str(reviewer)], check=True, env=self.env)
        subprocess.run(["git", "-C", str(reviewer), "fetch", "origin", "feat/work"], check=True, env=self.env)
        subprocess.run(["git", "-C", str(reviewer), "switch", "-q", "feat/work"], check=True, env=self.env)
        fp = subprocess.run(["bash", str(reviewer / "scripts/rnd/record-review.sh"), "fingerprint"],
                            cwd=reviewer, env=self.env, capture_output=True, text=True, check=True).stdout.strip()
        out = Path(self.tmp.name) / "review-result.json"
        subprocess.run([
            "bash", str(reviewer / "scripts/rnd/record-review.sh"), "export",
            "--task", "ZZ-E2E", "--developer", "dev-a", "--reviewer", "rev-b",
            "--conclusion", "approved", "--fingerprint", fp, "--output", str(out),
            "--no-push",
        ], cwd=reviewer, env=self.env, check=True)

        self.run_script("record-review.sh", "import", str(out), "--task", "ZZ-E2E")
        created = self.run_script("pr-pipeline.sh", "create-or-update", "--task", "ZZ-E2E",
                                  "--title", "ZZ-E2E work", "--body-file", str(self._body()))
        self.assertIn("pr_number:", created.stdout)
        dry = self.run_script("pr-pipeline.sh", "merge-if-ready", "--task", "ZZ-E2E", "--pr", "1")
        self.assertIn("expected_head_sha:", dry.stdout)
        self.assertIn("dry-run:", dry.stdout)

        # finish task and schedule next
        self.run_script("ledger.sh", "task-status", "ZZ-E2E", "已完成", "--require-review")
        store = Path(self.env["GH_STUB_STORE"]) / "prs.json"
        prs = json.loads(store.read_text())
        prs[0]["state"] = "merged"
        store.write_text(json.dumps(prs))
        deferred = self.run_script("dispatch.sh", "once")
        self.assertIn("deferred", deferred.stdout)
        shown = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertIsNone(shown.get("active"))
        self.assertEqual((shown.get("tasks") or {}).get("ZZ-NEXT", {}).get("status"), "未开始")

        self.env["RND_TODAY"] = "2026-12-30"
        nxt = self.run_script("dispatch.sh", "once")
        self.assertIn("ZZ-NEXT", nxt.stdout)

        self.run_script("set-control.sh", "pause", "e2e done")
        self.run_script("dispatch.sh", "once", expect=3)
        self.run_script("dispatch-plan.sh", expect=3)
        self.run_script("progress.sh", "update", "--task", "ZZ-NEXT", "--phase", "develop", expect=2)

    def _body(self):
        path = Path(self.tmp.name) / "body.md"
        path.write_text("ZZ-E2E body\n")
        return path
