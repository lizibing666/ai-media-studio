"""Print the latest check and review state."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review  # noqa: E402
import rndlib as r  # noqa: E402

current = r.fingerprint(r.ROOT)
checks = r.read_json(r.log_dir() / "latest.json")
if isinstance(checks, dict):
    fresh = "current" if checks.get("fingerprint") == current else "stale"
    print(f"checks: {checks.get('result')} scope={checks.get('scope')} run={checks.get('run_id')} ({fresh})")
else:
    print("checks: none")
record = r.read_json(review.record_path(r.ROOT))
problems = review.validate(record, current, root=r.ROOT)
print("review: " + ("valid approved" if not problems else "; ".join(problems)))
