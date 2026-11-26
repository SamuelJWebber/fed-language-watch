"""Freeze hardening manifest (audit finding F3).

The ORIGINAL freeze is the pair of protocol commits on 2026-11-25 plus
the serialized lexicon_v1_frozen.json (sha256 9f4f9dd8...). This module
writes a LATER, separately-dated hardening manifest: it hashes the
scoring-relevant SOURCE files and records the freeze commit hashes, so
any later code drift in word_diff / parse_decision / scoring is
detectable, not just stem drift. The manifest is dated when it is
created and never claims the original freeze date - the original
artifacts keep their own timestamps (no backdating).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FROZEN_PATH = REPO_ROOT / "lexicon_v1_frozen.json"
MANIFEST_PATH = REPO_ROOT / "freeze_manifest_v1_hardening.json"
SOURCE_FILES = ("fedwatch/lexicon.py", "fedwatch/statements.py",
                "fedwatch/decisions.py", "fedwatch/release.py",
                "fedwatch/frozen_v1/lexicon.py",
                "fedwatch/frozen_v1/statements.py",
                "fedwatch/frozen_v1/decisions.py",
                "fedwatch/frozen_v1/surprise.py", "fedwatch/market.py")
FREEZE_COMMITS = ("b4db603", "7e7eb3c")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def commit_time(commit: str) -> str:
    return subprocess.run(
        ["git", "log", "--format=%cI", "-1", commit],
        cwd=REPO_ROOT, capture_output=True, text=True,
        check=True).stdout.strip()


def build_manifest() -> dict:
    frozen = json.loads(FROZEN_PATH.read_text())
    return {
        "kind": "freeze hardening manifest (LATER artifact - not the "
                "original freeze)",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "original_freeze": {
            "protocol_commits": [
                {"commit": c, "committed": commit_time(c)}
                for c in FREEZE_COMMITS],
            "serialized_lexicon_file": "lexicon_v1_frozen.json",
            "serialized_at_utc": frozen["frozen_utc"],
            "serialized_sha256": frozen["sha256"],
            "note": "The protocol was frozen at the commits above on "
                    "2026-11-25 (America/New_York). lexicon_v1_frozen.json "
                    "was serialized later (its own frozen_utc is the "
                    "serialization time, not the freeze decision time) "
                    "and carries the stems exactly as frozen. This "
                    "manifest, created later still, hardens the freeze "
                    "by hashing the scoring source code as well."},
        "source_sha256": {f: sha256_file(REPO_ROOT / f)
                          for f in SOURCE_FILES},
        "lexicon_v1_frozen_json_sha256": sha256_file(FROZEN_PATH),
    }


def write_manifest(path: Path = MANIFEST_PATH) -> dict:
    m = build_manifest()
    path.write_text(json.dumps(m, indent=2))
    return m


def check_manifest(manifest_path: Path = MANIFEST_PATH) -> dict:
    """Re-hash the sources and compare to the manifest: drift report."""
    m = json.loads(manifest_path.read_text())
    current = {f: sha256_file(REPO_ROOT / f) for f in SOURCE_FILES}
    if sha256_file(FROZEN_PATH) != m["lexicon_v1_frozen_json_sha256"]:
        return {"matches": False, "drift": {"frozen_stems": "file changed"}}
    drift = {f: {"manifest": m["source_sha256"].get(f), "current": h}
             for f, h in current.items()
             if m["source_sha256"].get(f) != h}
    blocking = {f: value for f,value in drift.items() if f.startswith("fedwatch/frozen_v1/")}
    return {"matches": not blocking, "drift": blocking,
            "nonfatal_driver_drift": {f:value for f,value in drift.items() if f not in blocking},
            "manifest_created_utc": m["created_utc"]}


if __name__ == "__main__":
    out = write_manifest()
    print(json.dumps({"wrote": str(MANIFEST_PATH),
                      "created_utc": out["created_utc"]}, indent=2))
