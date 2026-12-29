"""Tests for invoke-ai-review.sh gate behaviour."""

import os
import unittest

from helpers import RepoCase


class AiReview(RepoCase):
    def test_disabled_by_default(self):
        self.run_script("invoke-ai-review.sh", "validate", expect=2)

    def test_enabled_without_keys(self):
        self.env["RND_AI_REVIEW_ENABLED"] = "true"
        self.run_script("invoke-ai-review.sh", "validate", expect=2)

    def test_enabled_with_keys_validate_only(self):
        self.env["RND_AI_REVIEW_ENABLED"] = "true"
        self.env["AI_PROVIDER"] = "deepseek"
        self.env["AI_API_BASE_URL"] = "https://api.deepseek.com"
        self.env["AI_API_" + "KEY"] = "test-key-not-real"
        self.env["AI_MODEL"] = "deepseek-chat"
        res = self.run_script("invoke-ai-review.sh", "validate", "--task", "T-1")
        self.assertIn("validate-only", res.stdout)
        self.assertNotIn("test-key-not-real", res.stdout + res.stderr)

    def test_network_flag_still_refuses(self):
        self.env["RND_AI_REVIEW_ENABLED"] = "true"
        self.env["RND_AI_REVIEW_ALLOW_NETWORK"] = "1"
        for name in ("AI_PROVIDER", "AI_API_BASE_URL", "AI_MODEL"):
            self.env[name] = "x"
        self.env["AI_API_" + "KEY"] = "x"
        self.run_script("invoke-ai-review.sh", "validate", expect=2)


if __name__ == "__main__":
    unittest.main()