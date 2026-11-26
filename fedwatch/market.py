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


def parse_series_csv_full(text: str, series_id: str
                          ) -> tuple[dict[str, float], set[str]]:
    """FRED fredgraph CSV -> (values, holiday dates).

    FRED emits one row per business day; market holidays appear as a row
    with value ".". Keeping the "." dates is what lets the release driver
    distinguish a HOLIDAY (known non-trading day: roll forward, labeled)
    from data that is NOT YET PUBLISHED (date absent from the file:
    outcome_pending - never silently score a later day's move as the
    release-day move). Independent audit finding F2."""
    out: dict[str, float] = {}
    missing: set[str] = set()
    for row in csv.DictReader(io.StringIO(text)):
        val = (row.get(series_id) or "").strip()
        day = row["observation_date"].strip()
        if val == ".":
            missing.add(day)
        elif val:
            out[day] = float(val)
    return out, missing


def parse_series_csv(text: str, series_id: str) -> dict[str, float]:
    """observation_date -> yield from FRED fredgraph CSV output."""
    return parse_series_csv_full(text, series_id)[0]


def parse_dgs2_csv(text: str) -> dict[str, float]:
    """Backward-compatible DGS2 wrapper."""
    return parse_series_csv(text, "DGS2")


def fetch_series_full(series_id: str, start: str, end: str
                      ) -> tuple[dict[str, float], set[str]]:
    """MANUAL ONLY: pull a FRED series with its holiday (".") dates."""
    req = Request(f"{FRED_CSV_URL}?id={series_id}&cosd={start}&coed={end}",
                  headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=60) as resp:
        return parse_series_csv_full(
            resp.read().decode("utf-8", errors="replace"), series_id)


def fetch_series(series_id: str, start: str, end: str) -> dict[str, float]:
    """MANUAL ONLY: pull a FRED series for a date range (YYYY-MM-DD)."""
    return fetch_series_full(series_id, start, end)[0]


def next_trading_day(series: Mapping[str, float], day: str) -> str | None:
    """day itself if trading, else the next trading day in the series."""
    for d in sorted(series):
        if d >= day:
            return d
    return None


def business_day_move(series: Mapping[str, float],
                      holidays: set[str] | frozenset[str],
                      day: str) -> dict[str, Any]:
    """Release-day outcome with missing-vs-non-trading distinction (F2).

    Statuses:
      ok              - day has a value; move vs the immediately
                        preceding trading day (asserted adjacent in the
                        valued series, i.e. no valued day between).
      holiday_mapped  - day is a FRED "." row (known market holiday);
                        move mapped to the NEXT trading day, labeled.
      weekend_mapped  - day is a Saturday/Sunday; next trading day.
      outcome_pending - day is absent from the series and NOT a known
                        holiday/weekend: the observation has not been
                        published yet. NEVER substitutes a later day.
    """
    import datetime as _dt
    d0 = _dt.date.fromisoformat(day)
    days = sorted(series)
    if day in series:
        i = days.index(day)
        if i == 0:
            return {"status": "insufficient_history", "move_bp": None}
        prev = days[i - 1]
        # assert prev really is the immediately preceding TRADING day:
        # every weekday strictly between prev and day must be a known
        # holiday ("." row) - an unvalued, unholidayed weekday between
        # them would mean unpublished data, not adjacency.
        between = []
        cur = _dt.date.fromisoformat(prev) + _dt.timedelta(days=1)
        while cur < d0:
            if cur.weekday() < 5:
                between.append(cur.isoformat())
            cur += _dt.timedelta(days=1)
        unexplained = [d for d in between if d not in holidays]
        assert not unexplained, (
            f"prior_day {prev} is not the immediately preceding trading "
            f"day of {day}: unexplained weekday gaps {unexplained}")
        return {"status": "ok", "move_bp": round(
            (series[day] - series[prev]) * 100.0, 1),
            "prior_day": prev, "dgs_prior": series[prev],
            "dgs_day": series[day]}
    nxt = next((d for d in days if d > day), None)
    if day in holidays:
        if nxt is None:
            return {"status": "outcome_pending", "move_bp": None,
                    "note": "holiday, next trading day not yet published"}
        m = business_day_move(series, holidays, nxt)
        return {**m, "status": "holiday_mapped",
                "mapped_from": day, "mapped_to": nxt}
    if d0.weekday() >= 5:
        if nxt is None:
            return {"status": "outcome_pending", "move_bp": None,
                    "note": "weekend, next trading day not yet published"}
        m = business_day_move(series, holidays, nxt)
        return {**m, "status": "weekend_mapped",
                "mapped_from": day, "mapped_to": nxt}
    return {"status": "outcome_pending", "move_bp": None,
            "note": f"{day} absent from series and not a known "
                    "holiday/weekend - observation not yet published"}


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
