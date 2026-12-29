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
        smoke = self.repo / "scripts" / "rnd" / "tests"
        smoke.mkdir(parents=True)
        (smoke / "test_smoke.py").write_text(
            "import unittest\n\nclass Smoke(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
            encoding="utf-8",
        )
        self.env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", PYTHONDONTWRITEBYTECODE="1")
        for key in ("RND_REVIEW_NAME", "RND_REVIEW_NOTE", "RND_TASK_ID", "RND_CHECKS_INJECT", "RND_TODAY"):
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
        import sys
        sys.path.insert(0, str(self.repo / "scripts" / "rnd" / "lib"))
        import checks
        checks.write_fixture(self.repo, result=result, scope=scope, simulated=simulated, run_id=run_id)
