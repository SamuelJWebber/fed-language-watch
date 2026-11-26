"""FOMC statement fetching, body extraction and consecutive-statement diffs.

Sources (all public, no key):
- Statement URLs discovered on federalreserve.gov/monetarypolicy/fomccalendars.htm
- Statement bodies at federalreserve.gov/newsevents/pressreleases/monetaryYYYYMMDDa.htm
- Market reaction series: fred.stlouisfed.org/graph/fredgraph.csv?id=DGS2 (2y yield)

Network access is MANUAL ONLY (CLI); tests run offline on HTML fixtures.
"""

from __future__ import annotations

import argparse
import difflib
import html.parser
import json
import re
from pathlib import Path
from typing import Any, Sequence
from urllib.request import Request, urlopen

CALENDAR_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
HISTORICAL_YEAR_URL = "https://www.federalreserve.gov/monetarypolicy/fomchistorical{}.htm"
STATEMENT_URL = "https://www.federalreserve.gov/newsevents/pressreleases/monetary{}a.htm"
USER_AGENT = "fed-language-watch/0.1.0 (personal research)"

# Statement-body anchors, newest-era and 2012-2018-era openings.
START_ANCHORS = (
    "The Committee decided to",
    "Recent indicators",
    "Available indicators",
    "Indicators of economic activity",
    "Economic activity",
    "Information received since the Federal Open Market Committee",
    "The Federal Reserve is committed to using its full range of tools",
    "Although overall economic activity",
    "Overall economic activity appears to have picked up",
    "Although swings in net exports",
    # unscheduled releases (emergency actions and non-rate announcements)
    "The fundamentals of the U.S. economy remain strong",
    "The coronavirus outbreak has harmed communities",
    "The Federal Reserve is committed to use its full range",
    "Consistent with its January 2019",
    "Following an extensive review",
    "The Federal Reserve on Tuesday announced the establishment",
    "The Federal Open Market Committee (FOMC) on Friday announced",
)

# Releases that are not scheduled-meeting statements. They are INCLUDED in
# decision/move analysis (an emergency cut is still a rate action) but
# excluded from the consecutive-statement language diff chain, which compares
# scheduled statements only; mixing formats would distort language metrics.
NON_SCHEDULED = {
    "20191011": "non_rate_announcement (balance-sheet operations notice)",
    "20200303": "emergency_rate_action (inter-meeting 50bp cut)",
    "20200315": "emergency_rate_action (cut to 0-0.25% plus QE)",
    "20200323": "emergency_policy_action (QE expansion, no rate decision)",
    "20200331": "emergency_policy_action (FIMA repo facility, no rate decision)",
    "20200827": "framework_revision (Longer-Run Goals statement)",
    "20250822": "framework_revision (Longer-Run Goals statement)",
}
# Newest pages close with a media-inquiries line; older pages have none, so
# the site's "Last Update:" footer terminates the body there.
END_ANCHORS = ("For media inquiries", "Last Update:")


class _TextExtractor(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def extract_body(html_text: str) -> str | None:
    """Pull the statement body (decision through dissents) from a press-release page."""
    parser = _TextExtractor()
    parser.feed(html_text)
    text = " ".join(" ".join(parser.parts).split())
    starts = [text.find(a) for a in START_ANCHORS]
    starts = [s for s in starts if s >= 0]
    if not starts:
        return None
    i = min(starts)
    ends = [text.find(a, i) for a in END_ANCHORS]
    ends = [e for e in ends if e > i]
    if not ends:
        return None
    return text[i:min(ends)].strip()


def discover_statement_dates(calendar_html: str) -> list[str]:
    """YYYYMMDD dates of statements linked from the FOMC calendars page."""
    return sorted(set(re.findall(r"monetary(\d{8})a\.htm", calendar_html)))


def discover_all_dates(start_year: int = 2015) -> list[str]:
    """MANUAL ONLY: statement dates from per-year historical pages plus the
    current calendars page. fomchistoricalYYYY.htm covers 2015-2020 era;
    fomccalendars.htm covers 2021 onward."""
    dates: set[str] = set(discover_statement_dates(fetch_text(CALENDAR_URL)))
    current_year = max(int(d[:4]) for d in dates)
    for year in range(start_year, current_year + 1):
        try:
            dates.update(discover_statement_dates(fetch_text(HISTORICAL_YEAR_URL.format(year))))
        except Exception:
            continue  # year folded into the main calendars page
    return sorted(dates)


def word_diff(old: str, new: str) -> dict[str, Any]:
    """Word-level diff summary between consecutive statement bodies."""
    ow, nw = old.split(), new.split()
    matcher = difflib.SequenceMatcher(None, ow, nw)
    changes = [
        {
            "op": tag,
            "old": " ".join(ow[i1:i2]),
            "new": " ".join(nw[j1:j2]),
        }
        for tag, i1, i2, j1, j2 in matcher.get_opcodes()
        if tag != "equal"
    ]
    return {"similarity": round(matcher.ratio(), 4), "n_change_blocks": len(changes), "changes": changes}


def fetch_text(url: str) -> str:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8", errors="replace")


def run_history(start_year: int, output_dir: Path | str) -> list[dict[str, Any]]:
    """MANUAL ONLY: diff every consecutive statement pair since start_year."""
    dates = discover_all_dates(start_year)
    bodies: dict[str, str] = {}
    skipped: list[str] = []
    for d in dates:
        try:
            body = extract_body(fetch_text(STATEMENT_URL.format(d)))
        except Exception:
            body = None
        if body:
            bodies[d] = body
        else:
            skipped.append(d)
    if skipped:
        print(f"skipped {len(skipped)} dates with no extractable body: {skipped}")
    # language diff chain: scheduled statements only; non-scheduled releases
    # stay available via bodies/ for decision and move analysis.
    scheduled = sorted(d for d in bodies if d not in NON_SCHEDULED)
    results: list[dict[str, Any]] = []
    for prev, cur in zip(scheduled, scheduled[1:]):
        results.append({"from": prev, "to": cur, **word_diff(bodies[prev], bodies[cur])})
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "statement_diffs_full.json"
    out_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    bodies_path = out_dir / "statement_bodies_full.json"
    bodies_path.write_text(json.dumps(bodies, indent=2) + "\n", encoding="utf-8")
    return results


def run_live(n_recent: int, output_dir: Path | str) -> list[dict[str, Any]]:
    """MANUAL ONLY: fetch the n most recent statement pairs and diff them."""
    dates = discover_statement_dates(fetch_text(CALENDAR_URL))
    bodies: dict[str, str] = {}
    for d in dates[-(n_recent + 1):]:
        body = extract_body(fetch_text(STATEMENT_URL.format(d)))
        if body:
            bodies[d] = body
    results: list[dict[str, Any]] = []
    ordered = sorted(bodies)
    for prev, cur in zip(ordered, ordered[1:]):
        results.append({"from": prev, "to": cur, **word_diff(bodies[prev], bodies[cur])})
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "statement_diffs.json"
    out_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return results


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Fetch live statements (manual; never in tests).")
    parser.add_argument("--n-recent", type=int, default=4)
    parser.add_argument("--history-from", type=int, default=0,
                        help="Diff every statement pair since this year (e.g. 2015).")
    parser.add_argument("--output-dir", default="results")
    args = parser.parse_args(argv)
    if not args.live:
        parser.error("only --live is supported; tests exercise pure functions offline")
    if args.history_from:
        results = run_history(args.history_from, args.output_dir)
        print(f"{len(results)} consecutive pairs since {args.history_from}")
        return 0
    for r in run_live(args.n_recent, args.output_dir):
        print(f"{r['from']} -> {r['to']}: similarity={r['similarity']} blocks={r['n_change_blocks']}")
        for c in r["changes"][:5]:
            print(f"  {c['op']}: {c['old'][:80]!r} -> {c['new'][:80]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
