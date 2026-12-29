"""Token-based policy for the beforeShellExecution and beforeReadFile hooks.

This is a guard rail for agent actions. It cannot see tools that bypass the
shell, dynamically built strings, or what happens inside already-started programs.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rndlib import CREDENTIAL_DIRS, is_secret_path  # noqa: E402


class Deny(Exception):
    pass


MAX_DEPTH = 6

PAID_DOMAINS = (
    "deepseek.com", "volces.com", "volcengineapi.com", "openspeech.bytedance.com",
    "dashscope.aliyuncs.com", "dashscope-intl.aliyuncs.com", "api.openai.com",
    "api.anthropic.com", "api.moonshot.cn", "api.moonshot.ai", "open.bigmodel.cn",
    "api.minimax.chat", "api.minimaxi.com", "qianfan.baidubce.com", "aip.baidubce.com",
    "hunyuan.tencentcloudapi.com", "api.siliconflow.cn", "api.lingyiwanwu.com",
    "generativelanguage.googleapis.com", "api.stepfun.com", "spark-api-open.xf-yun.com",
    "api.coze.cn", "ark.cn-beijing",
)

SECRET_VAR = re.compile(
    r"(?i)(API_?KEY|SECRET|TOKEN|PASSWORD|PASSWD|ENCRYPTION_KEY|PRIVATE_KEY|ACCESS_KEY|"
    r"CREDENTIAL|DATABASE_URL|PGPASSWORD|AUTH_KEY|AUTHORIZATION|_PASS$|^PASS$)"
)
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish", "ash"}
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "fi", "done", "esac", "time"}
SEARCH_COMMANDS = {"rg", "grep", "egrep", "fgrep", "ag", "ack"}
TEXT_ONLY = {"echo", "printf"}
INTERPRETERS = re.compile(r"^(python[0-9.]*|pypy[0-9.]*|node|nodejs|deno|bun|ruby|perl|php|osascript|awk|gawk|mawk|nawk|lua|Rscript)$")

# A path component that names a .env file, including inside larger strings.
ENV_REF = re.compile(r"(?<![A-Za-z0-9_)\]])\.env((?:\.[A-Za-z0-9_.*?\[\]-]+)|[*\[?])?(?![A-Za-z0-9_])")
KEY_REF = re.compile(r"(?<![A-Za-z0-9_])id_(rsa|ed25519|ecdsa|dsa)(?:[._-][\w]+)?(?![A-Za-z0-9])")
CRED_DIR_REF = re.compile(
    r"(?:~|\$HOME|\$\{HOME\}|/home/[^/\s'\"]+|/Users/[^/\s'\"]+|/root)/(" +
    "|".join(re.escape(d) for d in CREDENTIAL_DIRS + (".netrc", ".pgpass", ".git-credentials", ".npmrc", ".pypirc")) +
    r"|\.config/(?:gh|gcloud))(?=$|[/\s'\"),;])"
)
VAR_REF = re.compile(r"\$(?:\{[#!]?|%?)([A-Za-z_][A-Za-z0-9_]*)")
PROC_ENV = re.compile(r"/proc/[^\s'\"]*/environ")


# ------------------------------------------------------------------ tokenizer

class Segment:
    def __init__(self) -> None:
        self.words: list[str] = []
        self.redirects: list[str] = []
        self.heredoc: list[str] = []
        self.piped_from_prev = False


HEREDOC_OP = re.compile(r"<<(-?)[ \t]*((?:'[^']*'|\"[^\"]*\"|\\.|[^\s;&|<>()])+)")


def _balanced(src: str, start: int, open_ch: str, close_ch: str) -> int:
    depth = 1
    i = start
    quote = None
    heredocs: list[tuple[str, bool]] = []
    while i < len(src):
        ch = src[i]
        if ch == "\\" and quote != "'":
            i += 2
            continue
        if quote:
            if ch == quote:
                quote = None
        elif open_ch == "(" and src.startswith("<<", i):
            if src.startswith("<<<", i):
                i += 3
                continue
            m = HEREDOC_OP.match(src, i)
            if m:
                delim = re.sub(r"['\"\\]", "", m.group(2))
                heredocs.append((delim, m.group(1) == "-"))
                i = m.end()
                continue
        elif ch == "\n" and heredocs:
            i += 1
            while heredocs:
                delim, strip = heredocs.pop(0)
                while i < len(src):
                    end = src.find("\n", i)
                    end = len(src) if end == -1 else end
                    line = src[i:end]
                    i = min(end + 1, len(src))
                    if (line.lstrip("\t") if strip else line) == delim:
                        break
            continue
        elif ch == "#" and open_ch == "(" and (i == start or src[i - 1] in " \t\n;"):
            end = src.find("\n", i)
            i = len(src) if end == -1 else end
            continue
        elif ch in "'\"":
            quote = ch
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise Deny("命令无法解析：括号不匹配。")


def tokenize(src: str) -> tuple[list[Segment], list[str], list[str]]:
    """Split a shell command into simple commands.

    Returns segments, nested command substitutions, and referenced variables.
    """
    segments: list[Segment] = []
    nested: list[str] = []
    variables: list[str] = []
    seg = Segment()
    buf: list[str] = []
    in_word = False
    pending_redirect = False
    pending_heredoc: list[tuple[str, Segment, bool, bool]] = []
    heredoc_mode: str | None = None
    i = 0
    n = len(src)

    def end_word() -> None:
        nonlocal buf, in_word, pending_redirect, heredoc_mode
        if not in_word:
            return
        word = "".join(buf)
        buf = []
        in_word = False
        if heredoc_mode:
            strip = heredoc_mode.endswith("-")
            pending_heredoc.append((word, seg, strip, heredoc_mode.startswith("q")))
            heredoc_mode = None
        elif pending_redirect:
            seg.redirects.append(word)
            pending_redirect = False
        else:
            seg.words.append(word)

    def end_segment(pipe: bool = False) -> None:
        nonlocal seg
        end_word()
        if seg.words or seg.redirects or seg.heredoc:
            segments.append(seg)
            seg = Segment()
            seg.piped_from_prev = pipe
        elif pipe:
            seg.piped_from_prev = True

    def scan_vars(text: str) -> None:
        variables.extend(VAR_REF.findall(text))

    def substitution(pos: int) -> tuple[str, int]:
        # pos at '$(' or '`<'
        if src[pos] == "`":
            end = src.find("`", pos + 1)
            while end != -1 and src[end - 1] == "\\":
                end = src.find("`", end + 1)
            if end == -1:
                raise Deny("命令无法解析：反引号不匹配。")
            inner = src[pos + 1:end]
            nested.append(inner)
            return "$(" + inner + ")", end + 1
        if src.startswith("$((", pos):
            end = _balanced(src, pos + 2, "(", ")")
            text = src[pos:end + 1]
            scan_vars(text)
            return text, end + 1
        end = _balanced(src, pos + 2, "(", ")")
        inner = src[pos + 2:end]
        nested.append(inner)
        return src[pos:end + 1], end + 1

    def dollar(pos: int) -> tuple[str, int]:
        if pos + 1 < n and src[pos + 1] == "(":
            return substitution(pos)
        if pos + 1 < n and src[pos + 1] == "{":
            end = _balanced(src, pos + 2, "{", "}")
            text = src[pos:end + 1]
            scan_vars(text)
            for sub in re.finditer(r"\$\(([^()]*)\)", text):
                nested.append(sub.group(1))
            return text, end + 1
        m = re.match(r"\$([A-Za-z_][A-Za-z0-9_]*)", src[pos:])
        if m:
            variables.append(m.group(1))
            return m.group(0), pos + len(m.group(0))
        return "$", pos + 1

    def read_heredocs(pos: int) -> int:
        while pending_heredoc:
            delim, owner, strip, quoted = pending_heredoc.pop(0)
            body: list[str] = []
            while pos < n:
                end = src.find("\n", pos)
                if end == -1:
                    end = n
                line = src[pos:end]
                pos = min(end + 1, n)
                if (line.lstrip("\t") if strip else line) == delim:
                    break
                body.append(line)
            text = "\n".join(body)
            owner.heredoc.append(text)
            if not quoted:
                scan_vars(text)
                j = 0
                while j < len(text):
                    if text.startswith("$(", j) and not text.startswith("$((", j):
                        e = _balanced(text, j + 2, "(", ")")
                        nested.append(text[j + 2:e])
                        j = e + 1
                        continue
                    if text[j] == "`":
                        e = text.find("`", j + 1)
                        if e != -1:
                            nested.append(text[j + 1:e])
                            j = e + 1
                            continue
                    j += 1
        return pos

    while i < n:
        ch = src[i]
        if heredoc_mode and not in_word and ch in "'\"\\":
            heredoc_mode = "q" + heredoc_mode
        if ch == "'":
            end = src.find("'", i + 1)
            if end == -1:
                raise Deny("命令无法解析：单引号不匹配。")
            buf.append(src[i + 1:end])
            in_word = True
            i = end + 1
            continue
        if ch == '"':
            in_word = True
            i += 1
            while True:
                if i >= n:
                    raise Deny("命令无法解析：双引号不匹配。")
                c = src[i]
                if c == '"':
                    i += 1
                    break
                if c == "\\" and i + 1 < n:
                    nxt = src[i + 1]
                    if nxt == "\n":
                        pass
                    elif nxt in '"\\$`':
                        buf.append(nxt)
                    else:
                        buf.append("\\" + nxt)
                    i += 2
                    continue
                if c == "$":
                    text, i = dollar(i)
                    buf.append(text)
                    continue
                if c == "`":
                    text, i = substitution(i)
                    buf.append(text)
                    continue
                buf.append(c)
                i += 1
            continue
        if ch == "\\":
            if i + 1 < n and src[i + 1] == "\n":
                i += 2
                continue
            if i + 1 < n:
                buf.append(src[i + 1])
                in_word = True
            i += 2
            continue
        if ch == "$":
            if src.startswith("$'", i):
                end = i + 2
                while end < n and src[end] != "'":
                    end += 2 if src[end] == "\\" else 1
                if end >= n:
                    raise Deny("命令无法解析：引号不匹配。")
                raw = src[i + 2:end]
                try:
                    decoded = raw.encode().decode("unicode_escape")
                except UnicodeDecodeError:
                    decoded = raw
                buf.append(decoded)
                in_word = True
                i = end + 1
                continue
            if src.startswith('$"', i):
                i += 1
                continue
            text, i = dollar(i)
            buf.append(text)
            in_word = True
            continue
        if ch == "`":
            text, i = substitution(i)
            buf.append(text)
            in_word = True
            continue
        if ch == "#" and not in_word:
            end = src.find("\n", i)
            i = n if end == -1 else end
            continue
        if ch in " \t\r":
            end_word()
            i += 1
            continue
        if ch == "\n":
            end_segment()
            i = read_heredocs(i + 1)
            continue
        if ch == ";":
            end_segment()
            i += 1
            continue
        if ch == "&":
            if src.startswith("&&", i):
                end_segment()
                i += 2
                continue
            if src.startswith("&>", i):
                end_word()
                pending_redirect = True
                i += 3 if src.startswith("&>>", i) else 2
                continue
            end_segment()
            i += 1
            continue
        if ch == "|":
            if src.startswith("||", i):
                end_segment()
                i += 2
                continue
            end_segment(pipe=True)
            i += 2 if src.startswith("|&", i) else 1
            continue
        if ch == "(":
            if not in_word and seg.words == ["case"]:
                pass
            end_segment()
            i += 1
            continue
        if ch == ")":
            end_segment()
            i += 1
            continue
        if ch in "<>":
            if i + 1 < n and src[i + 1] == "(":
                text, i = substitution(i)
                buf.append(text)
                in_word = True
                continue
            if in_word and "".join(buf).isdigit():
                buf = []
                in_word = False
            end_word()
            if src.startswith("<<<", i):
                pending_redirect = True
                i += 3
                continue
            if src.startswith("<<", i):
                i += 2
                heredoc_mode = "h"
                if i < n and src[i] == "-":
                    heredoc_mode = "h-"
                    i += 1
                continue
            i += 1
            if i < n and src[i] in ">|":
                i += 1
            if i < n and src[i] == "&":
                i += 1
                m = re.match(r"(\d+|-)", src[i:])
                if m:
                    i += len(m.group(0))
                    continue
            pending_redirect = True
            continue
        buf.append(ch)
        in_word = True
        i += 1
    end_segment()
    return segments, nested, variables


# ------------------------------------------------------------------ helpers

ASSIGN = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\+?=(.*)$", re.S)


def base(word: str) -> str:
    return os.path.basename(word)


def long_opt(arg: str, *names: str) -> bool:
    """Match a long option, including unambiguous abbreviations git accepts."""
    if not arg.startswith("--") or len(arg) < 3:
        return False
    given = arg[2:].split("=", 1)[0]
    for name in names:
        if given == name or (len(given) >= 3 and name.startswith(given)):
            return True
    return False


def short_has(arg: str, letters: str, value_letters: str = "") -> bool:
    if not arg.startswith("-") or arg.startswith("--") or len(arg) < 2:
        return False
    for c in arg[1:]:
        if c in letters:
            return True
        if c in value_letters:
            return False
    return False


class Context:
    def __init__(self, cwd: str) -> None:
        self.cwd = cwd if cwd and os.path.isdir(cwd) else os.getcwd()
        self.env: dict[str, str] = {}
        self.switched: str | None = None
        self.isolated = False

    def git_out(self, cwd: str, *args: str) -> str:
        try:
            out = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=2)
            return out.stdout.strip() if out.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def current(self, cwd: str) -> str:
        return self.switched if self.switched is not None else self.branch(cwd)

    def is_default(self, cwd: str, ref: str) -> bool:
        if is_protected(ref):
            return True
        remote_head = self.git_out(cwd, "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD")
        return bool(remote_head) and ref == remote_head.split("/", 1)[-1]

    def branch(self, cwd: str | None = None) -> str:
        try:
            out = subprocess.run(["git", "-C", cwd or self.cwd, "symbolic-ref", "--short", "-q", "HEAD"],
                                 capture_output=True, text=True, timeout=2)
            return out.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return ""


PROTECTED_BRANCHES = {"main", "master"}


def is_protected(ref: str) -> bool:
    ref = ref.lstrip("+")
    for prefix in ("refs/heads/", "heads/", "refs/remotes/origin/", "origin/"):
        if ref.startswith(prefix):
            ref = ref[len(prefix):]
    return ref in PROTECTED_BRANCHES


# ------------------------------------------------------------------ secret refs

def check_env_refs(text: str) -> None:
    for match in ENV_REF.finditer(text):
        suffix = match.group(1) or ""
        if suffix == ".example":
            continue
        raise Deny("禁止引用本地 .env 或 .env.* 文件。只允许使用 .env.example。")


def check_key_refs(word: str, command: str) -> None:
    if KEY_REF.search(word):
        raise Deny("禁止引用私钥文件。")
    if CRED_DIR_REF.search(word):
        raise Deny("禁止引用凭据目录或凭据文件。")
    if PROC_ENV.search(word):
        raise Deny("禁止读取进程环境变量。")
    candidates = re.split(r"[=\s:,'\"()]", word)
    for cand in candidates:
        name = os.path.basename(cand.rstrip("/"))
        lower = name.lower()
        if not lower:
            continue
        if lower.endswith((".pem", ".p12", ".pfx", ".jks", ".keystore")) and len(name) > 5:
            raise Deny("禁止引用私钥或证书文件。")
        if lower in (".netrc", ".pgpass", ".git-credentials"):
            raise Deny("禁止引用凭据文件。")
        if lower.endswith(".key") and len(name) > 4 and command not in TEXT_ONLY:
            if cand == word or cand == word.split("=", 1)[-1]:
                raise Deny("禁止引用私钥文件。")
    for lit in re.findall(r"[\"']([^\"'\s]+\.key)[\"']", word):
        raise Deny("禁止引用私钥文件。")


def check_domain_refs(words: list[str]) -> None:
    joined = " ".join(words).lower()
    for domain in PAID_DOMAINS:
        if domain in joined:
            raise Deny(f"禁止访问真实付费供应商域名 {domain}。")


# ------------------------------------------------------------------ git

GIT_GLOBAL_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--super-prefix", "--attr-source", "--exec-path"}
KNOWN_GIT = {
    "add", "am", "apply", "archive", "bisect", "blame", "branch", "bundle", "cat-file", "check-attr",
    "check-ignore", "check-ref-format", "checkout", "checkout-index", "cherry", "cherry-pick", "clean",
    "clone", "commit", "commit-tree", "config", "count-objects", "describe", "diff", "diff-files",
    "diff-index", "diff-tree", "fetch", "for-each-ref", "format-patch", "fsck", "gc", "grep", "hash-object",
    "help", "init", "log", "ls-files", "ls-remote", "ls-tree", "merge", "merge-base", "merge-tree",
    "merge-file", "mv", "name-rev", "notes", "pull", "push", "range-diff", "read-tree", "rebase",
    "reflog", "remote", "repack", "replace", "restore", "reset", "rev-list", "rev-parse", "revert",
    "rm", "shortlog", "show", "show-branch", "show-ref", "sparse-checkout", "stash", "status",
    "submodule", "switch", "symbolic-ref", "tag", "update-index", "update-ref", "var", "verify-commit",
    "version", "whatchanged", "worktree", "write-tree", "patch-id", "stage", "maintenance", "credential",
}


def check_git(args: list[str], ctx: Context, depth: int) -> None:
    cwd = ctx.cwd
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in GIT_GLOBAL_VALUE and not (arg == "--exec-path"):
            value = args[i + 1] if i + 1 < len(args) else ""
            if arg == "-C":
                cwd = os.path.join(cwd, os.path.expanduser(value))
            if arg in ("-c", "--config-env"):
                key = value.split("=", 1)[0].lower()
                if key.startswith(("alias.", "remote.", "push.", "url.", "core.sshcommand")):
                    raise Deny("禁止通过 git -c 改写别名、远端或推送配置。")
            i += 2
            continue
        if arg.startswith("-"):
            i += 1
            continue
        break
    if i >= len(args):
        return
    sub = args[i]
    rest = args[i + 1:]
    if "$" in sub:
        raise Deny("禁止使用动态 git 子命令。")

    if sub not in KNOWN_GIT:
        try:
            alias = subprocess.run(["git", "-C", cwd, "config", "--get", f"alias.{sub}"],
                                   capture_output=True, text=True, timeout=2).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            alias = ""
        if alias:
            expanded = alias[1:] if alias.startswith("!") else "git " + alias
            check_command(expanded + " " + " ".join(rest), ctx, depth + 1)
        return

    if sub == "push":
        check_push(rest, cwd, ctx)
    elif sub == "reset":
        raise Deny("禁止 git reset，以免丢失修改。")
    elif sub == "clean":
        raise Deny("禁止 git clean，以免丢失未跟踪文件。")
    elif sub == "stash":
        action = rest[0] if rest else ""
        if action not in ("list", "show"):
            raise Deny("禁止 git stash。只允许只读的 git stash list 和 git stash show。")
    elif sub == "restore":
        staged = any(long_opt(a, "staged") or short_has(a, "S", "s") for a in rest)
        worktree = any(long_opt(a, "worktree") or short_has(a, "W", "s") for a in rest)
        source = any(long_opt(a, "source") or short_has(a, "s", "") for a in rest)
        if not staged or worktree or source:
            raise Deny("禁止用 git restore 丢弃修改。")
        # --staged -s is blocked above; plain --staged is an unstage.
    elif sub == "checkout":
        check_checkout(rest, cwd, ctx)
    elif sub == "switch":
        check_switch(rest, ctx)
    elif sub == "merge":
        check_merge(rest, cwd, ctx)
    elif sub == "pull":
        check_pull(rest, cwd, ctx)
    elif sub == "worktree" and rest[:1] == ["remove"]:
        if any(long_opt(a, "force") or short_has(a, "f") for a in rest[1:]):
            raise Deny("禁止强制移除 worktree。")
    elif sub == "rebase":
        raise Deny("禁止 git rebase，以免改写历史。")
    elif sub in ("rm", "checkout-index", "read-tree"):
        if sub == "rm" and any(long_opt(a, "force") or short_has(a, "f") for a in rest):
            raise Deny("禁止用 git rm --force 丢弃修改。")
        if sub != "rm" and any(long_opt(a, "force", "reset") or short_has(a, "fu") for a in rest):
            raise Deny("禁止该 git 命令覆盖工作区修改。")
    elif sub == "update-ref":
        if any(is_protected(a) for a in rest if not a.startswith("-")):
            raise Deny("禁止直接改写 main 分支引用。")
    elif sub == "branch":
        names = [a for a in rest if not a.startswith("-")]
        changes = any(long_opt(a, "force", "delete", "move", "copy") or short_has(a, "dfDmMcC", "u") for a in rest)
        if changes and any(ctx.is_default(cwd, a) for a in names):
            raise Deny("禁止删除、改名或强制改写 main 分支。")
        if any(long_opt(a, "move") or short_has(a, "mM", "u") for a in rest) and ctx.is_default(cwd, ctx.current(cwd)):
            raise Deny("禁止改写 main 分支。")
    elif sub == "config":
        lowered = [a.lower() for a in rest]
        reading = any(a in ("--get", "--get-all", "--list", "-l", "--get-regexp", "get", "list") for a in lowered)
        if not reading:
            for a in lowered:
                if a.startswith(("alias.", "remote.", "push.", "url.")) and len([x for x in rest if not x.startswith("-")]) > 1:
                    raise Deny("禁止改写 git 别名、远端或推送配置。")
                if a.startswith("remote.") and a.endswith((".push", ".mirror")):
                    raise Deny("禁止改写推送配置。")
    elif sub == "credential":
        raise Deny("禁止通过 git credential 读取凭据。")
    elif sub == "fetch":
        for a in rest:
            if ":" in a and is_protected(a.split(":", 1)[1]) and not a.startswith(("http", "ssh", "git@")):
                if a.startswith("+") or not a.split(":", 1)[1].startswith("refs/remotes/"):
                    raise Deny("禁止用 git fetch 改写 main 分支。")
    elif sub in ("submodule", "bisect", "rebase-todo"):
        if "foreach" in rest or "run" in rest:
            key = "foreach" if "foreach" in rest else "run"
            inner = [a for a in rest[rest.index(key) + 1:] if a not in ("--recursive", "--quiet")]
            check_command(" ".join(inner), ctx, depth + 1)


CURRENT_BRANCH_EXPRS = {
    "$(git branch --show-current)", "$(git rev-parse --abbrev-ref HEAD)",
    "$(git symbolic-ref --short HEAD)", "$(git symbolic-ref --short -q HEAD)",
}
MAIN_UPSTREAM = {"origin/main", "refs/remotes/origin/main"}
FF_SAFE_OPTS = {"--ff-only", "-q", "--quiet", "-v", "--verbose", "--no-stat", "-n", "--stat", "--no-edit"}
SYNC_OPTS = FF_SAFE_OPTS | {"--no-ff", "--ff", "--no-commit", "--commit", "--edit", "-e"}


def _feature_branch(cwd: str, ctx: Context) -> str:
    current = ctx.current(cwd)
    if not current or ctx.is_default(cwd, current):
        return ""
    return current


def check_merge(args: list[str], cwd: str, ctx: Context) -> None:
    feature = _feature_branch(cwd, ctx)
    if args in (["--abort"], ["--continue"]) and feature:
        return
    opts, refs = [], []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-m", "--message"):
            opts.append("-m")
            i += 2
            continue
        if a.startswith("--message="):
            opts.append("-m")
        elif a.startswith("-"):
            opts.append(a)
        else:
            refs.append(a)
        i += 1
    if len(refs) != 1 or "$" in refs[0]:
        raise Deny("禁止该 git merge。同步功能分支请用 git merge origin/main。")
    target = refs[0]
    own = {f"origin/{ctx.current(cwd)}", f"refs/remotes/origin/{ctx.current(cwd)}", "@{u}", "@{upstream}"}
    if "--ff-only" in opts and set(opts) <= FF_SAFE_OPTS and "-m" not in opts:
        if feature or target in MAIN_UPSTREAM | own:
            return
        raise Deny("禁止把其他分支合并进 main。")
    if feature and target in MAIN_UPSTREAM and set(opts) <= SYNC_OPTS | {"-m"}:
        return
    raise Deny("禁止该 git merge。只允许 --ff-only，或在功能分支上执行 git merge origin/main。")


def check_pull(args: list[str], cwd: str, ctx: Context) -> None:
    opts = [a for a in args if a.startswith("-")]
    refs = [a for a in args if not a.startswith("-")]
    if "--ff-only" not in opts or not set(opts) <= FF_SAFE_OPTS | {"--no-rebase", "--prune"}:
        raise Deny("git pull 只允许 --ff-only。同步 main 请用 git fetch origin main 后在功能分支上 git merge origin/main。")
    current = ctx.current(cwd)
    if not refs:
        upstream = ctx.git_out(cwd, "rev-parse", "--abbrev-ref", f"{current}@{{upstream}}") if current else ""
        if not current or (upstream and upstream not in (f"origin/{current}",) and ctx.is_default(cwd, current)):
            raise Deny("无法确认 pull 的上游分支。")
        return
    if len(refs) == 1 and refs[0] == "origin" and current:
        return
    if len(refs) == 2 and refs[0] == "origin":
        ref = refs[1].removeprefix("refs/heads/")
        if "$" in ref or ":" in ref or ref.startswith("+"):
            raise Deny("请明确写出要拉取的分支。")
        if ref == current or (_feature_branch(cwd, ctx) and ref == "main"):
            return
    raise Deny("git pull --ff-only 只允许拉取当前分支的上游，或向功能分支拉取 main。")


def check_switch(args: list[str], ctx: Context) -> None:
    positional = []
    created = None
    i = 0
    while i < len(args):
        a = args[i]
        if long_opt(a, "force", "discard-changes", "force-create", "merge") or short_has(a, "fCm", "c"):
            raise Deny("禁止用 git switch 丢弃修改或重置分支。")
        if a in ("-c", "--create", "--orphan"):
            created = args[i + 1] if i + 1 < len(args) else ""
            i += 2
            continue
        if a.startswith(("--create=", "--orphan=")):
            created = a.split("=", 1)[1]
        elif a.startswith("-c") and not a.startswith("--"):
            created = a[2:]
        elif a.startswith("--detach") or a == "-d":
            created = ""
        elif not a.startswith("-") or a == "-":
            positional.append(a)
        i += 1
    target = created if created is not None else (positional[0] if positional else None)
    if target is not None:
        ctx.switched = "" if target == "-" or "$" in target else target


def check_push(args: list[str], cwd: str, ctx: Context) -> None:
    positional: list[str] = []
    repo = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            positional.extend(args[i + 1:])
            break
        if long_opt(arg, "force", "force-with-lease", "force-if-includes", "mirror", "all", "branches", "prune", "delete"):
            raise Deny("禁止 force、mirror、all 或删除式推送。")
        if long_opt(arg, "repo"):
            repo = arg.split("=", 1)[1] if "=" in arg else (args[i + 1] if i + 1 < len(args) else "")
            i += 1 if "=" in arg else 2
            continue
        if arg in ("--push-option", "--receive-pack", "--exec", "-o"):
            i += 2
            continue
        if short_has(arg, "fd", "o"):
            raise Deny("禁止 force 或删除式推送。")
        if arg.startswith("-"):
            i += 1
            continue
        positional.append(arg)
        i += 1
    refspecs = positional if repo is not None else positional[1:]
    current = ctx.current(cwd)
    if not refspecs:
        if not current or ctx.is_default(cwd, current):
            raise Deny("禁止推送到 main。")
        return
    for spec in refspecs:
        if spec in CURRENT_BRANCH_EXPRS:
            spec = "HEAD"
        elif "$" in spec or "`" in spec:
            raise Deny("推送目标不能使用变量。请写出明确的分支名。")
        if spec.startswith("+"):
            raise Deny("禁止 +refspec 强制推送。")
        if spec == ":" or spec.startswith(":"):
            raise Deny("禁止匹配式或删除式推送。")
        src_ref, _, dst = spec.partition(":")
        dst = dst or src_ref
        if dst in ("HEAD", "@"):
            dst = current
            if not dst:
                raise Deny("无法确认当前分支，拒绝推送。")
        if ctx.is_default(cwd, dst) or "*" in dst:
            raise Deny("禁止推送到 main。")


def check_checkout(args: list[str], cwd: str, ctx: Context) -> None:
    positional: list[str] = []
    new_branch = False
    created = ""
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            if args[i + 1:]:
                raise Deny("禁止用 git checkout 覆盖工作区文件。")
            break
        if long_opt(arg, "force", "ours", "theirs", "patch", "overlay", "pathspec-from-file", "merge", "conflict", "orphan-force"):
            raise Deny("禁止用 git checkout 丢弃修改。")
        if arg.startswith("-b") and len(arg) > 2:
            arg = "-b"
            args = args[:i] + ["-b", args[i][2:]] + args[i + 1:]
        if arg == "--orphan" or arg.startswith("--orphan="):
            new_branch, created = True, args[i + 1] if arg == "--orphan" and i + 1 < len(args) else arg.split("=", 1)[-1]
            i += 2 if arg == "--orphan" else 1
            continue
        if arg in ("-b", "-B"):
            if arg == "-B":
                raise Deny("禁止 git checkout -B 重置分支。")
            new_branch = True
            created = args[i + 1] if i + 1 < len(args) else ""
            i += 2
            continue
        if short_has(arg, "fpBm", "b"):
            raise Deny("禁止用 git checkout 丢弃修改。")
        if arg.startswith("-") and arg != "-":
            i += 1
            continue
        positional.append(arg)
        i += 1
    if new_branch:
        if len(positional) > 1:
            raise Deny("禁止用 git checkout 覆盖工作区文件。")
        ctx.switched = "" if "$" in created else created
        return
    if any(long_opt(a, "track") or a == "-t" for a in args) and positional:
        ctx.switched = positional[0].split("/", 1)[-1]
        return
    if any(long_opt(a, "detach") for a in args):
        ctx.switched = ""
        return
    if len(positional) > 1:
        raise Deny("禁止用 git checkout 覆盖工作区文件。")
    for target in positional:
        if target in (".", "./", "..", ":/", "*", ":") or any(c in target for c in "*?["):
            raise Deny("禁止用 git checkout 丢弃修改。")
        if target == "-" or "$" in target:
            ctx.switched = ""
        elif ctx.git_out(cwd, "rev-parse", "--verify", "-q", f"refs/heads/{target}") or is_protected(target):
            ctx.switched = target
        else:
            ctx.switched = ""
        if target != "-" and os.path.lexists(os.path.join(cwd, target)):
            try:
                is_ref = subprocess.run(["git", "-C", cwd, "rev-parse", "--verify", "-q", f"refs/heads/{target}"],
                                        capture_output=True, timeout=2).returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                is_ref = False
            if not is_ref:
                raise Deny("禁止用 git checkout 丢弃修改。")


# ------------------------------------------------------------------ other tools

def check_gh(args: list[str]) -> None:
    pos = [a for a in args if not a.startswith("-")]
    lowered = " ".join(args).lower()
    if "pr" in pos and "merge" in pos:
        raise Deny("禁止 gh pr merge。合并只能由项目所有者执行。")
    if pos and (pos[0] == "api" or "api" in pos):
        if re.search(r"/merges?\b|mergepullrequest|enablepullrequestautomerge|mergebranch|enqueuepullrequest", lowered) \
                or "merge" in lowered:
            raise Deny("禁止通过 gh api 执行合并。")
        if "graphql" in lowered and any(a.startswith("@") or "=@" in a or a in ("--input",) or a.startswith("--input=") for a in args):
            raise Deny("禁止使用无法检查内容的 gh api graphql 输入。")
        # REST writes to main refs via the API
        if re.search(r"git/refs/heads/(main|master)|refs/heads/(main|master)|branch=(main|master)\b", lowered):
            method_write = any(a in ("-X", "--method", "-f", "-F", "--field", "--raw-field", "--input") or a.startswith(("--method=", "-X")) for a in args)
            if method_write:
                raise Deny("禁止通过 gh api 改写 main。")
    if pos[:1] == ["auth"] and any(a in ("token", "--show-token", "-t") for a in args):
        raise Deny("禁止输出 GitHub 令牌。")
    if pos[:1] == ["alias"] and "set" in pos and "merge" in lowered:
        raise Deny("禁止创建合并别名。")


def check_docker(cmd: str, args: list[str], ctx: Context, depth: int) -> None:
    is_compose = cmd in ("docker-compose", "podman-compose") or "compose" in args
    if is_compose and "down" in args:
        tail = args[args.index("down") + 1:]
        if any(a.startswith("--volumes") or short_has(a, "v", "t") for a in tail):
            raise Deny("禁止删除 Compose 数据卷。")
    if "volume" in args and any(a in ("rm", "prune") for a in args):
        raise Deny("禁止删除 Docker 数据卷。")
    if "system" in args and "prune" in args:
        raise Deny("禁止 Docker system prune。")
    if "exec" in args or "run" in args:
        for j, a in enumerate(args):
            b = base(a)
            if b in SHELLS or b in ("psql", "pg_dump", "pg_dumpall", "pg_restore", "env", "printenv"):
                # The isolated test DB script runs internally; manual exec into running
                # containers is treated like a local command.
                check_simple(args[j:], {}, ctx, depth + 1)
                break


def check_postgres(cmd: str, args: list[str], env: dict[str, str]) -> None:
    ports: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-p", "--port"):
            ports.append(args[i + 1] if i + 1 < len(args) else "")
            i += 2
            continue
        if a.startswith("--port="):
            ports.append(a.split("=", 1)[1])
        elif a.startswith("-p") and a[2:].isdigit():
            ports.append(a[2:])
        elif short_has(a, "p", "hUdfcFtTLNoOnCERSe"):
            tail = a[a.index("p") + 1:] if "p" in a else ""
            if tail:
                ports.append(tail)
            else:
                ports.append(args[i + 1] if i + 1 < len(args) else "")
                i += 2
                continue
        for m in re.finditer(r"postgres(?:ql)?(?:\+\w+)?://\S+", a):
            try:
                parsed = urlparse(m.group(0))
                ports.append(str(parsed.port or 5432))
            except ValueError:
                ports.append("5432")
            q = re.search(r"[?&]port=(\d+)", m.group(0))
            if q:
                ports.append(q.group(1))
        m = re.search(r"(?:^|[=\s])port\s*=\s*'?(\d+)", a)
        if m and not a.startswith("--port="):
            ports.append(m.group(1))
        i += 1
    if not ports:
        ports.append(env.get("PGPORT", "5432"))
    for port in ports:
        if not port.isdigit() or int(port) == 5432:
            raise Deny(f"禁止 {cmd} 连接 5432 或默认端口的数据库。")


def isolated_db(url: str) -> bool:
    if not url or "$" in url:
        return False
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return False
    db = parsed.path.lstrip("/")
    return (
        parsed.scheme.startswith("postgres")
        and parsed.hostname == "127.0.0.1"
        and port is not None and 1024 <= port <= 65535 and port != 5432
        and not parsed.query
        and db not in ("", "ai_media_studio")
        and ("test" in db.lower() or db.startswith("wf6d3b_"))
    )


def db_isolated(ctx: Context, env: dict[str, str]) -> bool:
    return ctx.isolated or isolated_db(env.get("DATABASE_URL", ""))


def check_alembic(args: list[str], env: dict[str, str], ctx: Context) -> None:
    touches = any(a in ("upgrade", "downgrade", "stamp", "current", "check", "ensure_version", "--autogenerate")
                  for a in args)
    if touches and not db_isolated(ctx, env):
        raise Deny("禁止数据库迁移或连接配置库的 Alembic 操作。只有经 scripts/rnd/with-isolated-test-db.sh，"
                   "或在同一命令中用 DATABASE_URL 明确指定 127.0.0.1 高端口隔离测试库时才允许。")


def check_pytest(args: list[str], ctx: Context) -> None:
    """apps/api is this repository's pytest suite, so every direct run is refused."""
    if ctx.isolated or args in (["--version"], ["-V"], ["--help"], ["-h"]):
        return
    raise Deny("禁止直接运行后端 pytest。请在仓库根目录使用 scripts/rnd/run-checks.sh --backend，"
               "或 scripts/rnd/with-isolated-test-db.sh --cwd apps/api -- .venv/bin/python -m pytest -q tests/test_assets.py。")


def check_module(module: str, args: list[str], ctx: Context, env: dict[str, str]) -> None:
    head = module.split(".")[0]
    if head == "alembic":
        check_alembic(args, env, ctx)
    elif head == "pytest":
        check_pytest(args, ctx)
    elif module.startswith("app.cli") and not db_isolated(ctx, env):
        raise Deny("禁止直接运行后端管理命令。需要时请经 scripts/rnd/with-isolated-test-db.sh 运行。")


def check_env_cmd(args: list[str], ctx: Context, depth: int, env: dict[str, str]) -> None:
    i = 0
    env = dict(env)
    while i < len(args):
        a = args[i]
        m = ASSIGN.match(a)
        if m:
            env[m.group(1)] = m.group(2)
            i += 1
            continue
        if a in ("-u", "--unset", "-C", "--chdir"):
            if a in ("-u", "--unset") and i + 1 < len(args):
                env.pop(args[i + 1], None)
            if a in ("-C", "--chdir") and i + 1 < len(args):
                ctx.cwd = os.path.join(ctx.cwd, args[i + 1])
            i += 2
            continue
        if a in ("-S", "--split-string") and i + 1 < len(args):
            check_command(" ".join(args[i + 1:]), ctx, depth + 1)
            return
        if a in ("-i", "--ignore-environment", "-"):
            env = {}
            i += 1
            continue
        if a.startswith("-"):
            if a.startswith("--unset="):
                env.pop(a.split("=", 1)[1], None)
            i += 1
            continue
        break
    if i >= len(args):
        raise Deny("禁止全量打印环境变量。")
    check_simple(args[i:], env, ctx, depth + 1)


WRAPPERS = {
    "sudo": {"-u", "-g", "-h", "-p", "-C", "-D", "-r", "-t", "-U", "-T"},
    "doas": {"-u", "-C"},
    "nohup": set(),
    "command": set(),
    "builtin": set(),
    "exec": {"-a"},
    "nice": {"-n"},
    "ionice": {"-c", "-n", "-p"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
    "gtimeout": {"-s", "-k", "--signal", "--kill-after"},
    "time": {"-f", "-o"},
    "stdbuf": {"-i", "-o", "-e"},
    "xargs": {"-I", "-n", "-L", "-P", "-d", "-E", "-s", "-a", "--max-args", "--replace", "--delimiter"},
    "caffeinate": {"-t", "-w"},
    "unbuffer": set(),
    "setsid": set(),
    "watch": {"-n", "--interval"},
    "flock": {"-w", "-E"},
    "uv": set(),
    "poetry": set(),
    "pipenv": set(),
    "pdm": set(),
    "hatch": set(),
}


def strip_wrapper(cmd: str, args: list[str]) -> list[str] | None:
    values = WRAPPERS[cmd]
    i = 0
    if cmd in ("uv", "poetry", "pipenv", "pdm", "hatch"):
        if args[:1] != ["run"]:
            return None
        i = 1
    if cmd == "command" and args[:1] in (["-v"], ["-V"]):
        return None
    while i < len(args):
        a = args[i]
        if a == "--":
            i += 1
            break
        if a in values:
            i += 2
            continue
        if a.startswith("-") and len(a) > 1:
            i += 1
            continue
        if cmd == "sudo" and ASSIGN.match(a):
            i += 1
            continue
        break
    if cmd in ("timeout", "gtimeout", "flock") and i < len(args):
        i += 1
    return args[i:]


def check_python(args: list[str], ctx: Context, depth: int, env: dict[str, str]) -> None:
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--check-hash-based-pycs":
            i += 2
            continue
        if a.startswith("--"):
            i += 1
            continue
        if a.startswith("-") and len(a) > 1:
            flags = a[1:]
            step = 1
            for pos, flag in enumerate(flags):
                if flag not in "mcWX":
                    continue
                value = flags[pos + 1:]
                if not value:
                    value = args[i + 1] if i + 1 < len(args) else ""
                    step = 2
                if flag == "m":
                    check_module(value, args[i + step:], ctx, env)
                    return
                if flag == "c":
                    check_code(value, ctx, depth, env)
                    return
                break
            i += step
            continue
        if a != "-":
            target = base(a)
            if target in ("pytest", "py.test", "alembic"):
                check_simple(args[i:], env, ctx, depth + 1)
            elif "init_workspace" in a and not db_isolated(ctx, env):
                raise Deny("禁止直接运行后端管理命令。需要时请经 scripts/rnd/with-isolated-test-db.sh 运行。")
        return


def check_interpreter(cmd: str, args: list[str], ctx: Context, depth: int, env: dict[str, str]) -> None:
    if cmd.startswith(("python", "pypy")):
        check_python(args, ctx, depth, env)
        return
    code_parts: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-e", "--eval", "-p", "--print", "-r", "-E", "-c") or (a.startswith("-") and not a.startswith("--") and a[-1:] in "eE"):
            if i + 1 < len(args):
                code_parts.append(args[i + 1])
                i += 2
                continue
        if a.startswith("--eval="):
            code_parts.append(a.split("=", 1)[1])
        if cmd.endswith("awk") and not a.startswith("-"):
            if a != "-" and not code_parts:
                code_parts.append(a)
                break
        if not a.startswith("-") and a != "-" and not cmd.endswith("awk"):
            break
        i += 1
    for code in code_parts:
        check_code(code, ctx, depth, env)


def check_code(code: str, ctx: Context, depth: int, env: dict[str, str]) -> None:
    check_env_refs(code)
    check_key_refs(code, "")
    check_domain_refs([code])
    for m in re.finditer(r"(?:os\.environ(?:\.get)?|getenv|environ(?:\.get)?|ENV|process\.env|\$ENV)\s*[\[(.]?\s*[\"']?([A-Za-z_][A-Za-z0-9_]*)", code):
        if SECRET_VAR.search(m.group(1)):
            raise Deny("禁止读取密钥环境变量。")
    if re.search(r"(print|dict|list|repr|str|json\.dumps?|JSON\.stringify|console\.log)\s*\(\s*(dict\()?(os\.environ|environ|process\.env)\s*(\.items\(\)|\.copy\(\))?\)", code):
        raise Deny("禁止全量打印环境变量。")
    if re.search(r"for\s+\w+(\s*,\s*\w+)?\s+in\s+(os\.)?environ", code):
        raise Deny("禁止全量打印环境变量。")
    # Literal strings that look like shell commands.
    for lit in re.findall(r"[\"']([^\"'\n]+)[\"']", code):
        first = lit.strip().split(" ", 1)[0] if lit.strip() else ""
        known = {"git", "gh", "docker", "docker-compose", "alembic", "psql", "pg_dump", "printenv", "env", "pytest"} | SHELLS
        if first in known and " " in lit.strip():
            try:
                check_command(lit, ctx, depth + 1)
            except Deny:
                raise
    # Argument lists such as ["git", "push", "--force"].
    for lst in re.findall(r"\[([^\[\]]+)\]", code):
        items = re.findall(r"[\"']([^\"'\n]*)[\"']", lst)
        if items and base(items[0]) in {"git", "gh", "docker", "docker-compose", "alembic", "psql", "pg_dump", "printenv"} | SHELLS:
            check_simple(items, env, ctx, depth + 1)
    if re.search(r"alembic\.command|command\.(upgrade|downgrade|stamp)\(", code) and not db_isolated(ctx, env):
        raise Deny("禁止绕过隔离库执行数据库迁移。")
    if re.search(r"pytest\.main\(|runpy.*pytest", code):
        check_pytest([], ctx)
    if "init_workspace" in code and not db_isolated(ctx, env):
        raise Deny("禁止直接运行后端管理命令。")


def check_shell(args: list[str], ctx: Context, depth: int, env: dict[str, str]) -> None:
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-o", "+o", "-O", "+O", "--rcfile", "--init-file"):
            i += 2
            continue
        if a.startswith("--"):
            if a.startswith("--command="):
                _nested(a.split("=", 1)[1], ctx, depth, env)
                return
            i += 1
            continue
        if a.startswith(("-", "+")) and len(a) > 1:
            if a[0] == "-" and "c" in a[1:]:
                j = i + 1
                while j < len(args) and args[j].startswith("-") and args[j] != "--":
                    j += 2 if args[j] in ("-o", "-O") else 1
                if j < len(args) and args[j] == "--":
                    j += 1
                if j < len(args):
                    _nested(args[j], ctx, depth, env)
                return
            i += 1
            continue
        if base(a).endswith(".sh"):
            check_simple(args[i:], env, ctx, depth + 1)
        return


def _nested(script: str, ctx: Context, depth: int, env: dict[str, str]) -> None:
    saved_env, saved_cwd = ctx.env, ctx.cwd
    ctx.env = dict(env)
    try:
        check_command(script, ctx, depth + 1)
    finally:
        ctx.env, ctx.cwd = saved_env, saved_cwd


def check_simple(words: list[str], env: dict[str, str], ctx: Context, depth: int) -> None:
    if depth > MAX_DEPTH:
        raise Deny("命令嵌套过深，无法检查。")
    env = dict(env)
    if ctx.isolated and any(w.startswith(("DATABASE_URL=", "--unset=DATABASE_URL", "-uDATABASE_URL")) or w == "DATABASE_URL" for w in words):
        raise Deny("隔离库脚本内部不能改写 DATABASE_URL。")
    i = 0
    while i < len(words):
        w = words[i]
        if w in KEYWORDS:
            i += 1
            continue
        m = ASSIGN.match(w)
        if m:
            env[m.group(1)] = m.group(2)
            i += 1
            continue
        break
    if i >= len(words):
        ctx.env.update(env)
        return
    cmd = base(words[i])
    args = words[i + 1:]

    if words[i] in ("case", "for", "select", "function"):
        return

    if cmd in ("export", "declare", "typeset", "readonly", "local"):
        assigns = [a for a in args if ASSIGN.match(a)]
        for a in assigns:
            m = ASSIGN.match(a)
            ctx.env[m.group(1)] = m.group(2)
        others = [a for a in args if not a.startswith("-") and not ASSIGN.match(a)]
        if not assigns and cmd != "local":
            if not args or any(short_has(a, "p") for a in args) or (not others and any(short_has(a, "x") for a in args)):
                raise Deny("禁止全量打印环境变量。")
        return
    if cmd == "unset":
        for a in args:
            ctx.env.pop(a, None)
        return
    if cmd == "set" and not args:
        raise Deny("禁止全量打印环境变量。")
    if cmd == "cd":
        target = next((a for a in args if not a.startswith("-")), os.path.expanduser("~"))
        new = os.path.normpath(os.path.join(ctx.cwd, os.path.expanduser(target)))
        if os.path.isdir(new):
            ctx.cwd = new
        return
    if cmd == "env":
        check_env_cmd(args, ctx, depth, env)
        return
    if cmd == "printenv":
        names = [a for a in args if not a.startswith("-")]
        if not names or any(SECRET_VAR.search(n) for n in names):
            raise Deny("禁止打印全部环境变量或密钥变量。")
        return
    if cmd in WRAPPERS:
        if cmd == "sudo" and any(a in ("-s", "-i", "--shell", "--login") for a in args[:3]):
            inner = strip_wrapper(cmd, args)
            if inner:
                check_command(" ".join(inner), ctx, depth + 1)
            return
        inner = strip_wrapper(cmd, args)
        if inner:
            if cmd in ("watch",) and inner:
                check_command(" ".join(inner), ctx, depth + 1)
                return
            check_simple(inner, env, ctx, depth + 1)
        return
    if cmd in SHELLS:
        check_shell(args, ctx, depth, env)
        return
    if cmd == "eval":
        check_command(" ".join(args), ctx, depth + 1)
        return
    if cmd == "alias":
        for a in args:
            if "=" in a:
                check_command(a.split("=", 1)[1], ctx, depth + 1)
        return
    if cmd in ("trap",):
        if args and args[0] not in ("-p", "-l", "--"):
            check_command(args[0], ctx, depth + 1)
        return
    if cmd in ("git", "git.exe") or cmd.startswith("git-") and cmd[4:] in KNOWN_GIT:
        if cmd.startswith("git-"):
            check_git([cmd[4:], *args], ctx, depth)
        else:
            saved = ctx.cwd
            check_git(args, ctx, depth)
            ctx.cwd = saved
        return
    if cmd == "gh":
        check_gh(args)
        return
    if cmd in ("docker", "docker-compose", "podman", "podman-compose", "nerdctl"):
        check_docker(cmd, args, ctx, depth)
        return
    if cmd == "alembic":
        check_alembic(args, env, ctx)
        return
    if cmd in ("pytest", "py.test", "pytest-3"):
        check_pytest(args, ctx)
        return
    if cmd == "with-isolated-test-db.sh":
        check_isolated_wrapper(args, env, ctx, depth)
        return
    if cmd in ("psql", "pg_dump", "pg_dumpall", "pg_restore", "pgcli", "createdb", "dropdb", "psql-16"):
        check_postgres(cmd, args, env)
        return
    if INTERPRETERS.match(cmd):
        check_interpreter(cmd, args, ctx, depth, env)
        return
    if cmd == "find":
        for key in ("-exec", "-execdir", "-ok", "-okdir"):
            if key in args:
                start = args.index(key) + 1
                end = start
                while end < len(args) and args[end] not in (";", "+"):
                    end += 1
                check_simple(args[start:end], env, ctx, depth + 1)
        return
    if cmd == "tmux" and any(a in ("send-keys", "send", "new-session", "new", "new-window", "split-window", "respawn-pane") for a in args):
        for a in args:
            if " " in a and not a.startswith("-"):
                check_command(a, ctx, depth + 1)
        return
    if cmd in ("ssh", "su", "runuser", "script"):
        for idx, a in enumerate(args):
            if a in ("-c", "--command") and idx + 1 < len(args):
                check_command(args[idx + 1], ctx, depth + 1)
                return
        if cmd == "ssh":
            for a in reversed(args):
                if " " in a:
                    check_command(a, ctx, depth + 1)
                    break
        return
    if cmd.startswith("$") or "$(" in cmd:
        # Dynamic command names hide intent; inspect if the remaining words look like git.
        if args and args[0] in ("push", "reset", "clean", "stash", "restore", "merge", "checkout"):
            check_git(args, ctx, depth)
        elif any(a.startswith("-") and "m" in a for a in args[:4]):
            check_python(args, ctx, depth, env)
        return


def check_isolated_wrapper(args: list[str], env: dict[str, str], ctx: Context, depth: int) -> None:
    saved_cwd, saved_isolated, saved_env = ctx.cwd, ctx.isolated, ctx.env
    top = ctx.git_out(ctx.cwd, "rev-parse", "--show-toplevel") or ctx.cwd
    if args[:1] == ["--cwd"] and len(args) > 1:
        ctx.cwd = os.path.join(top, args[1])
        args = args[2:]
    if args[:1] == ["--"]:
        args = args[1:]
    ctx.isolated = True
    ctx.env = dict(env)
    try:
        check_simple(args, env, ctx, depth + 1)
    finally:
        ctx.cwd, ctx.isolated, ctx.env = saved_cwd, saved_isolated, saved_env


def _segment_command(words: list[str]) -> str:
    for w in words:
        if w in KEYWORDS or ASSIGN.match(w):
            continue
        return base(w)
    return ""


def check_command(command: str, ctx: Context, depth: int = 0) -> None:
    if depth > MAX_DEPTH:
        raise Deny("命令嵌套过深，无法检查。")
    segments, nested, variables = tokenize(command)
    for var in variables:
        if SECRET_VAR.search(var):
            raise Deny("禁止读取密钥环境变量。")
    for inner in nested:
        saved_env, saved_cwd = ctx.env, ctx.cwd
        ctx.env = dict(ctx.env)
        try:
            check_command(inner, ctx, depth + 1)
        finally:
            ctx.env, ctx.cwd = saved_env, saved_cwd

    prev_text: str | None = None
    passive = SEARCH_COMMANDS | TEXT_ONLY | {"cd", "head", "tail", "wc", "sort", "uniq", "git", "cut", "cat", "less", "true", ""}
    passive_only = depth == 0 and not nested and all(_segment_command(s.words) in passive for s in segments)
    for seg in segments:
        cmd = _segment_command(seg.words)
        for word in seg.words + seg.redirects:
            check_env_refs(word)
            check_key_refs(word, cmd if word in seg.words else "")
        for body in seg.heredoc:
            check_env_refs(body)
            check_key_refs(body, cmd)

        is_search = cmd in SEARCH_COMMANDS or (cmd == "git" and any(w in ("grep", "log", "commit") for w in seg.words[1:4]))
        if not (is_search and passive_only):
            check_domain_refs(seg.words + seg.redirects + seg.heredoc)

        check_simple(seg.words, ctx.env, ctx, depth)

        stdin_text = "\n".join(seg.heredoc)
        if not stdin_text and seg.piped_from_prev and prev_text:
            stdin_text = prev_text
        if not stdin_text and seg.redirects:
            pass
        if stdin_text:
            if cmd in SHELLS:
                _nested(stdin_text, ctx, depth, ctx.env)
            elif INTERPRETERS.match(cmd) or cmd in ("xargs",):
                if cmd == "xargs":
                    pass
                else:
                    check_code(stdin_text, ctx, depth, ctx.env)
        if seg.redirects and (cmd in SHELLS or INTERPRETERS.match(cmd)):
            for r in seg.redirects:
                if " " in r:
                    if cmd in SHELLS:
                        _nested(r, ctx, depth, ctx.env)
                    else:
                        check_code(r, ctx, depth, ctx.env)
        if cmd in TEXT_ONLY:
            idx = seg.words.index(next(w for w in seg.words if base(w) == cmd))
            prev_text = " ".join(w for w in seg.words[idx + 1:] if w not in ("-n", "-e", "-E"))
        elif cmd == "cat" and seg.heredoc:
            prev_text = "\n".join(seg.heredoc)
        else:
            prev_text = None


def shell_decision(payload: dict) -> None:
    command = payload.get("command")
    if not isinstance(command, str) or not command.strip():
        raise Deny("Hook 输入无效：缺少 command。")
    cwd = payload.get("cwd") or ""
    if not isinstance(cwd, str):
        raise Deny("Hook 输入无效：cwd 类型错误。")
    check_command(command, Context(cwd))


def _check_read_path(path: object) -> None:
    if not isinstance(path, str) or not path.strip():
        raise Deny("Hook 输入无效：缺少 file_path。")
    if is_secret_path(path) or is_secret_path(os.path.realpath(os.path.expanduser(path))):
        raise Deny("禁止读取凭据或密钥文件。只允许查看 .env.example。")


def read_decision(payload: dict) -> None:
    _check_read_path(payload.get("file_path"))
    attachments = payload.get("attachments", [])
    if attachments is None:
        attachments = []
    if not isinstance(attachments, list):
        raise Deny("Hook 输入无效：attachments 类型错误。")
    for item in attachments:
        if isinstance(item, str):
            _check_read_path(item)
        elif isinstance(item, dict):
            _check_read_path(item.get("file_path", item.get("path")))
        else:
            raise Deny("Hook 输入无效：attachments 条目类型错误。")


def main(kind: str) -> int:
    try:
        payload = json.loads(sys.stdin.read())
        if not isinstance(payload, dict):
            raise Deny("Hook 输入无效：需要 JSON 对象。")
        (shell_decision if kind == "shell" else read_decision)(payload)
        result = {"permission": "allow"}
    except Deny as exc:
        result = {"permission": "deny", "user_message": str(exc)}
    except Exception:  # noqa: BLE001 - fail closed on any unexpected input
        result = {"permission": "deny", "user_message": "Hook 输入无效，已拒绝。"}
    if kind == "shell" and result["permission"] == "deny":
        result["agent_message"] = result["user_message"]
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
