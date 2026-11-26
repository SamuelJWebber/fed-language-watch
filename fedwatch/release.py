"""Release-day driver for the frozen 2026-12-09 prospective protocol.

docs/prospective-protocol-2026-12-09.md locks the lexicon and scoring for
the December statement. This module makes execution mechanical AND
enforces the freeze: it scores with the stems dumped into
lexicon_v1_frozen.json (serialized 2026-11-26 from the 2026-11-25
protocol, before the statement exists), and it reports drift if the module's live stems no longer match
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
from .frozen_v1 import lexicon as frozen_lexicon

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
    hawk_a = frozen_lexicon._count_stems(added, hawk_stems)
    hawk_r = frozen_lexicon._count_stems(removed, hawk_stems)
    dove_a = frozen_lexicon._count_stems(added, dove_stems)
    dove_r = frozen_lexicon._count_stems(removed, dove_stems)
    return {"hawk_added": hawk_a, "hawk_removed": hawk_r,
            "dove_added": dove_a, "dove_removed": dove_r,
            "net_hawk": (hawk_a - hawk_r) - (dove_a - dove_r)}


def evaluate_disconfirming(decision: str, net_hawk: int,
                           move_bp: float | None) -> list[str]:
    """Pre-registered disconfirming patterns (protocol, frozen 2026-11-25;
    thresholds below are copied verbatim and must not be retuned)."""
    flags = []
    if decision not in ("hold", "hike", "cut"):
        raise ValueError("unknown decision")
    if decision == "cut" and net_hawk >= 2:
        flags.append("cut with net_hawk >= +2")
    if move_bp is None:
        return flags + ["outcome_pending: DGS2 move not yet available"]
    if decision == "hike" and net_hawk <= 0 and move_bp > 5:
        flags.append("hike with net_hawk <= 0 while DGS2 rose > 5bp")
    if decision == "hold" and net_hawk >= 3 and move_bp < -5:
        flags.append("hold with net_hawk >= +3 while DGS2 fell > 5bp")
    return flags


def release_score(prev_body: str, new_body: str,
                  frozen_path: Path = FROZEN_PATH) -> dict:
    """Pure: diff + frozen-lexicon score + drift report for one release."""
    from .frozen_v1.statements import word_diff
    from .freeze_manifest import check_manifest
    integrity = check_manifest()
    if not integrity["matches"]:
        raise RuntimeError("freeze source integrity check failed; inspect source drift")
    frozen = load_frozen(frozen_path)
    diff = word_diff(prev_body, new_body)
    score = score_diff_with_stems(diff["changes"], frozen["hawk_stems"],
                                  frozen["dove_stems"])
    return {"diff": diff, "score": score, "lexicon_version": "v1",
            "drift": stem_drift(frozen), "source_integrity": integrity}


def _norm_date(d: str) -> str:
    """Accept '2026-12-09' or '20261209'; internal keys are undashed."""
    raw = d.replace("-", "")
    datetime.strptime(raw, "%Y%m%d")
    if len(raw) != 8:
        raise ValueError("date must be YYYY-MM-DD or YYYYMMDD")
    return raw


def _dashed(d: str) -> str:
    d = _norm_date(d)
    return f"{d[:4]}-{d[4:6]}-{d[6:]}"


REPO_ROOT = Path(__file__).resolve().parent.parent
BODIES_PATH = REPO_ROOT / "results" / "statement_bodies_full.json"


def release_day(prev_date: str, release_date: str,
                output_dir: str | Path | None = None,
                fetch_statement=None,
                fetch_market=None,
                bodies_path: str | Path | None = None,
                persist_bodies: bool = False) -> dict:
    """MANUAL ONLY: fetch the new statement, score under the frozen
    protocol, attach the DGS2 outcome (or outcome_pending), evaluate the
    pre-registered disconfirming patterns, and write
    results/release_<date>.json.

    Dates accept dashed or undashed form. The statement bodies store and
    the results directory resolve from the repo root (this file's
    location), never from the caller's cwd. fetch_statement/fetch_market
    are injectable for offline tests."""
    from .frozen_v1.decisions import parse_decision
    from .market import business_day_move, fetch_series_full
    from .frozen_v1.statements import extract_body
    from .statements import fetch_text

    fetch_statement = fetch_statement or fetch_text
    fetch_market = fetch_market or fetch_series_full
    out_dir = Path(output_dir) if output_dir else REPO_ROOT / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    prev_key, rel_key = _norm_date(prev_date), _norm_date(release_date)
    source_bodies_path = Path(bodies_path) if bodies_path else BODIES_PATH
    bodies = json.loads(source_bodies_path.read_text())
    if prev_key not in bodies:
        raise KeyError(f"prev statement {prev_key} not in bodies store")
    prev_body = bodies[prev_key]

    html = fetch_statement(STATEMENT_URL.format(date=rel_key))
    new_body = extract_body(html)
    if new_body is None:
        raise RuntimeError(f"no statement body at {rel_key}")

    out = release_score(prev_body, new_body)
    decision_info = parse_decision(new_body)  # dict, not a bare string
    decision = decision_info.get("decision")
    if decision not in ("hike", "hold", "cut"):
        raise RuntimeError(
            f"could not parse the rate decision from the {rel_key} "
            "statement - read it manually before scoring")
    out["decision"] = decision
    out["decision_detail"] = decision_info
    out["release_date"] = rel_key
    out["prev_date"] = prev_key

    # DGS2 outcome: same-day close-to-close move (association, not
    # causal). outcome_pending when the observation is not yet
    # published; holidays/weekends map forward WITH a label.
    try:
        series, holidays = fetch_market(
            "DGS2", _dashed(prev_key), _dashed(rel_key))
        move = business_day_move(series, holidays, _dashed(rel_key))
    except Exception as exc:  # network down etc - never blocks scoring
        move = {"status": "outcome_pending", "move_bp": None,
                "note": f"market fetch failed: {exc!r}"}
    out["dgs2_outcome"] = move
    out["disconfirming_flags"] = evaluate_disconfirming(
        decision, out["score"]["net_hawk"], move.get("move_bp"))

    if move.get("move_bp") is not None:
        analysis_path = source_bodies_path.parent / "lexicon_analysis.json"
        if analysis_path.exists():
            out["post_freeze_group_update"] = lexicon.groups_with_new_point(
                json.loads(analysis_path.read_text()),
                {"date": rel_key, "decision": decision,
                 "dgs2_change_bp": move["move_bp"],
                 "net_hawk": out["score"]["net_hawk"]})
    bodies[rel_key] = new_body
    body_destination = source_bodies_path if persist_bodies else out_dir / "release_statement_bodies.json"
    if not persist_bodies and body_destination.resolve() == source_bodies_path.resolve():
        raise ValueError("isolated output must not overwrite the input bodies store")
    body_destination.write_text(json.dumps(bodies))
    out["new_body_saved"] = True
    out["bodies_saved_to"] = str(body_destination)
    out["input_bodies_modified"] = bool(persist_bodies)
    (out_dir / f"release_{rel_key}.json").write_text(
        json.dumps(out, indent=2))
    return out


def main(argv=None) -> int:
    """CLI: PYTHONPATH=. python -m fedwatch.release --prev 2026-10-28
    --release 2026-12-09   (MANUAL ONLY - live network)"""
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prev", required=True,
                        help="previous statement date (YYYY-MM-DD or YYYYMMDD)")
    parser.add_argument("--release", required=True,
                        help="release date (YYYY-MM-DD or YYYYMMDD)")
    args = parser.parse_args(argv)
    out = release_day(args.prev, args.release)
    print(json.dumps({"release": out["release_date"],
                      "decision": out["decision"],
                      "net_hawk": out["score"]["net_hawk"],
                      "dgs2_outcome": out["dgs2_outcome"],
                      "disconfirming_flags": out["disconfirming_flags"],
                      "drift": out["drift"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
