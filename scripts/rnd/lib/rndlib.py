"""Shared helpers for the R&D scripts. Standard library only."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[3]
SHANGHAI = timezone(timedelta(hours=8), "Asia/Shanghai")

KEY_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore")
KEY_NAMES = ("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa")
CREDENTIAL_DIRS = (".codex", ".deepseek", ".ssh", ".aws", ".gnupg", ".kube", ".docker")
CREDENTIAL_FILES = (".netrc", ".pgpass", ".git-credentials", ".npmrc", ".pypirc")
MEDIA_SUFFIXES = (
    ".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".flv", ".wmv", ".mpeg", ".mpg", ".3gp",
    ".mp3", ".wav", ".m4a", ".aac", ".flac", ".aiff", ".aif", ".ogg", ".oga", ".opus", ".wma", ".pcm",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".ico", ".heic", ".heif",
    ".avif", ".svg", ".psd", ".raw",
)


def die(message: str, code: int = 1) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(code)


def now() -> str:
    return datetime.now(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S Asia/Shanghai")


def git(root: Path, *args: str, check: bool = True) -> bytes:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if check and result.returncode != 0:
        die(f"git {args[0]} failed: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout if result.returncode == 0 else b""


def git_text(root: Path, *args: str, check: bool = True) -> str:
    return git(root, *args, check=check).decode("utf-8", errors="replace")


def nul_list(data: bytes) -> list[str]:
    return [os.fsdecode(item) for item in data.split(b"\0") if item]


def path_parts(path: str) -> list[str]:
    normalized = path.replace("\\", "/")
    return [part for part in normalized.split("/") if part not in ("", ".")]


def is_env_name(name: str) -> bool:
    lower = name.lower()
    if lower == ".env.example":
        return False
    return lower == ".env" or lower.startswith(".env.")


def is_key_name(name: str) -> bool:
    lower = name.lower()
    if lower.endswith(KEY_SUFFIXES) and len(lower) > 4:
        return True
    if lower in CREDENTIAL_FILES:
        return True
    return any(lower == key or lower.startswith(key + ".") or lower.startswith(key + "-")
               or lower.startswith(key + "_") for key in KEY_NAMES)


def is_secret_path(path: str) -> bool:
    parts = path_parts(path)
    for part in parts:
        lower = part.lower()
        if lower in CREDENTIAL_DIRS or is_env_name(part):
            return True
    if not parts:
        return False
    joined = "/".join(part.lower() for part in parts)
    if ".config/gh" in joined or ".config/gcloud" in joined:
        return True
    return is_key_name(parts[-1])


def is_media_path(path: str) -> bool:
    parts = path_parts(path)
    if not parts:
        return False
    name = parts[-1].lower()
    if name.endswith(MEDIA_SUFFIXES):
        return True
    if "storage" in [part.lower() for part in parts[:-1]] and name != ".gitkeep":
        return True
    return False


def exclusion_reason(path: str) -> str | None:
    if is_secret_path(path):
        return "secret path"
    if is_media_path(path):
        return "media path"
    return None


# ---------------------------------------------------------------- secret scan

_ASSIGN = re.compile(
    r"(?<![A-Za-z0-9_])(?P<q>[\"']?)(?P<name>[A-Za-z_][A-Za-z0-9_]*)(?P=q)\s*(?::\s*str\s*)?(?P<op>:=|=>|=|:)\s*"
    r"(?P<value>\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|[^\s,;`)}\]|]+)"
)
_SECRET_KEY = re.compile(
    r"(?i)^(.*(api_?key|apikey|secret|secret_?key|password|passwd|encryption_?key|private_?key|"
    r"access_?key|auth_?token|access_?token|api_?token|bearer_?token|refresh_?token|client_?secret|"
    r"github_?token|gh_?token|bot_?token|webhook_?secret))$"
)
_UNQUOTED_ENV_KEY = re.compile(r"^[A-Z][A-Z0-9_]*$")
_PAIRS = re.compile(r"[\"'](?P<name>[A-Z0-9_]*(?:API_KEY|SECRET|PASSWORD|TOKEN|ENCRYPTION_KEY))[\"']\s*,\s*(?P<value>\"[^\"]*\"|'[^']*')")

_TOKENS = (
    ("sk token", re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{16,}")),
    ("github token", re.compile(r"(?<![A-Za-z0-9_])gh[pousr]_[A-Za-z0-9]{20,}")),
    ("github token", re.compile(r"(?<![A-Za-z0-9_])github_pat_[A-Za-z0-9_]{20,}")),
    ("aws key", re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])")),
    ("slack token", re.compile(r"(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{10,}")),
    ("google key", re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{30,}")),
    ("jwt", re.compile(r"(?<![A-Za-z0-9])eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("private key", re.compile("-----BEGIN " + r"(?:[A-Z0-9]+ )*PRIVATE KEY" + "-----")),
    ("bearer", re.compile(r"(?i)\bBearer\s+([A-Za-z0-9._~+/=-]{20,})")),
)
_URL_CRED = re.compile(
    r"[A-Za-z][A-Za-z0-9+.-]*://[^\s:/@'\"`]+:(?P<pw>[^\s/@'\"`]+)@[^\s'\"`]+"
)

_PLACEHOLDER_EXACT = {
    "", "none", "null", "nil", "false", "true", "pass", "password", "passwd", "pwd", "secret",
    "token", "key", "xxx", "xxxx", "todo", "redacted", "hidden", "masked", "forbidden",
    "str", "string", "undefined", "changeme", "change-me", "placeholder", "example", "test",
    "dummy", "fake", "stub", "ams-rnd-test-only", "not-set", "unset", "empty",
}
_PLACEHOLDER_PREFIX = re.compile(
    r"(?i)^(replace[-_]with|change[-_]?me|your[-_]|example[-_]|placeholder|stub[-_]|"
    r"dummy[-_]|fake[-_]|test[-_](key|secret|token|password|value)|sample[-_]|mock[-_]|"
    r"insert[-_]|todo[-_]|redacted)"
)


def is_placeholder(value: str) -> bool:
    v = value.strip().strip("\"'")
    lower = v.lower()
    if lower in _PLACEHOLDER_EXACT:
        return True
    if _PLACEHOLDER_PREFIX.match(v):
        return True
    if re.fullmatch(r"(\*+|x+|\.+|-+|_+)", lower):
        return True
    if lower.endswith("-not-for-output") or lower in {"secret-value", "test-api-key"}:
        return True
    # shell or template interpolation
    if v.startswith(("$", "${", "{{", "{", "%(", "%s", "<")) or (v.startswith("[") and v.endswith("]")):
        return True
    # descriptive Chinese prose
    if re.search(r"[\u4e00-\u9fff]", v):
        return True
    return False


def scan_line(line: str) -> list[str]:
    """Return finding kinds for one line. Exemptions apply only to the matched value."""
    findings: list[str] = []
    body = line[1:] if line[:1] in "+- " and line[:1] else line
    # Keep both views so a leading character is never lost for token matching.
    for kind, pattern in _TOKENS:
        for match in pattern.finditer(line):
            token = match.group(1) if pattern.groups else match.group(0)
            if kind != "private key":
                core = re.sub(r"^(sk-|gh[pousr]_|github_pat_|AKIA|ASIA|AIza)", "", token)
                if is_placeholder(core) or is_placeholder(token) or len(set(core)) <= 2:
                    continue
            findings.append(kind)
    for match in _URL_CRED.finditer(line):
        if not is_placeholder(match.group("pw")):
            findings.append("credentialed url")
    for match in _ASSIGN.finditer(body):
        name = match.group("name")
        if not _SECRET_KEY.match(name):
            continue
        value = match.group("value")
        quoted = value[:1] in "\"'"
        inner = value[1:-1] if quoted else value
        if is_placeholder(inner):
            continue
        if not quoted:
            # Only environment-style uppercase assignments carry unquoted literals.
            if not _UNQUOTED_ENV_KEY.match(name):
                continue
            if match.group("op") == ":" and re.search(r"[(\[]", inner):
                continue
            if re.fullmatch(r"[A-Za-z_][\w.]*\(.*", inner):
                continue
            if inner.startswith(("os.environ", "os.getenv", "settings.")):
                continue
        elif not inner.strip():
            continue
        findings.append(f"secret assignment {name}")
    for match in _PAIRS.finditer(body):
        inner = match.group("value")[1:-1]
        if _SECRET_KEY.match(match.group("name")) and not is_placeholder(inner):
            findings.append(f"secret assignment {match.group('name')}")
    return findings


def scan_text(text: str) -> list[tuple[int, str]]:
    results = []
    for number, line in enumerate(text.splitlines(), 1):
        for kind in scan_line(line):
            results.append((number, kind))
    return results


# ------------------------------------------------------------- fingerprint

def worktree_files(root: Path) -> list[str]:
    files = nul_list(git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"))
    return sorted(set(files))


def has_symlink(root: Path, rel: str) -> bool:
    current = root
    for part in PurePosixPath(rel).parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


# Status ledgers that may be written back after a check or review.
STATUS_LEDGERS = frozenset({
    "docs/rnd/STATUS.md",
    "docs/rnd/DELIVERY_REPORT.md",
    "docs/rnd/TASK_LEDGER.md",
    "docs/rnd/ISSUE_LEDGER.md",
    "docs/rnd/PROGRESS.md",
    "docs/rnd/REVIEW_SNAPSHOT.json",
})
MIN_AUTHORIZATION = 8


def authorization(value: str | None) -> str:
    text = " ".join((value or "").split())
    if len(text) < MIN_AUTHORIZATION:
        die(f"拒绝：--owner-authorization 授权说明至少 {MIN_AUTHORIZATION} 个字符。"
            "该说明由调用方自报，脚本无法验证真人身份。", 2)
    return text


def fingerprint(root: Path = ROOT) -> str:
    """SHA-256 of the working tree content, excluding the status ledgers."""
    digest = hashlib.sha256()
    for rel in worktree_files(root):
        if rel in STATUS_LEDGERS and not (root / rel).is_symlink():
            continue
        path = root / rel
        if has_symlink(root, rel):
            content = ("link:" + os.readlink(path) if path.is_symlink() else "link-parent").encode()
            mode = b"120000"
        elif path.is_file():
            if is_secret_path(rel):
                # Never read secret files; only record their identity.
                stat = path.stat()
                content = f"secret:{stat.st_size}:{stat.st_mtime_ns}".encode()
            else:
                content = path.read_bytes()
            mode = b"100755" if os.access(path, os.X_OK) else b"100644"
        else:
            continue
        digest.update(os.fsencode(rel) + b"\0" + mode + b"\0" + hashlib.sha256(content).digest())
    digest.update(b"task-auth\0" + hashlib.sha256(_task_auth_bind(root)).digest())
    return "sha256:" + digest.hexdigest()


def _parse_task_auth_from_ledger_text(text: str) -> bytes:
    lines = [ln for ln in text.splitlines() if ln.startswith("|")]
    rows = []
    for ln in lines[2:]:
        cells = [c.strip() for c in ln.split("|")[1:-1]]
        if len(cells) >= 5:
            rows.append(f"{cells[0]}|{cells[4]}|{cells[3]}")
    rows.sort()
    return "\n".join(rows).encode("utf-8")


def _task_auth_bind(root: Path) -> bytes:
    path = root / "docs/rnd/TASK_LEDGER.md"
    if not path.is_file():
        return b""
    return _parse_task_auth_from_ledger_text(path.read_text(encoding="utf-8"))


def _task_auth_bind_commit(root: Path, commit: str) -> bytes | None:
    out = git(root, "show", f"{commit}:docs/rnd/TASK_LEDGER.md", check=False)
    if not out:
        return None
    return _parse_task_auth_from_ledger_text(out.decode("utf-8", errors="replace"))


def commit_fingerprint(root: Path, commit: str) -> str | None:
    """Recompute the fingerprint from a commit's objects, or None if unknown."""
    entries = nul_list(git(root, "ls-tree", "-r", "-z", commit, check=False))
    if not entries:
        return None
    items = []
    for entry in entries:
        meta, _, rel = entry.partition("\t")
        mode, kind, sha = meta.split()
        if kind != "blob" or (rel in STATUS_LEDGERS and mode != "120000"):
            continue
        if is_secret_path(rel):
            return None
        items.append((rel, mode, sha))
    items.sort()
    blobs = subprocess.run(["git", "-C", str(root), "cat-file", "--batch"],
                           input="".join(sha + "\n" for _, _, sha in items).encode(),
                           capture_output=True, check=True).stdout
    digest = hashlib.sha256()
    pos = 0
    for rel, mode, _ in items:
        eol = blobs.index(b"\n", pos)
        size = int(blobs[pos:eol].split()[2])
        content = blobs[eol + 1:eol + 1 + size]
        pos = eol + 2 + size
        if mode == "120000":
            content = b"link:" + content
        digest.update(os.fsencode(rel) + b"\0" + mode.encode() + b"\0" + hashlib.sha256(content).digest())
    bind = _task_auth_bind_commit(root, commit)
    if bind is not None:
        digest.update(b"task-auth\0" + hashlib.sha256(bind).digest())
    return "sha256:" + digest.hexdigest()


def state_dir(root: Path = ROOT) -> Path:
    return root / "tmp" / "rnd-state"


def log_dir(root: Path = ROOT) -> Path:
    return root / "tmp" / "rnd-logs"


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".rnd-", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def write_json(path: Path, data) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def head_sha(root: Path = ROOT) -> str:
    return git_text(root, "rev-parse", "HEAD").strip()


def branch(root: Path = ROOT) -> str:
    return git_text(root, "rev-parse", "--abbrev-ref", "HEAD").strip()
