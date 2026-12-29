"""Regression tests for review gating, ledgers, control, checks, and worktrees."""

import json
import os
import subprocess

from helpers import ROOT, RepoCase
import checks


class Review(RepoCase):
    def setUp(self):
        super().setUp()
        self.resume_control()

    def record(self, dev="dev-a", rev="rev-b", conclusion="approved", fp=None, expect=0, task="T-1"):
        return self.run_script("record-review.sh", "record", "--task", task, "--developer", dev, "--reviewer", rev,
                               "--conclusion", conclusion, "--fingerprint", fp or self.fingerprint(), expect=expect)

    def prs(self, items):
        path = self.repo / "tmp" / "prs.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(items))
        return str(path)

    def prepare(self, items=(), expect=0):
        return self.run_script("prepare-pr.sh", "--task", "T-1", "--open-prs", self.prs(list(items)), expect=expect)

    def test_identity_rules(self):
        self.record(rev="DEV-A", expect=2)
        self.record(rev="", expect=2)
        self.record(dev="a,b", rev="b", expect=2)
        self.record(fp="sha256:bad", expect=2)
        res = self.record()
        self.assertIn("自报", res.stdout)
        self.run_script("record-review.sh", "verify")
        self.write("README.md", "changed\n")
        res = self.run_script("record-review.sh", "verify", expect=2)
        self.assertIn("失效", res.stderr)

    def test_gate(self):
        self.prepare(expect=2)
        self.fake_checks("FAIL")
        self.record()
        self.prepare(expect=2)
        self.fake_checks(scope="backend")
        self.prepare(expect=2)
        self.fake_checks()
        self.record(conclusion="changes_requested")
        self.prepare(expect=2)
        self.record(task="T-2")
        self.prepare(expect=2)
        self.record()
        self.assertEqual(json.loads(self.prepare().stdout)["decision"], "create")
        self.prepare([{"number": 9, "title": "T-10 other", "body": "", "headRefName": "x"}])
        self.prepare([{"number": 8, "title": "T-1 work", "body": "", "headRefName": "other/x"}], expect=2)
        plan = json.loads(self.prepare([{"number": 7, "title": "work", "body": "T-1", "headRefName": "feat/work"}]).stdout)
        self.assertEqual((plan["decision"], plan["pr"]), ("update", 7))
        self.write("README.md", "again\n")
        self.commit()
        self.fake_checks()
        self.prepare(expect=2)

    def test_status_writeback_keeps_fingerprint(self):
        before = self.fingerprint()
        self.fake_checks()
        self.record(task="RND-01")
        self.run_script("ledger.sh", "refresh-status")
        self.run_script("ledger.sh", "delivery-report", "--task", "RND-01")
        self.run_script("ledger.sh", "add-issue", "--severity", "P3", "--problem", "p", "--action", "a")
        self.run_script("ledger.sh", "task-status", "RND-02", "已完成", "--require-review", expect=2)
        self.run_script("ledger.sh", "task-status", "RND-01", "已完成", "--require-review")
        self.commit()
        self.assertEqual(self.fingerprint(), before)
        self.run_script("record-review.sh", "verify")
        self.run_script("prepare-pr.sh", "--task", "RND-01", "--open-prs", self.prs([]))

    def test_process_files_are_fingerprinted(self):
        for name in ("docs/rnd/CONTROL.md", "docs/rnd/DECISIONS.md", "docs/rnd/CODEX_REVIEW.md",
                     "docs/rnd/LOOP.md", ".cursor/rules/x.mdc", "scripts/rnd/status.sh"):
            before = self.fingerprint()
            path = self.repo / name
            self.write(name, (path.read_text() if path.exists() else "") + "\n# changed\n")
            self.assertNotEqual(self.fingerprint(), before, name)

    def test_remote_export_import(self):
        from pathlib import Path
        remote = self.repo.parent / "remote"
        self.git("clone", "-q", str(self.repo), str(remote))
        subprocess.run(["git", "-C", str(remote), "remote", "set-url", "origin", str(self.bare)], check=True, env=self.env)
        out = str(self.repo.parent / "review-result.json")
        self.run_script("record-review.sh", "export", "--task", "T-1", "--developer", "dev", "--reviewer", "rev",
                        "--conclusion", "approved", "--fingerprint", self.fingerprint(), "--output", out,
                        "--no-push", cwd=remote)
        data = json.loads(Path(out).read_text())
        bad = self.repo.parent / "bad.json"
        bad.write_text(json.dumps(dict(data, fingerprint="sha256:" + "0" * 64)))
        self.run_script("record-review.sh", "import", str(bad), expect=2)
        self.run_script("record-review.sh", "import", out, "--task", "T-2", expect=2)
        self.write("docs/rnd/STATUS.md", "status\n")
        self.commit()
        self.run_script("record-review.sh", "import", out, "--task", "T-1")
        self.fake_checks()
        self.prepare()
        self.write("README.md", "later\n")
        self.commit()
        self.run_script("record-review.sh", "import", out, expect=2)


class Ledger(RepoCase):
    def setUp(self):
        super().setUp()
        self.resume_control()

    def text(self, name):
        return (self.repo / "docs/rnd" / name).read_text()

    def test_control_and_next(self):
        self.run_script("set-control.sh", "pause", "stop")
        self.run_script("next-task.sh", expect=3)
        self.run_script("set-control.sh", "resume", "go", expect=2)
        shown = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(shown["control"]["mode"], "paused")
        self.run_script("set-control.sh", "resume", "--owner-authorization", "owner said resume on 2026-12-29")
        self.run_script("ledger.sh", "add-task", "ZZ-1", "未授权任务", "--priority", "P0", "--note", "x")
        self.run_script("ledger.sh", "add-task", "ZZ-2", "已授权任务", "--priority", "P2", "--note", "y",
                        "--owner-authorization", "owner approved ZZ-2")
        shown = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertIn("owner said resume", shown["control"]["owner_authorization"])
        for row in self.text("TASK_LEDGER.md").splitlines():
            cells = [c.strip() for c in row.split("|")]
            if len(cells) > 5 and cells[4] == "未开始" and cells[1] != "ZZ-2":
                self.run_script("ledger.sh", "task-status", cells[1], "阻塞")
        self.assertEqual(json.loads(self.run_script("next-task.sh").stdout)["编号"], "ZZ-2")
        self.run_script("ledger.sh", "task-status", "ZZ-2", "进行中")
        self.run_script("next-task.sh", expect=4)
        self.run_script("ledger.sh", "task-status", "ZZ-1", "未开始", expect=2)
        self.run_script("ledger.sh", "task-status", "ZZ-1", "未开始", "--owner-authorization", "x", expect=2)
        self.run_script("ledger.sh", "add-task", "ZZ-3", "t", "--note", "n", "--owner-authorization", "x", expect=2)
        self.run_script("ledger.sh", "task-status", "ZZ-1", "未开始", "--owner-authorization", "owner ok ZZ-1")
        self.assertEqual(json.loads(self.run_script("next-task.sh").stdout)["编号"], "ZZ-1")

    def test_entries_and_reports(self):
        issue = self.run_script("ledger.sh", "add-issue", "--severity", "P2", "--problem", "a|b", "--action", "fix").stdout.split()[1]
        self.run_script("ledger.sh", "update-issue", issue, "已关闭")
        self.assertIn(f"| {issue} | P2 | 已关闭 | a\\|b | fix |", self.text("ISSUE_LEDGER.md"))
        dec = self.run_script("ledger.sh", "add-decision", "标题", "内容").stdout.split()[1]
        self.assertIn(f"## {dec} 标题", self.text("DECISIONS.md"))
        self.run_script("ledger.sh", "delivery-report", expect=2)
        self.fake_checks("FAIL")
        self.run_script("ledger.sh", "refresh-status")
        self.run_script("ledger.sh", "refresh-status")
        status = self.text("STATUS.md")
        self.assertEqual(status.count("## 自动刷新状态"), 1)
        self.assertIn("tests/a.py::t", status)
        self.run_script("ledger.sh", "delivery-report", "--task", "RND-01")
        self.assertIn("run1", self.text("DELIVERY_REPORT.md"))
        res = self.run_script("status.sh")
        self.assertIn("checks: FAIL", res.stdout)


class Checks(RepoCase):
    def test_failure_parsing(self):
        log = "\n".join([
            "FAILED tests/test_a.py::test_x - assert 1 == 2",
            "ERROR tests/test_b.py::test_y - FileNotFoundError",
            "src/App.vue(12,3): error TS2322: bad",
            " FAIL  src/a.test.ts > does thing",
            "FAIL: test_z (mod.Cls.test_z)",
            '  File "mod.py", line 9, in test_z',
            "AssertionError: no",
        ])
        found = checks.failures(log)
        self.assertEqual(len(found), 5, found)
        self.assertIn("mod.py:9", found[-1])

    def test_run_checks_records(self):
        bindir = self.repo.parent / "bin"
        bindir.mkdir()
        for tool in ("bash", "git", "dirname", "date", "mkdir", "uname", "cat", "env"):
            path = subprocess.run(["bash", "-c", f"command -v {tool}"], capture_output=True, text=True).stdout.strip()
            os.symlink(path, bindir / tool)
        import sys
        os.symlink(sys.executable, bindir / "python3.12")
        old = self.env["PATH"]
        self.env["PATH"] = str(bindir)
        try:
            self.run_script("run-checks.sh", "--backend", expect=1)
        finally:
            self.env["PATH"] = old
        latest = json.loads((self.repo / "tmp/rnd-logs/latest.json").read_text())
        self.assertEqual(latest["result"], "FAIL")
        self.assertIn("ffmpeg", latest["checks"][0]["detail"])
        self.assertEqual(latest["fingerprint"], self.fingerprint())

    def test_mask_env(self):
        script = (f'source "{ROOT}/scripts/rnd/common.sh"; rnd_mask_test_env; '
                  'printf "%s|%s|%s" "${AI_API_KEY-unset}" "$TTS_PROVIDER" "$WORKFLOW_REAPER_ENABLED"')
        res = subprocess.run(["bash", "-c", script], env=dict(self.env, AI_API_KEY="fake", TTS_PROVIDER="real",
                             WORKFLOW_REAPER_ENABLED="true"), capture_output=True, text=True, check=True)
        self.assertEqual(res.stdout, "||false")

    def test_static_config(self):
        for f in (ROOT / "scripts/rnd").glob("*.sh"):
            subprocess.run(["bash", "-n", str(f)], check=True)
            body = f.read_text()
            self.assertNotRegex(body, r"(?m)^[^#]*\bpython3\b(?!\.)", f.name)
            self.assertNotRegex(body, r"bash\s+-l", f.name)
        ci = (ROOT / ".github/workflows/rnd-checks.yml").read_text()
        self.assertIn("contents: read", ci)
        self.assertIn("concurrency:", ci)
        self.assertEqual(ci.count("timeout-minutes"), 3)
        self.assertNotIn("bash -l", ci)
        self.assertIn("ffmpeg", ci)
        wt = json.loads((ROOT / ".cursor/worktrees.json").read_text())
        self.assertEqual(wt["setup-worktree-unix"], ["bash scripts/rnd/setup-worktree.sh"])
        skills = {p.parent.name for p in (ROOT / ".cursor/skills").glob("*/SKILL.md")}
        commands = list((ROOT / ".cursor/commands").glob("*.md"))
        self.assertFalse(skills & {p.stem for p in commands})
        for p in commands:
            for heading in ("## 前置条件", "## 步骤", "## 失败处理"):
                self.assertIn(heading, p.read_text(), p.name)


class Worktree(RepoCase):
    def add(self, branch, paths, expect=0):
        return self.run_script("worktree-add.sh", branch, "--start", "HEAD", "--no-fetch", "--skip-setup",
                               "--owner", "frontend", "--paths", paths, expect=expect)

    def test_worktree(self):
        for bad in ("feat", "Feat/X", "feat/../x", "feat/work"):
            self.add(bad, "apps/web", expect=2)
        dest = self.add("feat/one", "apps/web").stdout.strip()
        self.add("feat/two", "apps/web/src", expect=3)
        self.add("feat/three", "apps/api")
        self.run_script("worktree-ownership.sh", "--check", cwd=dest)
        from pathlib import Path
        (Path(dest) / "docs/rnd/STATUS.md").write_text("status\n")
        self.run_script("worktree-ownership.sh", "--check", cwd=dest)
        (Path(dest) / "README.md").write_text("oops\n")
        self.run_script("worktree-ownership.sh", "--check", cwd=dest, expect=3)
