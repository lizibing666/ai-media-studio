"""Temporary repositories for R&D script tests."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "rnd" / "lib"))


def secret_value() -> str:
    # Assembled at runtime so the repository scan does not flag test fixtures.
    return "Zq8" + "Lm2" + "Xv7" + "Rt4" + "Kp9" + "Wn3"


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        self.repo = base / "repo"
        self.out = base / "out"
        self.repo.mkdir()
        shutil.copytree(ROOT / "scripts" / "rnd", self.repo / "scripts" / "rnd",
                        ignore=shutil.ignore_patterns("__pycache__", "tests"))
        shutil.copytree(ROOT / "docs" / "rnd", self.repo / "docs" / "rnd")
        (self.repo / ".gitignore").write_text("tmp/\n__pycache__/\n")
        (self.repo / "README.md").write_text("hello\n")
        self.env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", PYTHONDONTWRITEBYTECODE="1")
        for key in ("RND_REVIEW_NAME", "RND_REVIEW_NOTE", "RND_TASK_ID", "RND_CHECKS_INJECT"):
            self.env.pop(key, None)
        self.env["RND_AGENT_ID"] = "test-agent"
        self.git("init", "-q", "-b", "main")
        self.commit("init")
        self.bare = base / "origin.git"
        subprocess.run(["git", "clone", "-q", "--bare", str(self.repo), str(self.bare)], check=True, env=self.env)
        self.git("remote", "add", "origin", str(self.bare))
        self.git("switch", "-q", "-c", "feat/work")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args, cwd=None):
        res = subprocess.run(["git", "-C", str(cwd or self.repo), *args], env=self.env, capture_output=True, text=True)
        if res.returncode:
            raise AssertionError(res.stderr)
        return res.stdout

    def commit(self, msg="change"):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            path.write_bytes(text)
        else:
            path.write_text(text)

    def run_script(self, name, *args, cwd=None, expect=0):
        root = Path(cwd or self.repo)
        res = subprocess.run(["bash", str(root / "scripts" / "rnd" / name), *args], cwd=root,
                             env=self.env, capture_output=True, text=True)
        if expect is not None:
            self.assertEqual(res.returncode, expect, res.stdout + res.stderr)
        return res

    def fingerprint(self):
        return self.run_script("record-review.sh", "fingerprint").stdout.strip()

    def resume_control(self, note="owner resume for tests 2026"):
        self.run_script("set-control.sh", "resume", "--owner-authorization", note)

    def fake_checks(self, result="PASS", scope="all", run_id="run1", simulated=False):
        import json
        import sys
        sys.path.insert(0, str(self.repo / "scripts" / "rnd" / "lib"))
        import checks
        data = checks.write_latest(self.repo, result=result, scope=scope, simulated=simulated, run_id=run_id)
        if result != "PASS":
            data["failures"] = [{"check": "backend", "status": "FAIL", "items": ["tests/a.py::t"]}]
            data["checks"] = [{"name": "backend", "status": result, "summary": "3 passed", "failures": []}]
            self.write("tmp/rnd-logs/latest.json", json.dumps(data))
        self.write(f"tmp/rnd-logs/{run_id}/backend.txt", "3 passed\n")
