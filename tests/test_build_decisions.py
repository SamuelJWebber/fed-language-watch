import json

from fedwatch.build_decisions import build_rows

BODIES = {
    "20261209": ("The Committee decided to maintain the target range for "
                 "the federal funds rate at 3-1/2 to 3-3/4 percent."),
}
SERIES = {"2026-12-08": 3.52, "2026-12-09": 3.44}


def test_build_rows_happy():
    rows = build_rows(BODIES, SERIES, set())
    assert rows[0]["decision"] == "hold"
    assert rows[0]["dgs2_change_bp"] == -8.0
    assert rows[0]["move_basis"] == "release_day_close_to_close"
    assert rows[0]["target_range"] == "3-1/2 to 3-3/4"


def test_build_rows_pending_raises():
    import pytest
    with pytest.raises(RuntimeError, match="not published"):
        build_rows(BODIES, {"2026-12-08": 3.52}, set())
