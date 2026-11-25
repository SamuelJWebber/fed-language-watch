"""Offline tests for the DGS2 merge."""

from fedwatch.market import parse_dgs2_csv, statement_day_moves

CSV = """observation_date,DGS2
2026-07-27,4.50
2026-07-28,4.52
2026-07-29,4.61
2026-07-30,.
"""


def test_parse_skips_missing():
    s = parse_dgs2_csv(CSV)
    assert len(s) == 3 and s["2026-07-29"] == 4.61


def test_statement_day_move_bp():
    s = parse_dgs2_csv(CSV)
    m = statement_day_moves(s, ["2026-07-29"])["2026-07-29"]
    assert m["available"] is True
    assert m["prior_day"] == "2026-07-28"
    assert m["change_bp"] == 9.0
    assert "close-to-close" in m["caveat"]


def test_unavailable_day():
    m = statement_day_moves(parse_dgs2_csv(CSV), ["2026-07-30"])["2026-07-30"]
    assert m["available"] is False
