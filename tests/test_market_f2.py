"""Audit finding F2: missing-vs-non-trading-day distinction."""
import pytest

from fedwatch.market import business_day_move, parse_series_csv_full

# Realistic FRED shape: every weekday present; holidays as "."; Dec 9
# simply not yet published (series ends Dec 8 on release afternoon).
CSV_PENDING = """observation_date,DGS2
2026-12-07,3.50
2026-12-08,3.52
"""

CSV_FULL = """observation_date,DGS2
2026-12-07,3.50
2026-12-08,3.52
2026-12-09,3.55
2026-12-10,3.61
2026-12-11,3.60
2026-12-14,3.58
2026-12-15,3.57
2026-12-16,3.59
2026-12-17,3.60
2026-12-18,3.62
2026-12-21,3.61
2026-12-22,3.60
2026-12-23,3.59
2026-12-24,3.58
2026-12-25,.
2026-12-28,3.55
"""


def test_parse_keeps_holidays():
    vals, hol = parse_series_csv_full(CSV_FULL, "DGS2")
    assert "2026-12-25" in hol and "2026-12-25" not in vals
    assert vals["2026-12-10"] == 3.61


def test_release_day_not_yet_published_is_pending():
    vals, hol = parse_series_csv_full(CSV_PENDING, "DGS2")
    m = business_day_move(vals, hol, "2026-12-09")
    assert m["status"] == "outcome_pending" and m["move_bp"] is None


def test_dec9_gap_dec10_present_is_pending_not_rolled():
    """The audit's exact case: Dec 9 missing + Dec 10 present must yield
    outcome_pending for the 9th, never a Dec 10 move."""
    vals, hol = parse_series_csv_full(CSV_FULL, "DGS2")
    vals.pop("2026-12-09")
    m = business_day_move(vals, hol, "2026-12-09")
    assert m["status"] == "outcome_pending" and m["move_bp"] is None


def test_ok_move_against_immediately_preceding_business_day():
    vals, hol = parse_series_csv_full(CSV_FULL, "DGS2")
    m = business_day_move(vals, hol, "2026-12-10")
    assert m["status"] == "ok" and m["prior_day"] == "2026-12-09"
    assert m["move_bp"] == 6.0


def test_unexplained_weekday_gap_raises():
    vals, hol = parse_series_csv_full(CSV_FULL, "DGS2")
    vals.pop("2026-12-09")
    assert business_day_move(vals, hol, "2026-12-10")["status"] == "outcome_pending"


def test_holiday_rolls_forward_labeled():
    vals, hol = parse_series_csv_full(CSV_FULL, "DGS2")
    m = business_day_move(vals, hol, "2026-12-25")
    assert m["status"] == "outcome_pending"
    assert m["move_bp"] is None  # dot does not authenticate a holiday


def test_weekend_rolls_forward_labeled():
    vals, hol = parse_series_csv_full(CSV_FULL, "DGS2")
    m = business_day_move(vals, hol, "2026-12-12")  # Saturday
    assert m["status"] == "weekend_mapped" and m["mapped_to"] == "2026-12-14"
    assert m["move_bp"] == -2.0  # 3.60 (12-11) -> 3.58 (12-14)


def test_dot_release_day_never_rolls_to_next_value():
    vals, dots = parse_series_csv_full(
        "observation_date,DGS2\n2026-12-08,3.5\n2026-12-09,.\n2026-12-10,3.6\n", "DGS2")
    assert business_day_move(vals, dots, "2026-12-09")["status"] == "outcome_pending"
