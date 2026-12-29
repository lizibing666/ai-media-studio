"""Tests for set-control.sh init-paused (orphan rnd-state, mode paused)."""

import json
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from helpers import RepoCase  # noqa: E402


class InitPaused(RepoCase):
    AUTH = "owner authorized init-paused shared state 2026-12-29"
    RESUME_AUTH = "owner resume concurrent race test 2026-12-29"

    def _heads(self):
        return subprocess.run(
            ["git", "-C", str(self.repo), "ls-remote", "--heads", "origin", "rnd-state"],
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        )

    def test_init_paused_creates_branch_mode_paused(self):
        self.assertEqual(self._heads().stdout.strip(), "")
        self.run_script("set-control.sh", "init-paused", "--owner-authorization", self.AUTH)
        self.assertIn("refs/heads/rnd-state", self._heads().stdout)
        shown = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(shown["control"]["mode"], "paused")
        self.assertEqual(shown["control"]["owner_authorization"], self.AUTH)

    def test_init_paused_rejects_without_auth(self):
        res = self.run_script("set-control.sh", "init-paused", "--owner-authorization", "short", expect=2)
        self.assertIn("owner-authorization", res.stderr)
        self.assertEqual(self._heads().stdout.strip(), "")

    def test_init_paused_rejects_when_owner_authorization_omitted(self):
        res = self.run_script("set-control.sh", "init-paused", expect=2)
        self.assertIn("owner-authorization", res.stderr)
        self.assertEqual(self._heads().stdout.strip(), "")

    def test_init_paused_rejects_when_branch_exists(self):
        self.run_script("set-control.sh", "init-paused", "--owner-authorization", self.AUTH)
        before = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.run_script("set-control.sh", "init-paused", "--owner-authorization", self.AUTH, expect=2)
        after = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(before, after)
        self.assertEqual(after["control"]["mode"], "paused")

    def test_init_paused_refuses_if_branch_appears_during_mutate(self):
        self.run_script(
            "set-control.sh",
            "resume",
            "--owner-authorization",
            self.RESUME_AUTH,
        )
        before = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(before["control"]["mode"], "running")

        import rnd_state  # noqa: E402

        real_fetch = rnd_state.fetch
        calls = {"n": 0}

        def fetch_stub(root):
            calls["n"] += 1
            if calls["n"] <= 2:
                return False
            return real_fetch(root)

        with mock.patch.object(rnd_state, "fetch", side_effect=fetch_stub):
            self.run_script("set-control.sh", "init-paused", "--owner-authorization", self.AUTH, expect=2)
        after = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(before, after)

    def test_init_paused_dispatch_and_next_task_refuse(self):
        self.run_script("set-control.sh", "init-paused", "--owner-authorization", self.AUTH)
        dispatch = subprocess.run(
            [sys.executable, str(self.repo / "scripts/rnd/lib/dispatch.py"), "once"],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(dispatch.returncode, 3)
        self.assertIn("refuse", dispatch.stdout)
        self.run_script("next-task.sh", expect=3)
        self.run_script("progress.sh", "boot", expect=3)

    def test_pause_does_not_create_when_missing(self):
        self.assertEqual(self._heads().stdout.strip(), "")
        self.run_script("set-control.sh", "pause", "stay missing")
        self.assertEqual(self._heads().stdout.strip(), "")

    def test_resume_still_creates_running(self):
        self.assertEqual(self._heads().stdout.strip(), "")
        self.run_script(
            "set-control.sh",
            "resume",
            "--owner-authorization",
            "owner resume creates running branch 2026-12-29",
        )
        self.assertIn("refs/heads/rnd-state", self._heads().stdout)
        shown = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(shown["control"]["mode"], "running")

    def test_resume_still_updates_existing_branch(self):
        self.run_script("set-control.sh", "init-paused", "--owner-authorization", self.AUTH)
        shown = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(shown["control"]["mode"], "paused")
        self.run_script(
            "set-control.sh",
            "resume",
            "--owner-authorization",
            self.RESUME_AUTH,
        )
        shown = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(shown["control"]["mode"], "running")
        self.assertEqual(shown["control"]["owner_authorization"], self.RESUME_AUTH)

    def test_init_paused_rejects_after_resume_branch_exists(self):
        self.run_script(
            "set-control.sh",
            "resume",
            "--owner-authorization",
            "owner resume blocks init-paused 2026-12-29",
        )
        before = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(before["control"]["mode"], "running")
        self.run_script("set-control.sh", "init-paused", "--owner-authorization", self.AUTH, expect=2)
        after = json.loads(self.run_script("rnd-state.sh", "show").stdout)
        self.assertEqual(before, after)

    def test_concurrent_init_paused_does_not_clobber_running(self):
        for _ in range(15):
            case = InitPaused()
            case.setUp()
            try:
                repo = case.repo
                env = case.env
                script = repo / "scripts/rnd/set-control.sh"

                def run_init():
                    return subprocess.run(
                        ["bash", str(script), "init-paused", "--owner-authorization", case.AUTH],
                        cwd=repo,
                        env=env,
                        capture_output=True,
                        text=True,
                    )

                def run_resume():
                    return subprocess.run(
                        ["bash", str(script), "resume", "--owner-authorization", case.RESUME_AUTH],
                        cwd=repo,
                        env=env,
                        capture_output=True,
                        text=True,
                    )

                with ThreadPoolExecutor(max_workers=2) as pool:
                    f_init = pool.submit(run_init)
                    f_resume = pool.submit(run_resume)
                    r_init = f_init.result()
                    r_resume = f_resume.result()
                shown = json.loads(case.run_script("rnd-state.sh", "show").stdout)
                if r_resume.returncode == 0:
                    self.assertEqual(shown["control"]["mode"], "running", msg=shown)
                    self.assertEqual(shown["control"]["owner_authorization"], case.RESUME_AUTH)
                elif shown["control"]["mode"] == "paused":
                    self.assertEqual(shown["control"]["owner_authorization"], case.AUTH)
            finally:
                case.tearDown()


if __name__ == "__main__":
    unittest.main()