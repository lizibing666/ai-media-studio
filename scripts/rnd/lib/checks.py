"""Record the latest check run as machine-readable JSON."""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rndlib as r  # noqa: E402

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def failures(text: str) -> list[str]:
    found: list[str] = []
    pytest_re = re.compile(r"^(FAILED|ERROR)\s+(\S+::\S+|\S+\.py)(?:\s+-\s+(.*))?")
    vitest_re = re.compile(r"^\s*(?:FAIL|×|❯)\s+(\S+\.(?:test|spec)\.[jt]sx?(?:\s*>\s*.*|\s*\(.*failed.*)?)")
    tsc_re = re.compile(r"^(\S+\(\d+,\d+\)|\S+:\d+:\d+)\s*[:-]?\s*(error TS\d+:.*)")
    unit_re = re.compile(r"^(FAIL|ERROR):\s+(\S+)\s+\((\S+)\)")
    pyfile_re = re.compile(r'^\s*File "([^"]+)", line (\d+)')
    last_py = None
    in_unit = False
    for raw in text.splitlines():
        line = ANSI.sub("", raw)
        m = pytest_re.match(line)
        if m and (":" in m.group(2) or line.startswith("ERROR ")):
            found.append(" ".join(p for p in (m.group(1), m.group(2), m.group(3) or "") if p)[:300])
            continue
        m = tsc_re.match(line)
        if m:
            found.append(f"{m.group(1)} {m.group(2)}"[:300])
            continue
        m = vitest_re.match(line)
        if m:
            found.append(m.group(1).strip()[:300])
            continue
        m = unit_re.match(line)
        if m:
            case = m.group(3) if m.group(3).endswith("." + m.group(2)) else f"{m.group(3)}.{m.group(2)}"
            found.append(f"{m.group(1)} {case}")
            in_unit = True
            last_py = None
            continue
        m = pyfile_re.match(line)
        if m and in_unit:
            last_py = f"{m.group(1)}:{m.group(2)}"
            continue
        if in_unit and last_py and re.match(r"^\w*(Error|Exception)\b", line):
            found[-1] += f" at {last_py}"
            in_unit = False
    unique = list(dict.fromkeys(found))
    return unique[:100]


def summary_line(text: str) -> str:
    for raw in reversed(text.splitlines()):
        line = ANSI.sub("", raw).strip()
        if re.search(r"\b\d+ (passed|failed|error|errors)\b", line) or re.match(r"^Ran \d+ tests?", line):
            return line.strip("= ")[:200]
    return ""


def write_fixture(root: Path, *, result: str = "PASS", scope: str = "all", simulated: object = False,
                  run_id: str = "run1", log_name: str = "rnd.txt", log_text: str = "Ran 1 test\n") -> dict:
    """Write a latest.json plus log for unit tests. Gates still verify hashes. Not used by E2E PASS."""
    run = r.log_dir(root) / run_id
    run.mkdir(parents=True, exist_ok=True)
    log_path = run / log_name
    log_path.write_text(log_text, encoding="utf-8")
    digest = hashlib.sha256(log_path.read_bytes()).hexdigest()
    data = {
        "run_id": run_id,
        "finished_at": r.now(),
        "scope": scope,
        "result": result,
        "branch": r.branch(root),
        "head": r.head_sha(root),
        "fingerprint": r.fingerprint(root),
        "simulated": simulated,
        "checks": [{
            "name": "rnd", "status": result, "exit_code": 0 if result == "PASS" else 1,
            "log": log_name, "log_sha256": digest, "detail": "", "summary": "fixture", "failures": [],
        }],
        "failures": [] if result == "PASS" else [{"check": "rnd", "status": "FAIL", "items": ["tests/a.py::t"]}],
    }
    r.write_json(r.log_dir(root) / "latest.json", data)
    return data


def main(argv: list[str]) -> int:
    root = r.ROOT
    cmd = argv[0]
    if cmd == "fingerprint":
        print(r.fingerprint(root))
        return 0
    if cmd != "finalize":
        r.die("usage: checks.py fingerprint | finalize <run_id> <scope> <fingerprint>")
    run_id, scope, before = argv[1:4]
    run = r.log_dir(root) / run_id
    checks = []
    for line in (run / "checks.tsv").read_text(encoding="utf-8").splitlines():
        name, status, code, logname, detail = (line.split("\t") + [""] * 5)[:5]
        entry = {"name": name, "status": status, "exit_code": int(code), "log": logname or None, "detail": detail, "failures": []}
        if logname and (run / logname).is_file():
            raw = (run / logname).read_bytes()
            entry["log_sha256"] = hashlib.sha256(raw).hexdigest()
            text = raw.decode("utf-8", errors="replace")
            entry["summary"] = summary_line(text)
            if status != "PASS":
                entry["failures"] = failures(text)
                if not entry["failures"]:
                    tail = [ANSI.sub("", t).strip() for t in text.splitlines() if t.strip()][-5:]
                    entry["failures"] = [t[:300] for t in tail]
        checks.append(entry)
    after = r.fingerprint(root)
    passed = bool(checks) and all(c["status"] == "PASS" for c in checks) and before == after
    result = {
        "run_id": run_id,
        "finished_at": r.now(),
        "scope": scope,
        "result": "PASS" if passed else "FAIL",
        "branch": r.branch(root),
        "head": r.head_sha(root),
        "fingerprint": after,
        "simulated": False,
        "tree_changed_during_run": before != after,
        "checks": checks,
        "failures": [
            {"check": c["name"], "status": c["status"], "detail": c["detail"], "items": c["failures"]}
            for c in checks if c["status"] != "PASS"
        ],
    }
    r.write_json(run / "result.json", result)
    lines = [f"{f['check']} {f['status']} {f['detail']}".rstrip() + "".join(f"\n  - {i}" for i in f["items"]) for f in result["failures"]]
    if before != after:
        lines.append("tree changed during the check run")
    (run / "failures.txt").write_text(("\n".join(lines) or "none") + "\n", encoding="utf-8")
    r.write_json(r.log_dir(root) / "latest.json", result)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
