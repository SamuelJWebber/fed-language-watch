"""Builder for results/decisions_full.json (audit finding F1: the builder
was missing from the repo).

MANUAL ONLY (network for FRED). For every saved statement body, parse the
rate decision, then attach the DGS2 close-to-close move via the
business-day logic in market.py (holiday/weekend moves are labeled in
move_basis; unpublished outcomes raise - historical dates are always
published, so a pending status on a historical date is a red flag).
"""

from __future__ import annotations

import json
from pathlib import Path

from .decisions import parse_decision
from .market import business_day_move, fetch_series_full
from .statements import NON_SCHEDULED

REPO_ROOT = Path(__file__).resolve().parent.parent
BODIES_PATH = REPO_ROOT / "results" / "statement_bodies_full.json"
OUT_PATH = REPO_ROOT / "results" / "decisions_full.json"

METHODOLOGY = ("Decision parsed from the statement body "
               "(fedwatch/decisions.py:parse_decision); DGS2 close-to-close "
               "move on the release day vs the immediately preceding "
               "trading day (fedwatch/market.py:business_day_move); "
               "holiday/weekend releases map to the next trading day and "
               "are labeled in move_basis. Same-day association, not a "
               "causal event study; includes all non-FOMC news of the day.")


def build_rows(bodies: dict[str, str], series: dict[str, float],
               holidays: set[str]) -> list[dict]:
    rows = []
    for date in sorted(bodies):
        info = parse_decision(bodies[date])
        dashed = f"{date[:4]}-{date[4:6]}-{date[6:]}"
        move = business_day_move(series, holidays, dashed)
        if move["status"] == "outcome_pending":
            raise RuntimeError(
                f"{date}: DGS2 not published - historical builds need a "
                "series covering every release day")
        basis = {"ok": "release_day_close_to_close",
                 "holiday_mapped": "next_trading_day_after_holiday",
                 "weekend_mapped": "next_trading_day_after_weekend",
                 }[move["status"]]
        rows.append({
            "date": date,
            "release_type": NON_SCHEDULED.get(date, "scheduled_statement"),
            "decision": info["decision"],
            "target_range": info.get("target_range_text"),
            "dgs2_change_bp": move["move_bp"],
            "move_basis": basis,
        })
    return rows


def main() -> int:
    """MANUAL ONLY: PYTHONPATH=. python -m fedwatch.build_decisions"""
    bodies = json.loads(BODIES_PATH.read_text())
    series, holidays = fetch_series_full("DGS2", "2015-01-20", "2026-12-31")
    rows = build_rows(bodies, series, holidays)
    OUT_PATH.write_text(json.dumps(
        {"rows": rows, "methodology": METHODOLOGY}, indent=2))
    print(f"wrote {OUT_PATH} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
