"""Release-day operations for the frozen 2026-12-09 protocol: a preflight,
an evidence-saving capture, and attaching the DGS2 outcome later.

Nothing here changes how a statement is scored. Scoring stays in
fedwatch/release.py (release_day / release_score), which uses the frozen v1
sources and stems and refuses to run when they have drifted. This module
only adds what the run needs around that:

preflight       Offline and read-only: the freeze gate passes; the hashed
                files use LF; fedwatch/frozen_v1/ equals commit 7e7eb3c; the
                stored statement bodies reproduce the committed decisions,
                diffs and v1 scores; the frozen extractor still reads the
                saved Fed pages; scoring the previous statement against
                itself gives zero. --live also re-reads the previous
                statement from federalreserve.gov and tries FRED by urllib
                and by curl.
capture         Runs release.release_day once. Saves the raw statement page
                and the raw FRED CSV with SHA-256 hashes and fetch times,
                and will not overwrite an earlier capture.
attach-outcome  FRED posts a day's DGS2 close on a later business day, so a
                capture made on release day ends outcome_pending. This reads
                the saved capture and attaches the DGS2 move with the
                unchanged outcome rule (market.business_day_move) and the
                unchanged pre-registered flags (release.evaluate_disconfirming).
                The statement is not fetched or scored again.

Runbook, from the repo root:
    PYTHONPATH=. python3 -m fedwatch.release_ops preflight --live
    PYTHONPATH=. python3 -m fedwatch.release_ops capture --prev 2026-10-28 --release 2026-12-09
    PYTHONPATH=. python3 -m fedwatch.release_ops attach-outcome --release 2026-12-09

Network calls are MANUAL ONLY. Fetchers are injectable; tests run offline.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Sequence
from urllib.request import Request, urlopen

from . import freeze_manifest, lexicon, market, release
from .frozen_v1 import decisions as frozen_decisions
from .frozen_v1 import statements as frozen_statements

REPO_ROOT = Path(__file__).resolve().parent.parent
RESULTS = REPO_ROOT / "results"
FROZEN_SOURCE_COMMIT = "7e7eb3c"
FROZEN_COPIES = ("lexicon", "statements", "decisions", "surprise")
NO_HISTORY = ("not in local git history (shallow clone or bundle restore); "
              "run `git fetch --depth=1000 origin main`")

Fetch = Callable[[str], "tuple[bytes, dict[str, Any]]"]


# --- fetching and evidence -------------------------------------------------

def _fetch_urllib(url: str, timeout: int = 30) -> bytes:
    req = Request(url, headers={"User-Agent": market.USER_AGENT})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _fetch_curl(url: str, timeout: int = 60) -> bytes:
    proc = subprocess.run(
        ["curl", "-sS", "--fail", "--max-time", str(timeout),
         "-A", market.USER_AGENT, url],
        capture_output=True, timeout=timeout + 10)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip()[:200]
        raise RuntimeError(f"curl exit {proc.returncode}: {err}")
    return proc.stdout


FETCHERS = (("urllib", _fetch_urllib), ("curl", _fetch_curl))


def fetch_bytes(url: str, attempts: int = 3, fetchers=FETCHERS,
                sleep: Callable[[float], None] = time.sleep
                ) -> tuple[bytes, dict[str, Any]]:
    """GET with urllib, then curl, for up to `attempts` rounds.

    Sandboxes have failed both ways: Python's urllib stalled on FRED where
    curl worked (2026-11-26), and curl's connection to FRED broke where
    urllib worked (2026-11-28). Returns the body and a receipt naming the
    method that worked and every error before it."""
    errors: list[str] = []
    for attempt in range(1, attempts + 1):
        for name, fetch in fetchers:
            try:
                body = fetch(url)
            except Exception as exc:  # noqa: BLE001 - recorded, next method
                errors.append(f"attempt {attempt} {name}: {exc!r}"[:300])
                continue
            return body, {"url": url, "method": name, "attempt": attempt,
                          "errors_before_success": errors}
        if attempt < attempts:
            sleep(5 * attempt)
    raise RuntimeError(f"every fetch of {url} failed: " + "; ".join(errors))


def fred_csv_url(series_id: str, start: str, end: str) -> str:
    return f"{market.FRED_CSV_URL}?id={series_id}&cosd={start}&coed={end}"


def parse_fred_csv(text: str, series_id: str
                   ) -> tuple[dict[str, float], set[str]]:
    """market.parse_series_csv_full, whatever the date column is called.

    FRED's fredgraph CSV has headed its date column both "DATE" and
    "observation_date"; market.py reads only the second. Anything that is
    not a CSV with a `series_id` column (an HTML error page served with
    status 200, say) raises instead of reading as an empty series."""
    lines = text.lstrip("﻿").splitlines()
    if not lines or not lines[0].strip():
        raise ValueError("empty FRED response")
    header = [h.strip() for h in next(csv.reader([lines[0]]))]
    if len(header) < 2 or series_id not in header[1:]:
        raise ValueError(f"not a FRED CSV with a {series_id} column: "
                         f"{lines[0][:80]!r}")
    header[0] = "observation_date"
    normalized = "\n".join([",".join(header), *lines[1:]]) + "\n"
    return market.parse_series_csv_full(normalized, series_id)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H%M%SZ")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _display(path: Path) -> str:
    path = Path(path).resolve()
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def _write_json(path: Path, obj: Any) -> None:
    """LF bytes on every platform (Path.write_text emits CRLF on Windows)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(obj, indent=2) + "\n").encode("utf-8"))


def save_evidence(data: bytes, path: Path) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"saved_to": _display(path), "sha256": _sha256(data),
            "bytes": len(data)}


def _file_source(path: str | Path) -> tuple[bytes, dict[str, Any]]:
    data = Path(path).read_bytes()
    return data, {"source": "local file (--dgs2-csv)",
                  "path": _display(Path(path)), "sha256": _sha256(data),
                  "bytes": len(data)}


def _git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", *args], cwd=REPO_ROOT,
                              capture_output=True, text=True,
                              check=True).stdout.strip()
    except (subprocess.CalledProcessError, OSError):
        return None


def _git_dirty() -> bool | None:
    status = _git("status", "--porcelain")
    return None if status is None else bool(status)


# --- preflight checks: each returns (ok, detail); ok None = unverifiable ----

def check_freeze_gate():
    res = freeze_manifest.check_manifest()
    return res["matches"], {
        "blocking_drift": res.get("drift", {}),
        "nonfatal_driver_drift": sorted(res.get("nonfatal_driver_drift", {})),
        "manifest_created_utc": res.get("manifest_created_utc")}


def check_line_endings(root: Path = REPO_ROOT):
    files = [*freeze_manifest.SOURCE_FILES, "lexicon_v1_frozen.json",
             "freeze_manifest_v1_hardening.json"]
    crlf = [f for f in files if b"\r\n" in (Path(root) / f).read_bytes()]
    if crlf:
        return False, {"crlf_files": crlf,
                       "why": "the freeze gate hashes bytes; a CRLF checkout "
                              "(Git for Windows default) fails it",
                       "fix": "clone again at or after the .gitattributes "
                              "commit, or clone with -c core.autocrlf=false"}
    return True, f"{len(files)} hashed files use LF"


def check_frozen_stems():
    frozen = release.load_frozen()
    canon = json.dumps({"hawk": frozen["hawk_stems"],
                        "dove": frozen["dove_stems"]}, sort_keys=True)
    recomputed = hashlib.sha256(canon.encode()).hexdigest()
    manifest = json.loads(freeze_manifest.MANIFEST_PATH.read_text())
    recorded = manifest["original_freeze"]["serialized_sha256"]
    return recomputed == frozen["sha256"] == recorded, {
        "recomputed": recomputed, "in_stems_file": frozen["sha256"],
        "in_manifest": recorded}


def check_freeze_commits():
    manifest = json.loads(freeze_manifest.MANIFEST_PATH.read_text())
    recorded = {c["commit"]: c["committed"]
                for c in manifest["original_freeze"]["protocol_commits"]}
    try:
        actual = {c: freeze_manifest.commit_time(c)
                  for c in freeze_manifest.FREEZE_COMMITS}
    except (subprocess.CalledProcessError, OSError):
        return None, "freeze commits " + NO_HISTORY
    return actual == recorded, {"in_manifest": recorded, "in_git": actual}


def check_frozen_copies():
    detail = {}
    for name in FROZEN_COPIES:
        try:
            at_commit = subprocess.run(
                ["git", "show", f"{FROZEN_SOURCE_COMMIT}:fedwatch/{name}.py"],
                cwd=REPO_ROOT, capture_output=True, check=True).stdout
        except (subprocess.CalledProcessError, OSError):
            return None, f"commit {FROZEN_SOURCE_COMMIT} " + NO_HISTORY
        copy = (REPO_ROOT / "fedwatch" / "frozen_v1" / f"{name}.py").read_bytes()
        detail[f"frozen_v1/{name}.py"] = ("identical" if copy == at_commit
                                          else "DIFFERS")
    return all(v == "identical" for v in detail.values()), detail


def check_prev_statement(bodies, decision_rows, prev_key):
    if prev_key not in bodies:
        return False, f"{prev_key} is not in the statement bodies store"
    parsed = frozen_decisions.parse_decision(bodies[prev_key])["decision"]
    stored = {r["date"]: r["decision"] for r in decision_rows}.get(prev_key)
    return parsed in ("hold", "hike", "cut") and parsed == stored, {
        "parsed_decision": parsed, "decisions_full_json": stored,
        "chars": len(bodies[prev_key])}


def check_saved_pages(bodies, pages_dir: Path):
    """The frozen extractor, run on pages saved from the Fed site, must
    give back exactly the bodies stored for those dates."""
    pages = sorted(Path(pages_dir).glob("monetary*a.html"))
    if not pages:
        return False, f"no saved pages in {_display(pages_dir)}"
    detail = {}
    for page in pages:
        key = page.name[len("monetary"):len("monetary") + 8]
        html = page.read_bytes().decode("utf-8", errors="replace")
        same = frozen_statements.extract_body(html) == bodies.get(key)
        detail[key] = "matches stored body" if same else "DIFFERS"
    return all(v == "matches stored body" for v in detail.values()), detail


def check_decisions(bodies, decision_rows):
    """The frozen decision parser reproduces every stored decision row."""
    mismatches = []
    for row in decision_rows:
        body = bodies.get(row["date"])
        if body is None:
            mismatches.append({"date": row["date"], "problem": "no body"})
            continue
        parsed = frozen_decisions.parse_decision(body)
        expected_type = frozen_statements.NON_SCHEDULED.get(
            row["date"], "scheduled_statement")
        got = (parsed["decision"], parsed.get("target_range_text"),
               expected_type)
        want = (row["decision"], row.get("target_range"),
                row.get("release_type"))
        if got != want:
            mismatches.append({"date": row["date"], "parsed": got,
                               "stored": want})
    without_row = sorted(set(bodies) - {r["date"] for r in decision_rows})
    return not mismatches, {"rows": len(decision_rows),
                            "mismatches": mismatches[:5],
                            "bodies_without_a_row": without_row}


def check_diff_chain(bodies, diffs):
    """Every stored consecutive-statement diff is reproduced by the frozen
    word_diff, and the chain links consecutive scheduled statements."""
    scheduled = sorted(d for d in bodies
                       if d not in frozen_statements.NON_SCHEDULED)
    expected_pairs = list(zip(scheduled, scheduled[1:]))[:len(diffs)]
    stored_pairs = [(d["from"], d["to"]) for d in diffs]
    bad = [d["to"] for d in diffs
           if d["from"] not in bodies or d["to"] not in bodies
           or {"from": d["from"], "to": d["to"],
               **frozen_statements.word_diff(bodies[d["from"]],
                                             bodies[d["to"]])} != d]
    ok = not bad and stored_pairs == expected_pairs
    return ok, {"pairs": len(diffs), "diff_mismatches": bad[:5],
                "chain_is_consecutive": stored_pairs == expected_pairs}


def check_stored_scores(diffs, decision_rows, analysis):
    """The December scoring function (frozen stems file + frozen matcher)
    reproduces every stored v1 score, and lexicon_analysis.json reproduces
    from the stored diffs and decisions."""
    frozen = release.load_frozen()
    rows = {r["date"]: r for r in analysis["rows"]}
    mismatches = []
    for pair in diffs:
        row = rows.get(pair["to"])
        if row is None:
            continue
        score = release.score_diff_with_stems(
            pair.get("changes", []), frozen["hawk_stems"], frozen["dove_stems"])
        if any(row.get(k) != v for k, v in score.items()):
            mismatches.append(pair["to"])
    same = lexicon.analyze(diffs, decision_rows) == analysis
    return not mismatches and same, {
        "rows_scored": len(rows), "frozen_score_mismatches": mismatches[:5],
        "lexicon_analysis_json_reproduces": same}


def check_dry_run(bodies, prev_key):
    """Score the previous statement against itself through release_score,
    gate included. Anything but zero means the scoring path is broken."""
    out = release.release_score(bodies[prev_key], bodies[prev_key])
    ok = (out["score"]["net_hawk"] == 0 and out["diff"]["similarity"] == 1.0
          and out["source_integrity"]["matches"])
    return ok, {"net_hawk": out["score"]["net_hawk"],
                "similarity": out["diff"]["similarity"],
                "live_stems_match_frozen": out["drift"]["module_matches_frozen"],
                "nonfatal_driver_drift": sorted(
                    out["source_integrity"].get("nonfatal_driver_drift", {}))}


def check_no_capture(results_dir: Path, rel_key: str):
    target = Path(results_dir) / f"release_{rel_key}.json"
    if target.exists():
        return False, f"{_display(target)} exists: capture will not replace it"
    return True, "no earlier capture"


def check_live_prev_page(bodies, prev_key, fetch: Fetch):
    url = release.STATEMENT_URL.format(date=prev_key)
    data, receipt = fetch(url)
    body = frozen_statements.extract_body(data.decode("utf-8", "replace"))
    same = body is not None and body == bodies.get(prev_key)
    return same, {"url": url, "method": receipt.get("method"),
                  "sha256": _sha256(data),
                  "extracted_body_equals_store": same}


def check_live_fred(method: str, fetcher, today: date | None = None):
    today = today or date.today()
    url = fred_csv_url("DGS2", (today - timedelta(days=21)).isoformat(),
                       today.isoformat())
    data, _ = fetch_bytes(url, attempts=1, fetchers=((method, fetcher),))
    values, _ = parse_fred_csv(data.decode("utf-8", "replace"), "DGS2")
    if not values:
        return False, "FRED answered with no DGS2 observations"
    return True, {"latest_observation": max(values),
                  "observations": len(values)}


def _run_check(name: str, required: bool, fn) -> dict[str, Any]:
    try:
        ok, detail = fn()
    except Exception as exc:  # noqa: BLE001 - a crashed check is a failure
        ok, detail = False, f"check raised {exc!r}"[:400]
    return {"check": name, "ok": ok, "required": required, "detail": detail}


def preflight(prev_date: str = "2026-10-28", release_date: str = "2026-12-09",
              live: bool = False, results_dir: Path | str = RESULTS,
              fetch: Fetch = fetch_bytes, fred_fetchers=FETCHERS
              ) -> dict[str, Any]:
    """Run every check; report, never write. `ok` is False when a required
    check failed; checks that cannot run here (no git history) are listed
    under `unverified`."""
    prev_key = release._norm_date(prev_date)
    rel_key = release._norm_date(release_date)
    results_dir = Path(results_dir)

    def load(name):
        return json.loads((results_dir / name).read_text(encoding="utf-8"))

    bodies = load("statement_bodies_full.json")
    decision_rows = load("decisions_full.json")["rows"]
    diffs = load("statement_diffs_full.json")
    analysis = load("lexicon_analysis.json")
    checks = [
        _run_check("freeze_gate", True, check_freeze_gate),
        _run_check("hashed_files_use_lf", True, check_line_endings),
        _run_check("frozen_stems_hash", True, check_frozen_stems),
        _run_check("freeze_commit_times", True, check_freeze_commits),
        _run_check("frozen_v1_equals_7e7eb3c", True, check_frozen_copies),
        _run_check("prev_statement_stored", True,
                   lambda: check_prev_statement(bodies, decision_rows,
                                                prev_key)),
        _run_check("extractor_reads_saved_pages", True,
                   lambda: check_saved_pages(bodies,
                                             results_dir / "page_evidence")),
        _run_check("decisions_reproduce", True,
                   lambda: check_decisions(bodies, decision_rows)),
        _run_check("diff_chain_reproduces", True,
                   lambda: check_diff_chain(bodies, diffs)),
        _run_check("stored_scores_reproduce", True,
                   lambda: check_stored_scores(diffs, decision_rows, analysis)),
        _run_check("dry_run_score_is_zero", True,
                   lambda: check_dry_run(bodies, prev_key)),
        _run_check("no_earlier_capture", False,
                   lambda: check_no_capture(results_dir, rel_key)),
    ]
    if live:
        checks.append(_run_check(
            "live_prev_statement_matches_store", True,
            lambda: check_live_prev_page(bodies, prev_key, fetch)))
        fred = [_run_check(f"live_fred_{name}", False,
                           lambda name=name, f=f: check_live_fred(name, f))
                for name, f in fred_fetchers]
        checks.extend(fred)
        checks.append({"check": "live_fred_reachable", "required": True,
                       "ok": any(c["ok"] for c in fred),
                       "detail": "at least one of " + ", ".join(
                           c["check"] for c in fred) + " worked"})
    failed = [c["check"] for c in checks if c["required"] and c["ok"] is False]
    return {"kind": "release preflight (read-only)",
            "run_utc": _iso(_utc_now()), "prev_date": prev_key,
            "release_date": rel_key, "live": live,
            "git_head": _git("rev-parse", "HEAD"),
            "python": sys.version.split()[0], "ok": not failed,
            "failed": failed,
            "unverified": [c["check"] for c in checks if c["ok"] is None],
            "checks": checks}


# --- capture and attach-outcome ----------------------------------------------

def capture(prev_date: str, release_date: str,
            output_dir: Path | str | None = None,
            bodies_path: Path | str | None = None,
            dgs2_csv: Path | str | None = None, fetch: Fetch = fetch_bytes,
            clock: Callable[[], datetime] = _utc_now,
            overwrite: bool = False) -> dict[str, Any]:
    """MANUAL ONLY: score the release once through release.release_day,
    keeping the raw inputs. Writes, under output_dir (default results/):
    release_<date>.json (release_day's own output, unchanged),
    raw/fed/monetary<date>a_<stamp>.htm, raw/fred/dgs2_fredgraph_<stamp>.csv
    and release_<date>_capture.json (hashes, fetch methods and times,
    git commit, Python version)."""
    out_dir = Path(output_dir) if output_dir else RESULTS
    prev_key = release._norm_date(prev_date)
    rel_key = release._norm_date(release_date)
    scored = out_dir / f"release_{rel_key}.json"
    if scored.exists() and not overwrite:
        raise FileExistsError(
            f"{_display(scored)} exists. The first capture is the scored "
            "record: attach the DGS2 move with attach-outcome, or pass "
            "--overwrite to replace the capture on purpose.")
    started = clock()
    stamp = _stamp(started)
    git_head, git_dirty = _git("rev-parse", "HEAD"), _git_dirty()
    evidence: dict[str, Any] = {"statement_page": None, "dgs2": None}

    def fetch_statement(url: str) -> str:
        data, receipt = fetch(url)
        evidence["statement_page"] = {
            **receipt, "fetched_utc": _iso(clock()),
            **save_evidence(data, out_dir / "raw" / "fed"
                            / f"monetary{rel_key}a_{stamp}.htm")}
        # same decoding as statements.fetch_text, so extraction is unchanged
        return data.decode("utf-8", errors="replace")

    def fetch_market(series_id: str, start: str, end: str):
        try:
            if dgs2_csv:
                data, source = _file_source(dgs2_csv)
            else:
                data, receipt = fetch(fred_csv_url(series_id, start, end))
                source = {**receipt, "fetched_utc": _iso(clock()),
                          **save_evidence(
                              data, out_dir / "raw" / "fred"
                              / f"{series_id.lower()}_fredgraph_{stamp}.csv")}
            evidence["dgs2"] = source
            return parse_fred_csv(data.decode("utf-8", errors="replace"),
                                  series_id)
        except Exception as exc:
            evidence["dgs2"] = {**(evidence["dgs2"] or {}),
                                "error": repr(exc)[:300]}
            raise  # release_day records outcome_pending with the error

    receipt_path = out_dir / f"release_{rel_key}_capture.json"
    try:
        out = release.release_day(prev_key, rel_key, output_dir=out_dir,
                                  fetch_statement=fetch_statement,
                                  fetch_market=fetch_market,
                                  bodies_path=bodies_path)
    except Exception as exc:
        # e.g. the freeze gate refused, or no decision could be parsed:
        # keep what was fetched, then fail loudly
        _write_json(receipt_path, {
            "kind": "release capture receipt: FAILED",
            "release_date": rel_key, "prev_date": prev_key,
            "started_utc": _iso(started), "failed_utc": _iso(clock()),
            "error": repr(exc)[:500],
            "statement_page": evidence["statement_page"],
            "dgs2": evidence["dgs2"], "git_head": git_head,
            "python": sys.version.split()[0]})
        raise
    pending = out["dgs2_outcome"].get("move_bp") is None
    integrity = out["source_integrity"]
    receipt = {
        "kind": "release capture receipt",
        "release_date": rel_key, "prev_date": prev_key,
        "started_utc": _iso(started), "finished_utc": _iso(clock()),
        "scored_capture": {"path": _display(scored),
                           "sha256": _sha256(scored.read_bytes())},
        "decision": out["decision"], "net_hawk": out["score"]["net_hawk"],
        "dgs2_status": out["dgs2_outcome"]["status"],
        "disconfirming_flags": out["disconfirming_flags"],
        "statement_page": evidence["statement_page"],
        "dgs2": evidence["dgs2"],
        "freeze_gate": {"matches": integrity["matches"],
                        "nonfatal_driver_drift": sorted(
                            integrity.get("nonfatal_driver_drift", {}))},
        "live_stems_match_frozen": out["drift"]["module_matches_frozen"],
        "git_head": git_head, "git_dirty_before_capture": git_dirty,
        "python": sys.version.split()[0],
        "next_step": ("attach-outcome once FRED has the release-day close"
                      if pending else "none: the capture has the outcome"),
    }
    _write_json(receipt_path, receipt)
    return receipt


def attach_outcome(release_date: str, output_dir: Path | str | None = None,
                   capture_path: Path | str | None = None,
                   dgs2_csv: Path | str | None = None,
                   fetch: Fetch = fetch_bytes,
                   clock: Callable[[], datetime] = _utc_now,
                   analysis_path: Path | str | None = None,
                   overwrite: bool = False) -> dict[str, Any]:
    """Attach the DGS2 outcome to a saved capture without touching it.

    Reads decision and net_hawk from release_<date>.json and never fetches
    or scores the statement again. Writes release_<date>_outcome.json
    (bound to the capture by its SHA-256) and, once the move is known,
    new_point_<date>.json for scripts/render_lexicon_scatter.py
    --new-point. An outcome already attached is not replaced unless
    overwrite is set; a pending one is."""
    out_dir = Path(output_dir) if output_dir else RESULTS
    rel_key = release._norm_date(release_date)
    capture_path = (Path(capture_path) if capture_path
                    else out_dir / f"release_{rel_key}.json")
    raw = capture_path.read_bytes()
    record = json.loads(raw)
    decision = record.get("decision")
    net_hawk = (record.get("score") or {}).get("net_hawk")
    if (record.get("release_date") != rel_key
            or decision not in ("hold", "hike", "cut")
            or not isinstance(net_hawk, int) or isinstance(net_hawk, bool)):
        raise ValueError(f"{_display(capture_path)} is not a scored capture "
                         f"for {rel_key}")
    out_path = out_dir / f"release_{rel_key}_outcome.json"
    if out_path.exists() and not overwrite:
        earlier = json.loads(out_path.read_text(encoding="utf-8"))
        if (earlier.get("dgs2_outcome") or {}).get("move_bp") is not None:
            raise FileExistsError(
                f"{_display(out_path)} already holds an attached outcome; "
                "pass --overwrite to replace it on purpose")
    day = date.fromisoformat(release._dashed(rel_key))
    if dgs2_csv:
        data, source = _file_source(dgs2_csv)
    else:
        url = fred_csv_url("DGS2", (day - timedelta(days=10)).isoformat(),
                           (day + timedelta(days=10)).isoformat())
        data, receipt = fetch(url)
        source = {**receipt, "fetched_utc": _iso(clock()),
                  **save_evidence(data, out_dir / "raw" / "fred"
                                  / f"dgs2_fredgraph_{_stamp(clock())}.csv")}
    series, missing = parse_fred_csv(data.decode("utf-8", errors="replace"),
                                     "DGS2")
    move = market.business_day_move(series, missing, day.isoformat())
    result: dict[str, Any] = {
        "kind": "release outcome, attached after the scored capture",
        "release_date": rel_key, "decision": decision, "net_hawk": net_hawk,
        "scored_capture": {"path": _display(capture_path),
                           "sha256": _sha256(raw)},
        "dgs2_outcome": move,
        "disconfirming_flags": release.evaluate_disconfirming(
            decision, net_hawk, move.get("move_bp")),
        "dgs2_source": source,
        "attached_utc": _iso(clock()),
        "method": ("decision and net_hawk are read from the scored capture; "
                   "the statement is not fetched or scored again. Outcome "
                   "rule: fedwatch/market.py business_day_move. Flags: "
                   "fedwatch/release.py evaluate_disconfirming. Both "
                   "unchanged."),
        "caveat": ("daily close-to-close association on the release day, "
                   "not an intraday event study and not the statement's "
                   "causal market reaction"),
    }
    captured = (record.get("dgs2_outcome") or {}).get("move_bp")
    if captured is not None:
        result["capture_had_outcome"] = {
            "move_bp": captured, "agrees": captured == move.get("move_bp")}
    if move.get("move_bp") is not None:
        new_point = {"date": rel_key, "decision": decision,
                     "net_hawk": net_hawk, "dgs2_change_bp": move["move_bp"]}
        apath = Path(analysis_path) if analysis_path else RESULTS / "lexicon_analysis.json"
        if apath.exists():
            result["post_freeze_group_update"] = lexicon.groups_with_new_point(
                json.loads(apath.read_text(encoding="utf-8")), new_point)
        result["new_point"] = new_point
        _write_json(out_dir / f"new_point_{rel_key}.json", new_point)
    _write_json(out_path, result)
    return result


# --- CLI ------------------------------------------------------------------------

def _print(obj: Any) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=True))


def _preflight_lines(report: dict[str, Any]) -> list[str]:
    lines = []
    for c in report["checks"]:
        mark = {True: "PASS", False: "FAIL", None: "UNVERIFIED"}[c["ok"]]
        if c["ok"] is False and not c["required"]:
            mark = "NOTE"
        lines.append(f"{mark:<10} {c['check']}")
        if c["ok"] is not True:
            lines.append(f"           {json.dumps(c['detail'], ensure_ascii=True)[:300]}")
    verdict = "READY" if report["ok"] else "NOT READY: " + ", ".join(report["failed"])
    lines.append(f"{verdict} (git {str(report['git_head'])[:7]}, "
                 f"python {report['python']}, live={report['live']})")
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m fedwatch.release_ops",
        description="Preflight, capture and attach-outcome for the frozen "
                    "2026-12-09 protocol. Scoring itself is release.py's.")
    sub = parser.add_subparsers(dest="command", required=True)
    pre = sub.add_parser("preflight", help="read-only readiness checks")
    pre.add_argument("--prev", default="2026-10-28")
    pre.add_argument("--release", default="2026-12-09")
    pre.add_argument("--live", action="store_true",
                     help="also read the Fed site and FRED (network)")
    pre.add_argument("--strict", action="store_true",
                     help="fail when a check cannot run here (no git history)")
    pre.add_argument("--json", action="store_true", help="full JSON report")
    cap = sub.add_parser("capture", help="score the release once, keep raw inputs")
    cap.add_argument("--prev", required=True)
    cap.add_argument("--release", required=True)
    cap.add_argument("--dgs2-csv", help="use this FRED CSV instead of fetching")
    cap.add_argument("--output-dir")
    cap.add_argument("--overwrite", action="store_true")
    att = sub.add_parser("attach-outcome",
                         help="attach the DGS2 move to a saved capture")
    att.add_argument("--release", required=True)
    att.add_argument("--dgs2-csv", help="use this FRED CSV instead of fetching")
    att.add_argument("--output-dir")
    att.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "preflight":
        report = preflight(args.prev, args.release, live=args.live)
        if args.json:
            _print(report)
        else:
            print("\n".join(_preflight_lines(report)))
        if not report["ok"] or (args.strict and report["unverified"]):
            return 1
        return 0
    if args.command == "capture":
        receipt = capture(args.prev, args.release, output_dir=args.output_dir,
                          dgs2_csv=args.dgs2_csv, overwrite=args.overwrite)
        _print({k: receipt[k] for k in (
            "release_date", "decision", "net_hawk", "dgs2_status",
            "disconfirming_flags", "freeze_gate", "next_step")})
        return 0
    result = attach_outcome(args.release, output_dir=args.output_dir,
                            dgs2_csv=args.dgs2_csv, overwrite=args.overwrite)
    _print({k: result.get(k) for k in (
        "release_date", "decision", "net_hawk", "dgs2_outcome",
        "disconfirming_flags", "post_freeze_group_update")})
    return 0 if result["dgs2_outcome"].get("move_bp") is not None else 2


if __name__ == "__main__":
    raise SystemExit(main())
