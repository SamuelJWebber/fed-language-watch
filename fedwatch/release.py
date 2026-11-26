"""Release-day driver for the frozen 2026-12-09 prospective protocol.

docs/prospective-protocol-2026-12-09.md locks the lexicon and scoring for
the December statement. This module makes execution mechanical AND
enforces the freeze: it scores with the stems dumped into
lexicon_v1_frozen.json (created 2026-11-25, before the statement
exists), and it reports drift if the module's live stems no longer match
the frozen file (a later edit is lexicon v2 - exploratory, never
rewriting the v1 score).

Network functions are MANUAL ONLY; scoring/evaluation are pure and
tested offline.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from . import lexicon

FROZEN_PATH = Path(__file__).resolve().parent.parent / "lexicon_v1_frozen.json"
STATEMENT_URL = ("https://www.federalreserve.gov/newsevents/pressreleases/"
                 "monetary{date}a.htm")


def freeze_lexicon_v1(path: Path = FROZEN_PATH) -> dict:
    """Dump the v1 stems + content hash. Run ONCE at freeze time."""
    payload = {
        "version": "v1",
        "frozen_utc": datetime.now(timezone.utc).isoformat(),
        "note": "Prospective protocol 2026-12-09: these stems score the "
                "December statement. Later lexicon edits are v2 "
                "(exploratory) and never rewrite a v1 score.",
        "hawk_stems": list(lexicon.HAWK_STEMS),
        "dove_stems": list(lexicon.DOVE_STEMS),
    }
    canon = json.dumps({"hawk": payload["hawk_stems"],
                        "dove": payload["dove_stems"]}, sort_keys=True)
    payload["sha256"] = hashlib.sha256(canon.encode()).hexdigest()
    path.write_text(json.dumps(payload, indent=2))
    return payload


def load_frozen(path: Path = FROZEN_PATH) -> dict:
    return json.loads(path.read_text())


def stem_drift(frozen: dict) -> dict:
    """Compare frozen stems to the module's live stems."""
    canon_now = json.dumps({"hawk": list(lexicon.HAWK_STEMS),
                            "dove": list(lexicon.DOVE_STEMS)},
                           sort_keys=True)
    now_hash = hashlib.sha256(canon_now.encode()).hexdigest()
    return {"frozen_sha256": frozen["sha256"], "module_sha256": now_hash,
            "module_matches_frozen": now_hash == frozen["sha256"]}


def score_diff_with_stems(changes, hawk_stems, dove_stems) -> dict:
    """lexicon.score_changes with explicit stems (frozen v1 at release)."""
    added = " ".join(c.get("new", "") for c in changes
                     if c.get("op") in ("insert", "replace"))
    removed = " ".join(c.get("old", "") for c in changes
                       if c.get("op") in ("delete", "replace"))
    hawk_a = lexicon._count_stems(added, hawk_stems)
    hawk_r = lexicon._count_stems(removed, hawk_stems)
    dove_a = lexicon._count_stems(added, dove_stems)
    dove_r = lexicon._count_stems(removed, dove_stems)
    return {"hawk_added": hawk_a, "hawk_removed": hawk_r,
            "dove_added": dove_a, "dove_removed": dove_r,
            "net_hawk": (hawk_a - hawk_r) - (dove_a - dove_r)}


def evaluate_disconfirming(decision: str, net_hawk: int,
                           move_bp: float | None) -> list[str]:
    """Pre-registered disconfirming patterns (protocol, frozen 2026-11-25;
    thresholds below are copied verbatim and must not be retuned)."""
    flags = []
    if move_bp is None:
        return ["outcome_pending: DGS2 move not yet available"]
    if decision == "hike" and net_hawk <= 0 and move_bp > 5:
        flags.append("hike with net_hawk <= 0 while DGS2 rose > 5bp")
    if decision == "hold" and net_hawk >= 3 and move_bp < -5:
        flags.append("hold with net_hawk >= +3 while DGS2 fell > 5bp")
    if decision == "cut" and net_hawk >= 2:
        flags.append("cut with net_hawk >= +2")
    return flags


def release_score(prev_body: str, new_body: str,
                  frozen_path: Path = FROZEN_PATH) -> dict:
    """Pure: diff + frozen-lexicon score + drift report for one release."""
    from .statements import word_diff
    frozen = load_frozen(frozen_path)
    diff = word_diff(prev_body, new_body)
    score = score_diff_with_stems(diff["changes"], frozen["hawk_stems"],
                                  frozen["dove_stems"])
    return {"diff": diff, "score": score, "lexicon_version": "v1",
            "drift": stem_drift(frozen)}


def release_day(prev_date: str, release_date: str,
                output_dir: str = "results") -> dict:
    """MANUAL ONLY: fetch the new statement, score under the frozen
    protocol, and write results/release_<date>.json. DGS2 is attached
    when available (same-day association, not causal); otherwise
    outcome_pending is flagged for the follow-up wake."""
    from .decisions import parse_decision
    from .statements import extract_body, fetch_text, word_diff  # noqa: F401
    bodies = json.loads((Path(output_dir).parent
                         / "results" / "statement_bodies_full.json"
                         ).read_text())
    prev_body = bodies[prev_date]
    html = fetch_text(STATEMENT_URL.format(date=release_date))
    new_body = extract_body(html)
    if new_body is None:
        raise RuntimeError(f"no statement body at {release_date}")
    out = release_score(prev_body, new_body)
    out["decision"] = parse_decision(new_body)
    out["release_date"] = release_date
    out["prev_date"] = prev_date
    out["new_body_saved"] = False
    bodies[release_date] = new_body
    (Path(output_dir).parent / "results"
     / "statement_bodies_full.json").write_text(json.dumps(bodies))
    out["new_body_saved"] = True
    Path(output_dir, f"release_{release_date}.json").write_text(
        json.dumps(out, indent=2))
    return out
