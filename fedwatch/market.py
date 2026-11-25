"""Merge FOMC statement language diffs with real 2-year Treasury yield moves.

DGS2 (2-year Treasury constant maturity, daily close) comes from FRED's
keyless CSV endpoint: https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS2
Statement releases land at 2:00 p.m. ET; the same-day close-to-close change
captures most of the reaction but also everything else that day - a limit
stated on every output row. Network access is MANUAL ONLY (CLI).
"""

from __future__ import annotations

import argparse
import csv
import io
from typing import Any, Mapping, Sequence
from urllib.request import Request, urlopen

FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
USER_AGENT = "fed-language-watch/0.2.0 (personal research)"


def parse_series_csv(text: str, series_id: str) -> dict[str, float]:
    """observation_date -> yield from FRED fredgraph CSV output."""
    out: dict[str, float] = {}
    for row in csv.DictReader(io.StringIO(text)):
        val = (row.get(series_id) or "").strip()
        if val and val != ".":
            out[row["observation_date"].strip()] = float(val)
    return out


def parse_dgs2_csv(text: str) -> dict[str, float]:
    """Backward-compatible DGS2 wrapper."""
    return parse_series_csv(text, "DGS2")


def fetch_series(series_id: str, start: str, end: str) -> dict[str, float]:
    """MANUAL ONLY: pull a FRED series for a date range (YYYY-MM-DD)."""
    req = Request(f"{FRED_CSV_URL}?id={series_id}&cosd={start}&coed={end}",
                  headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=60) as resp:
        return parse_series_csv(resp.read().decode("utf-8", errors="replace"),
                                series_id)


def next_trading_day(series: Mapping[str, float], day: str) -> str | None:
    """day itself if trading, else the next trading day in the series."""
    for d in sorted(series):
        if d >= day:
            return d
    return None


def close_to_close_move(series: Mapping[str, float], day: str) -> float | None:
    """Close-to-close change (bp) at a trading day vs the prior trading day."""
    days = sorted(series)
    if day not in series:
        return None
    i = days.index(day)
    if i == 0:
        return None
    return round((series[day] - series[days[i - 1]]) * 100.0, 1)


def statement_day_moves(
    series: Mapping[str, float], statement_dates: Sequence[str]
) -> dict[str, dict[str, Any]]:
    """Close-to-close DGS2 change on each statement day (vs prior trading day)."""
    days = sorted(series)
    moves: dict[str, dict[str, Any]] = {}
    for d in statement_dates:
        if d not in series:
            moves[d] = {"available": False}
            continue
        i = days.index(d)
        if i == 0:
            moves[d] = {"available": False}
            continue
        prev = days[i - 1]
        moves[d] = {
            "available": True,
            "prior_day": prev,
            "dgs2_prior": series[prev],
            "dgs2_day": series[d],
            "change_bp": round((series[d] - series[prev]) * 100.0, 1),
            "caveat": "close-to-close; includes all non-FOMC news of the day",
        }
    return moves


def fetch_dgs2(start: str, end: str) -> dict[str, float]:
    """MANUAL ONLY: pull DGS2 for a date range (YYYY-MM-DD)."""
    return fetch_series("DGS2", start, end)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--dates", default="2026-07-29,2026-09-16,2026-10-28")
    parser.add_argument("--start", default="2026-07-20")
    parser.add_argument("--end", default="2026-11-05")
    args = parser.parse_args(argv)
    if not args.live:
        parser.error("only --live is supported; tests exercise pure functions offline")
    series = fetch_dgs2(args.start, args.end)
    moves = statement_day_moves(series, [d.strip() for d in args.dates.split(",")])
    for d, m in moves.items():
        if m.get("available"):
            print(f"{d}: DGS2 {m['dgs2_prior']} -> {m['dgs2_day']} ({m['change_bp']:+.1f} bp) [{m['caveat']}]")
        else:
            print(f"{d}: DGS2 unavailable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
