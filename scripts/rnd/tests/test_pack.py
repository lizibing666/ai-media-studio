"""Regression tests for review packaging and secret scanning."""

import hashlib
import json
import os
import zipfile

from helpers import ROOT, RepoCase, secret_value
import rndlib as r


class PathRules(RepoCase):
    def test_rules(self):
        for p in ("storage/audio/x.bin", "storage/x", "./storage/covers/c.dat", "a/storage/assets/z",
                  "img.png", "x/y.JPG", "v.mp4", "s.wav", "i.webp"):
            self.assertTrue(r.is_media_path(p), p)
        self.assertFalse(r.is_media_path("storage/audio/.gitkeep"))
        self.assertFalse(r.is_media_path("apps/web/src/App.vue"))
        self.assertTrue(r.is_secret_path("apps/api/.e" + "nv.local"))
        self.assertFalse(r.is_secret_path(".env.example"))


class Scanner(RepoCase):
    def test_detects(self):
        s = secret_value()
        lines = [
            f"AI_API_KEY={s}", f"+AI_API_KEY={s}", f" AI_API_KEY={s}", f"-IMAGE_API_KEY={s}",
            f"export TTS_API_KEY={s}", '+export TTS_API_KEY="%s"' % s, f"AI_API_KEY='{s}'",
            f"\"ai_api_key\": \"{s}\"", f"N8N_ENCRYPTION_KEY={s}", f"+  N8N_ENCRYPTION_KEY: {s}",
            f"DEEPSEEK_API_KEY={s}", "x = '" + "sk" + "-" + s + s + "'",
            "ghp" + "_" + s + s, "github" + "_pat_" + s + s, "AK" + "IA" + "QWERTYUIOPASDFGH",
            f"postgresql://user:{s}@db.example.org:5432/app",
            f"AI_API_KEY={s} # change-me",
            f"+change-me AI_API_KEY={s}",
            f"monkeypatch.setenv(\"AI_API_KEY\", \"{s}\")",
            "-----BEGIN " + "OPENSSH PRIVATE KEY-----",
        ]
        for line in lines:
            with self.subTest(line=line):
                self.assertTrue(r.scan_line(line))

    def test_placeholder_only_this_line(self):
        text = f"AI_API_KEY=replace-with-local-secret\nIMAGE_API_KEY={secret_value()}\n"
        self.assertEqual([n for n, _ in r.scan_text(text)], [2])

    def test_env_alias_pair_is_not_a_secret(self):
        line = 'validation_alias=AliasChoices("TTS_API_KEY", "TTS_VOLCENGINE_API_KEY"),'
        self.assertEqual(r.scan_line(line), [])
        leaked = f'"TTS_API_KEY", "{secret_value()}"'
        self.assertTrue(r.scan_line(leaked))
        for value in ("mysecret", "supersecret", "MYSECRET"):
            with self.subTest(value=value):
                self.assertTrue(r.scan_line(f'"TTS_API_KEY", "{value}"'))
                self.assertTrue(r.scan_line(f'AliasChoices("TTS_API_KEY", "{value}")'))

    def test_repository_has_no_false_positives(self):
        hits = []
        for rel in r.worktree_files(ROOT):
            path = ROOT / rel
            if r.exclusion_reason(rel) or path.is_symlink() or not path.is_file():
                continue
            text = path.read_bytes().decode("utf-8", errors="replace")
            diffed = "\n".join("+" + l for l in text.splitlines())
            for body in (text, diffed):
                hits += [f"{rel}:{n}:{k}" for n, k in r.scan_text(body)]
        self.assertEqual(hits, [])


class Pack(RepoCase):
    def pack(self, expect=0):
        res = self.run_script("pack-review-zip.sh", str(self.out), "--name", "p", "--task", "T-1", expect=expect)
        if expect == 0:
            return zipfile.ZipFile(res.stdout.strip())
        return res

    def test_exclusions_and_snapshot(self):
        self.write("storage/audio/clip.ogg", "media-committed")
        self.write("cover.png", "image-committed")
        self.write("creds/.e" + "nv", "ENVCONTENT=1")
        os.symlink("/etc/hostname", self.repo / "link.txt")
        self.write("src/app.py", "print('changed')\n")
        self.commit()
        self.fake_checks()
        self.write("staged.pem", "stagedpem")
        self.git("add", "staged.pem")
        self.write("cover.png", "image-unstaged")
        self.write("loose.jpg", "loose")
        os.symlink("README.md", self.repo / "untracked-link")
        with self.pack() as z:
            names = z.namelist()
            blob = b"".join(z.read(n) for n in names if not n.startswith("meta/"))
            self.assertIn("repo/README.md", names)
            self.assertIn("repo/src/app.py", names)
            self.assertIn("CODEX_REVIEW_INSTRUCTIONS.md", names)
            mode = z.getinfo("repo/scripts/rnd/record-review.sh").external_attr >> 16
            self.assertTrue(mode & 0o111)
            for bad in ("storage/audio/clip.ogg", "cover.png", "creds/.e" + "nv", "link.txt", "staged.pem", "loose.jpg", "untracked-link"):
                self.assertNotIn("repo/" + bad, names)
                self.assertNotIn(bad.encode(), blob)
            self.assertNotIn(b"image-unstaged", blob)
            self.assertNotIn(b"ENVCONTENT", blob)
            self.assertIn(b"changed", z.read("diffs/committed.diff"))
            listing = z.read("meta/SHA256.txt").decode()
            self.assertNotIn("meta/SHA256.txt", listing)
            for line in listing.splitlines():
                digest, name = line.split("  ", 1)
                self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(), digest)
            self.assertEqual(len(listing.splitlines()), len(names) - 1)

    def test_secret_in_diff_only_aborts(self):
        self.git("switch", "-q", "main")
        self.write("conf.txt", f"DEEPSEEK_API_KEY={secret_value()}\n")
        self.commit()
        self.git("switch", "-q", "-c", "feat/clean")
        self.write("conf.txt", "ok\n")
        self.commit()
        self.fake_checks()
        res = self.pack(expect=2)
        self.assertIn("diffs/committed.diff", res.stderr)
        self.assertNotIn(secret_value(), res.stderr)

    def test_only_latest_logs(self):
        self.write("tmp/rnd-logs/old/backend.txt", "OLD FAILURE\n")
        self.write("tmp/rnd-logs/summary-old.txt", "OLD\n")
        self.fake_checks(run_id="new")
        with self.pack() as z:
            logs = sorted(n for n in z.namelist() if n.startswith("logs/"))
            self.assertEqual(logs, ["logs/latest.json", "logs/rnd.txt"])
            self.assertEqual(json.loads(z.read("logs/latest.json"))["run_id"], "new")

    def test_prepare(self):
        res = self.run_script("pack-review-zip.sh", "--prepare", "--task", "RND-01")
        self.assertIn("command: scripts/rnd/pack-review-zip.sh tmp/review-packages --name rnd-review-RND-01 --task RND-01", res.stdout)
        self.assertFalse((self.repo / "tmp" / "review-packages").exists())
