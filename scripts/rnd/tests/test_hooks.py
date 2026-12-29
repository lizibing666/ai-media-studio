"""Regression tests for the hook policy and dispatch scripts."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "rnd" / "lib"))
import hook_policy as hp  # noqa: E402

ENVF = ".e" + "nv"
ISO = "postgresql+psycopg://u@127.0.0.1:55432/ams_rnd_test"

DENIED = [
    "git push --force origin feat/a",
    "git push origin feat/a --force",
    "git push origin HEAD -f",
    "git push origin HEAD --force-with-lease",
    "git push origin HEAD --force-with-lease=feat/a",
    "git push --force-if-includes origin feat/a",
    "git push -uf origin feat/a",
    "git push origin feat/a -fu",
    "git push origin +HEAD:feat/a",
    "git -C /tmp push --force",
    "git -c color.ui=never push origin feat/a --force",
    "git -c alias.p='push -f' p",
    "git push --mirror origin",
    "git push origin main",
    "git push origin HEAD:main",
    "git push origin feat/a:refs/heads/main",
    "GIT_TRACE=1 git push --force",
    "/usr/bin/git push -f",
    "git reset --hard HEAD",
    "git reset",
    "git clean",
    "git clean -fd",
    "git stash",
    "git stash pop",
    "git stash push -m x",
    "git restore .",
    "git restore README.md",
    "git restore --staged --worktree README.md",
    "git checkout -- README.md",
    "git checkout .",
    "git checkout -f feat/a",
    "git checkout HEAD README.md",
    "git switch --discard-changes feat/a",
    "gh pr merge 7 --squash",
    "gh -R o/r pr merge 7",
    "git merge feature/other",
    "git merge",
    "git merge --squash origin/main",
    "git pull",
    "git pull --rebase",
    "git pull --ff-only --rebase",
    "git rebase origin/main",
    "git switch main && git merge origin/x",
    "git switch main; git merge origin/main",
    "git switch -C main",
    "git branch -D main",
    "git worktree remove --force /tmp/x",
    "export TARGET=main; git push origin HEAD:$TARGET",
    "git push origin $BRANCH",
    "python3.12 -m pytest -q",
    "cd apps/api && .venv/bin/python -m pytest",
    "cd apps/api && .venv/bin/pytest tests/test_assets.py",
    "apps/api/.venv/bin/python -Im pytest apps/api/tests",
    "pytest apps/api/tests/test_assets.py",
    "scripts/rnd/with-isolated-test-db.sh -- true; pytest",
    "scripts/rnd/with-isolated-test-db.sh -- DATABASE_URL=x pytest",
    "scripts/rnd/with-isolated-test-db.sh -- git push -f",
    "python3.12 -Im alembic upgrade head",
    "python3.12 -Bmalembic upgrade head",
    "alembic revision --autogenerate -m x",
    ".venv/bin/python -m app.cli.init_workspace",
    "echo \"$(cat <<'EOF'\nIt's\nEOF\n)\"; git reset",
    "gh api -X PUT repos/o/r/pulls/7/merge",
    "gh api graphql -f query='mutation { mergePullRequest(input:{}) }'",
    "docker compose down -v",
    "docker compose down --volumes",
    "docker-compose -f docker-compose.yml down -v",
    "psql -h 127.0.0.1 -p 5432",
    "psql postgresql://u@127.0.0.1:5432/db",
    "psql",
    "pg_dump --port=5432 db",
    "pg_dump -h localhost db",
    "PGPORT=5432 psql db",
    "alembic upgrade head",
    "cd apps/api && .venv/bin/python -m alembic upgrade head",
    "alembic downgrade -1",
    "python3.12 -m alembic stamp head",
    "DATABASE_URL=postgresql+psycopg://x@127.0.0.1:5432/ai_media_studio alembic upgrade head",
    "DATABASE_URL=postgresql://x@db.internal:55432/t_test alembic upgrade head",
    f"cat {ENVF}",
    f"cat apps/api/{ENVF}",
    f"python3 -c 'print(open(\"{ENVF}\").read())'",
    f"set -a; source {ENVF}; set +a",
    f"cp .env.example {ENVF}",
    f"less {ENVF}.production",
    f"wc -l < {ENVF}",
    f"git add -f {ENVF}.local",
    "cat secrets/server.pem",
    "cat ~/.ssh/id_rsa",
    "ls ~/.codex",
    "cat id_ed25519",
    "cp app.key /tmp",
    "env",
    "env | sort",
    "printenv",
    "printenv AI_API_KEY",
    "printenv DEEPSEEK_API_KEY",
    "echo $AI_API_KEY",
    'echo "${N8N_ENCRYPTION_KEY}"',
    "export -p",
    "python3.12 -c 'import os; print(os.environ[\"AI_API_KEY\"])'",
    "curl https://api." + "deepseek.com/v1/chat/completions",
    "curl https://ark.cn-beijing." + "volces.com/api/v3",
    "python3.12 -c 'import urllib.request; u=\"https://openspeech." + "bytedance.com\"'",
    "echo ok; git reset",
    "true && git clean -f",
    "false || git merge x",
    "echo x | git stash",
    "echo ok\ngit reset --hard",
    "bash -c 'git push -f origin feat/a'",
    "bash -lc \"sh -c 'git reset --hard'\"",
    "echo $(git reset)",
    "sudo -u root git clean -fd",
    "timeout 5 git merge x",
    "env FOO=1 git reset",
    "python3.12 -c 'import subprocess; subprocess.run([\"git\", \"push\", \"--force\"])'",
    "echo 'unterminated",
]

ALLOWED = [
    "git status",
    "git status --short --branch",
    "git fetch origin main cursor/x",
    "git push -u origin cursor/ai-rnd-system-6744",
    "git push origin feat/main-menu",
    "git log --oneline -5",
    "git log --grep merge",
    "git merge-base HEAD origin/main",
    "git stash list",
    "git stash show -p",
    "git checkout -b feat/new",
    "git -C . status",
    "cat .env.example",
    "rg IMAGE .env.example apps/web/.env.example",
    "scripts/rnd/status.sh",
    "scripts/rnd/run-checks.sh --all",
    "scripts/rnd/pack-review-zip.sh --prepare --task RND-01",
    "scripts/rnd/with-isolated-test-db.sh -- bash -c 'cd apps/api && .venv/bin/python -m pytest'",
    "rg -n 'process.env' apps/web/src",
    "rg import.meta.env apps/web",
    "python3.12 -m unittest discover -s scripts/rnd/tests",
    "scripts/rnd/with-isolated-test-db.sh --cwd apps/api -- .venv/bin/python -m pytest -q tests/test_assets.py",
    "bash scripts/rnd/with-isolated-test-db.sh --cwd apps/api -- .venv/bin/pytest -q",
    "scripts/rnd/run-checks.sh --backend",
    "git merge origin/main",
    "git merge --ff-only origin/main",
    "git merge --abort",
    "git pull --ff-only",
    "git pull --ff-only origin feat/work",
    "git commit -m \"$(cat <<'EOF'\nIt's a (test\nEOF\n)\"",
    "git push origin \"$(git branch --show-current)\"",
    "npm test && npm run build",
    "env FOO=1 git status",
    "printenv HOME",
    "echo merge later",
    f"DATABASE_URL={ISO} alembic upgrade head",
    f"cd apps/api && DATABASE_URL={ISO} .venv/bin/python -m alembic stamp base",
    f"export DATABASE_URL={ISO}; alembic downgrade -1",
    "alembic heads",
    "psql -h 127.0.0.1 -p 55432 -d ams_rnd_test",
    "psql postgresql://u@127.0.0.1:55432/ams_rnd_test",
    "docker compose down",
    "gh pr view 7",
    "gh pr list --state open",
    "for f in a b; do echo \"$f\"; done",
    "echo hi 2>&1 | tee /tmp/x",
    "cat <<'EOF' > /tmp/x\nhello\nEOF",
    "python3.12 - <<'PY'\nprint('x')\nPY",
    "git commit -m \"fix: guard force push\"",
    "x=$((1 + 2)); echo $x",
    "awk -F: '{print $1}' file",
    "(cd apps/web && npm test) > /tmp/log 2>&1",
    "set -euo pipefail",
]


class HookPolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.repo = cls.tmp.name
        for args in (["init", "-q", "-b", "feat/work"],):
            subprocess.run(["git", "-C", cls.repo, *args], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def decide(self, command, cwd=None):
        try:
            hp.shell_decision({"command": command, "cwd": cwd or self.repo})
            return "allow"
        except hp.Deny as exc:
            return "deny"

    def test_denied(self):
        for cmd in DENIED:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.decide(cmd), "deny")

    def test_allowed(self):
        for cmd in ALLOWED:
            with self.subTest(cmd=cmd):
                try:
                    hp.shell_decision({"command": cmd, "cwd": self.repo})
                except hp.Deny as exc:
                    self.fail(f"{cmd!r} denied: {exc}")

    def test_implicit_push_on_main(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "-C", d, "init", "-q", "-b", "main"], check=True)
            self.assertEqual(self.decide("git push", d), "deny")
            self.assertEqual(self.decide("git push origin HEAD", d), "deny")
            self.assertEqual(self.decide(f"git -C {d} push"), "deny")
            self.assertEqual(self.decide("git merge origin/main", d), "deny")
            self.assertEqual(self.decide("git merge --ff-only feat/x", d), "deny")
            self.assertEqual(self.decide("git pull --ff-only origin feat/x", d), "deny")
            self.assertEqual(self.decide("git merge --ff-only origin/main", d), "allow")

    def test_pytest_message(self):
        with self.assertRaises(hp.Deny) as caught:
            hp.shell_decision({"command": "python3.12 -m pytest", "cwd": self.repo})
        self.assertIn("with-isolated-test-db.sh", str(caught.exception))
        self.assertEqual(self.decide("cd apps/api && pytest", str(ROOT)), "deny")

    def test_checkout_existing_path(self):
        (Path(self.repo) / "file.txt").write_text("x")
        self.assertEqual(self.decide("git checkout file.txt"), "deny")


class ReadPolicyTest(unittest.TestCase):
    def read(self, path, **extra):
        hp.read_decision({"file_path": path, "content": "", **extra})

    def test_denied(self):
        home = str(Path.home())
        for p in (ENVF, f"/x/{ENVF}", f"apps/api/{ENVF}.development", f"/x/{ENVF}.staging", "/x/a.pem",
                  "/x/a.key", "/x/a.p12", "/x/id_rsa", "/x/id_ed25519", f"{home}/.codex/auth.json",
                  f"{home}/.deepseek/config", "~/.codex/x", "~/.deepseek/y"):
            with self.subTest(p=p), self.assertRaises(hp.Deny):
                self.read(p)

    def test_allowed(self):
        for p in ("/x/README.md", "/x/.env.example", "/x/apps/web/.env.example", "/x/env.py"):
            self.read(p, attachments=[])

    def test_attachments(self):
        with self.assertRaises(hp.Deny):
            self.read("/x/README.md", attachments=[{"type": "file", "file_path": f"/x/{ENVF}"}])
        self.read("/x/README.md", attachments=[{"type": "rule", "file_path": "/x/.cursor/rules/project.mdc"}])


class DispatchTest(unittest.TestCase):
    def run_hook(self, script, data):
        out = subprocess.run([str(ROOT / ".cursor/hooks" / script)], input=data, capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)["permission"]

    def test_invalid_input_denied(self):
        for script in ("before-shell.sh", "before-read-file.sh"):
            for data in ("", "not json", "{}", "[]", '{"command": 3, "file_path": 3}'):
                with self.subTest(script=script, data=data):
                    self.assertEqual(self.run_hook(script, data), "deny")

    def test_dispatch(self):
        self.assertEqual(self.run_hook("before-shell.sh", json.dumps({"command": "git status", "cwd": str(ROOT)})), "allow")
        self.assertEqual(self.run_hook("before-shell.sh", json.dumps({"command": "git push -f", "cwd": str(ROOT)})), "deny")
        self.assertEqual(self.run_hook("before-read-file.sh", json.dumps({"file_path": str(ROOT / "README.md")})), "allow")

    def test_config_paths(self):
        cfg = json.loads((ROOT / ".cursor/hooks.json").read_text())
        for entries in cfg["hooks"].values():
            for entry in entries:
                self.assertTrue((ROOT / entry["command"]).is_file())
                self.assertTrue(entry.get("failClosed"))


if __name__ == "__main__":
    unittest.main()
