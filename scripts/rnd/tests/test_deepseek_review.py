"""DeepSeek review with local HTTP stub."""

import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from helpers import ROOT, RepoCase



class Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        data = json.loads(body)
        if self.server.mode == "bad":  # type: ignore[attr-defined]
            payload = {"choices": [{"message": {"content": "not json"}}]}
        elif self.server.mode == "slow":  # type: ignore[attr-defined]
            import time
            time.sleep(3)
            payload = {"choices": [{"message": {"content": "{}"}}]}
        else:
            payload = {
                "choices": [{
                    "message": {
                        "content": json.dumps({"conclusion": "approved", "notes": "stub ok"}),
                    },
                }],
            }
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *_args):
        return


class DeepseekReview(RepoCase):
    def limits_allow(self):
        (self.repo / "docs/rnd/LIMITS.json").write_text(
            json.dumps({
                "extra_budget_usd": 1,
                "deepseek_real_calls": False,
                "max_deepseek_calls_per_day": 5,
            }),
            encoding="utf-8",
        )

    def start_stub(self, mode="ok"):
        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.mode = mode  # type: ignore[attr-defined]
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, port

    def env_for_stub(self, port: int):
        self.env["RND_DEEPSEEK_TEST_INJECT"] = "1"
        self.env["RND_AI_REVIEW_ENABLED"] = "true"
        self.env["AI_PROVIDER"] = "deepseek"
        self.env["AI_API_BASE_URL"] = f"http://127.0.0.1:{port}"
        self.env["AI_API_" + "KEY"] = "stub-key"
        self.env["AI_MODEL"] = "deepseek-chat"

    def test_budget_zero_rejects(self):
        self.run_script("invoke-ai-review.sh", "run", "--task", "T-1", "--developer", "dev", expect=2)

    def test_stub_success(self):
        import rnd_state

        bare = self.tmp.name + "/remote.git"
        rnd_state.init_bare_remote_for_tests(Path(bare))
        rnd_state.point_origin_at(self.repo, Path(bare))
        self.limits_allow()
        srv, port = self.start_stub()
        self.env_for_stub(port)
        try:
            out = self.repo / "tmp/out.json"
            self.run_script(
                "invoke-ai-review.sh", "run",
                "--task", "T-1", "--developer", "dev-a", "--reviewer", "rev-b",
                "--output", str(out),
                "--timeout", "5",
            )
            data = json.loads(out.read_text())
            self.assertEqual(data["conclusion"], "approved")
            snap = self.repo / "docs/rnd/REVIEW_SNAPSHOT.json"
            self.assertTrue(snap.is_file())
        finally:
            srv.shutdown()

    def test_bad_format(self):
        self.limits_allow()
        srv, port = self.start_stub("bad")
        self.env_for_stub(port)
        try:
            self.run_script(
                "invoke-ai-review.sh", "run",
                "--task", "T-1", "--developer", "dev-a",
                "--output", str(self.repo / "tmp/bad.json"),
                "--timeout", "5",
                expect=2,
            )
        finally:
            srv.shutdown()

    def test_over_daily_budget(self):
        self.limits_allow()
        (self.repo / "docs/rnd/LIMITS.json").write_text(
            json.dumps({"extra_budget_usd": 1, "max_deepseek_calls_per_day": 0}),
            encoding="utf-8",
        )
        self.env["RND_AI_REVIEW_ENABLED"] = "true"
        self.env["RND_DEEPSEEK_TEST_INJECT"] = "1"
        self.env["AI_PROVIDER"] = "deepseek"
        self.env["AI_API_BASE_URL"] = "http://127.0.0.1:9"
        self.env["AI_API_" + "KEY"] = "x"
        self.env["AI_MODEL"] = "deepseek-chat"
        out = self.run_script("invoke-ai-review.sh", "run", "--task", "T-1", "--developer", "dev", expect=2)
        self.assertIn("max_deepseek_calls_per_day", out.stderr + out.stdout)


if __name__ == "__main__":
    unittest.main()