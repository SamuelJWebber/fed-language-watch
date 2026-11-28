"""Non-mutating live identity check for results/decisions_full.json.

Resolves the open audit item "101-row historical builder identity check
UNVERIFIED (live FRED reads timed out)": rebuilds every row from the saved
statement bodies plus a fresh live DGS2 pull via the in-repo builder and
compares against the committed artifact. NEVER writes
results/decisions_full.json. Evidence (raw FRED CSV + verdict JSON) is
saved under results/ so the verdict is re-checkable offline.

Replay the archived pull offline without writing any files:
    PYTHONPATH=. python3 scripts/verify_decisions_identity.py --replay

Fetch a new FRED vintage and save a new receipt:
    PYTHONPATH=. python3 scripts/verify_decisions_identity.py
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from fedwatch.build_decisions import build_rows
from fedwatch.market import FRED_CSV_URL, USER_AGENT, parse_series_csv_full

REPO_ROOT = Path(__file__).resolve().parent.parent
COMMITTED = REPO_ROOT / "results" / "decisions_full.json"
BODIES_PATH = REPO_ROOT / "results" / "statement_bodies_full.json"
RAW_DIR = REPO_ROOT / "results" / "raw" / "fred"
VERDICT_DIR = REPO_ROOT / "results" / "verification"
SAVED_RECEIPT = VERDICT_DIR / "decisions_identity_2026-11-26T1944Z.json"

# Builder basis labels that are wording-only variants of the committed
# vocabulary; the mapped trading day must still agree (checked below).
BASIS_EQUIVALENT = {
    "next_trading_day_after_weekend": "next_trading_day",
    "next_trading_day_after_holiday": "next_trading_day",
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fetch_urllib(url: str, timeout: int = 20) -> str:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _fetch_curl(url: str, timeout: int = 60) -> str:
    """Fallback for hosts where Python's socket layer stalls (broken
    IPv6 route) but curl's happy-eyeballs works."""
    import subprocess
    out = subprocess.run(
        ["curl", "-sS", "--fail", "--max-time", str(timeout),
         "-A", USER_AGENT, url],
        capture_output=True, text=True, timeout=timeout + 10)
    if out.returncode != 0:
        raise RuntimeError(f"curl failed ({out.returncode}): "
                           f"{out.stderr.strip()[:200]}")
    return out.stdout


def fetch_dgs2_csv(start: str, end: str, attempts: int = 4) -> str:
    """Live FRED pull with retries; raises after the last failure."""
    url = f"{FRED_CSV_URL}?id=DGS2&cosd={start}&coed={end}"
    err: Exception | None = None
    for i in range(attempts):
        for fetcher in (_fetch_urllib, _fetch_curl):
            try:
                return fetcher(url)
            except Exception as e:  # noqa: BLE001 - record and retry
                err = e
                print(f"FRED attempt {i + 1} ({fetcher.__name__}) "
                      f"failed: {e}")
        time.sleep(5 * (i + 1))
    raise RuntimeError(f"FRED unreachable after {attempts} attempts: {err}")


def compare(committed: list[dict], rebuilt: list[dict],
            series: dict[str, float]) -> list[dict]:
    mismatches = []
    by_date_c = {r["date"]: r for r in committed}
    by_date_r = {r["date"]: r for r in rebuilt}
    if set(by_date_c) != set(by_date_r):
        mismatches.append({
            "field": "date_set",
            "only_committed": sorted(set(by_date_c) - set(by_date_r)),
            "only_rebuilt": sorted(set(by_date_r) - set(by_date_c)),
        })
        return mismatches
    for date in sorted(by_date_c):
        c, r = by_date_c[date], by_date_r[date]
        for field in ("decision", "target_range", "dgs2_change_bp",
                      "release_type"):
            if c.get(field) != r.get(field):
                mismatches.append({"date": date, "field": field,
                                   "committed": c.get(field),
                                   "rebuilt": r.get(field)})
        cb, rb = c.get("move_basis"), r.get("move_basis")
        if cb != rb:
            expected = BASIS_EQUIVALENT.get(rb)
            if not (expected and isinstance(cb, str)
                    and cb.startswith(expected)):
                mismatches.append({"date": date, "field": "move_basis",
                                   "committed": cb, "rebuilt": rb})
            else:
                # wording-equivalent: the committed label must name the
                # actual next trading day in the live series
                from datetime import date as dt, timedelta
                d0 = dt.fromisoformat(
                    f"{date[:4]}-{date[4:6]}-{date[6:]}")
                t = d0 + timedelta(days=1)
                while t.isoformat() not in series:
                    t += timedelta(days=1)
                if t.isoformat() not in cb:
                    mismatches.append({
                        "date": date, "field": "move_basis_mapped_day",
                        "committed": cb,
                        "expected_next_trading_day": t.isoformat()})
    return mismatches


def replay(receipt_path: Path = SAVED_RECEIPT, root: Path = REPO_ROOT) -> int:
    """Check the archived source bytes and rebuild the historical decision fields."""
    receipt = json.loads(receipt_path.read_bytes())
    for filename, digest in (("committed_file", "committed_sha256"),
                             ("bodies_file", "bodies_sha256"),
                             ("fred_raw_csv", "fred_raw_csv_sha256")):
        if sha256_file(root / receipt[filename]) != receipt[digest]:
            print(f"SHA-256 mismatch: {receipt[filename]}")
            return 1
    rows = json.loads((root / receipt["committed_file"]).read_bytes())["rows"]
    bodies = json.loads((root / receipt["bodies_file"]).read_bytes())
    series, missing = parse_series_csv_full((root / receipt["fred_raw_csv"]).read_text(), "DGS2")
    rebuilt = build_rows(bodies, series, missing)
    errors = compare(rows, rebuilt, series)
    count = receipt["committed_rows"]
    ok = not errors and len(rebuilt) == len(rows) == len({r["date"] for r in rows}) == count
    print(json.dumps({"verdict": "IDENTICAL" if ok else "MISMATCH", "decisions": len(rows),
                      "rebuilt": len(rebuilt), "yield_observations": len(series), "mismatches": errors}))
    return 0 if ok else 1


def main() -> int:
    import sys
    if sys.argv[1:] == ["--replay"]:
        return replay()
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H%MZ")
    committed_bytes = COMMITTED.read_bytes()
    committed = json.loads(committed_bytes)
    bodies = json.loads(BODIES_PATH.read_text())

    argv = sys.argv[1:]
    if argv[:1] == ["--csv"] and len(argv) >= 2:
        # Use a raw FRED pull made outside the script (sandbox network
        # stalls on long urllib reads); the file is copied verbatim into
        # the evidence dir below, so provenance and hash are recorded.
        csv_text = open(argv[1], "r", encoding="utf-8").read()
        print(f"Using local raw FRED pull: {argv[1]}")
    else:
        csv_text = fetch_dgs2_csv("2015-01-20", now.strftime("%Y-%m-%d"))
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = RAW_DIR / f"dgs2_fredgraph_{stamp}.csv"
    raw_path.write_text(csv_text, encoding="utf-8")
    series, missing = parse_series_csv_full(csv_text, "DGS2")

    rebuilt = build_rows(bodies, series, missing)
    mismatches = compare(committed["rows"], rebuilt, series)

    VERDICT_DIR.mkdir(parents=True, exist_ok=True)
    verdict = {
        "check": "decisions_full.json live builder identity check",
        "run_utc": now.isoformat(timespec="seconds"),
        "committed_file": "results/decisions_full.json",
        "committed_sha256": hashlib.sha256(committed_bytes).hexdigest(),
        "committed_rows": len(committed["rows"]),
        "fred_raw_csv": str(raw_path.relative_to(REPO_ROOT)),
        "fred_raw_csv_sha256": sha256_file(raw_path),
        "fred_series_points": len(series),
        "fred_missing_dates": len(missing),
        "bodies_file": "results/statement_bodies_full.json",
        "bodies_sha256": sha256_file(BODIES_PATH),
        "fields_compared_exact": ["decision", "target_range",
                                  "dgs2_change_bp", "release_type"],
        "move_basis_rule": ("exact, or builder next_trading_day_after_* "
                            "label accepted when the committed label names "
                            "the actual next trading day in the live "
                            "series"),
        "mismatches": mismatches,
        "verdict": "IDENTICAL" if not mismatches else "MISMATCH",
        "note": ("Non-mutating: results/decisions_full.json was read, "
                 "never written. Rebuilt rows came from the in-repo "
                 "builder (fedwatch/build_decisions.py) over a fresh live "
                 "DGS2 pull; move values therefore reflect FRED as of "
                 "run_utc, and any FRED revision of historical closes "
                 "would surface as a dgs2_change_bp mismatch."),
    }
    out = VERDICT_DIR / f"decisions_identity_{stamp}.json"
    out.write_text(json.dumps(verdict, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": verdict["verdict"],
                      "rows": len(committed["rows"]),
                      "mismatches": len(mismatches),
                      "verdict_file": str(out.relative_to(REPO_ROOT))},
                     indent=2))
    if mismatches:
        print(json.dumps(mismatches[:10], indent=2))
    return 0 if not mismatches else 1


if __name__ == "__main__":
    raise SystemExit(main())
