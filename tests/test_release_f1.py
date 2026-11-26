"""Audit finding F1: release_day integration failures."""
import json

import pytest

from fedwatch import release, statements
from fedwatch.frozen_v1 import statements as frozen_statements

PREV_BODY = ("The Committee decided to maintain the target range for the "
             "federal funds rate at 3-1/2 to 3-3/4 percent. Inflation "
             "remains somewhat elevated. The Committee is attentive to "
             "risks.")
NEW_BODY_HOLD = ("The Committee decided to maintain the target range for "
                 "the federal funds rate at 3-1/2 to 3-3/4 percent. "
                 "Inflation remains somewhat elevated but has eased. The "
                 "Committee is attentive to risks and patient.")

FAKE_HTML = "<html>fake</html>"


@pytest.fixture()
def repo_tmp(tmp_path, monkeypatch):
    bodies = {"20261028": PREV_BODY}
    monkeypatch.setattr(release, "BODIES_PATH",
                        tmp_path / "statement_bodies_full.json")
    release.BODIES_PATH.write_text(json.dumps(bodies))
    monkeypatch.setattr(frozen_statements, "extract_body", lambda html: NEW_BODY_HOLD)
    return tmp_path


def fake_fetch_stmt(url):
    assert "monetary20261209a.htm" in url
    return FAKE_HTML


def test_release_day_end_to_end_hold(repo_tmp):
    def fake_market(series_id, start, end):
        assert series_id == "DGS2"
        return ({"2026-12-07": 3.50, "2026-12-08": 3.52,
                 "2026-12-09": 3.44}, set())

    out = release.release_day("2026-10-28", "2026-12-09",
                              output_dir=repo_tmp / "results",
                              fetch_statement=fake_fetch_stmt,
                              fetch_market=fake_market)
    assert out["decision"] == "hold"
    assert out["dgs2_outcome"]["status"] == "ok"
    assert out["dgs2_outcome"]["move_bp"] == -8.0
    assert isinstance(out["disconfirming_flags"], list)
    saved = json.loads((repo_tmp / "results"
                        / "release_20261209.json").read_text())
    assert saved["score"]["net_hawk"] == out["score"]["net_hawk"]
    bodies = json.loads((repo_tmp / "results" / "release_statement_bodies.json").read_text())
    assert bodies["20261209"] == NEW_BODY_HOLD
    assert "20261209" not in json.loads(release.BODIES_PATH.read_text())


def test_release_day_outcome_pending_when_unpublished(repo_tmp):
    def fake_market(series_id, start, end):
        return ({"2026-12-07": 3.50, "2026-12-08": 3.52}, set())

    out = release.release_day("20261028", "20261209",
                              output_dir=repo_tmp / "results",
                              fetch_statement=fake_fetch_stmt,
                              fetch_market=fake_market)
    assert out["dgs2_outcome"]["status"] == "outcome_pending"
    assert out["disconfirming_flags"] == [
        "outcome_pending: DGS2 move not yet available"]


def test_release_day_hike_disconfirming_fires(repo_tmp, monkeypatch):
    monkeypatch.setattr(frozen_statements, "extract_body", lambda html: (
        "The Committee decided to raise the target range for the federal "
        "funds rate to 3-3/4 to 4 percent. Inflation remains elevated."))

    def fake_market(series_id, start, end):
        return ({"2026-12-08": 3.52, "2026-12-09": 3.61}, set())

    out = release.release_day("2026-10-28", "2026-12-09",
                              output_dir=repo_tmp / "results",
                              fetch_statement=fake_fetch_stmt,
                              fetch_market=fake_market)
    assert out["decision"] == "hike"
    assert out["dgs2_outcome"]["move_bp"] == 9.0
    # net_hawk for this diff must be evaluated; if <= 0 with a >5bp rise
    # the pre-registered flag fires
    if out["score"]["net_hawk"] <= 0:
        assert any("hike with net_hawk <= 0" in f
                   for f in out["disconfirming_flags"])


def test_unknown_decision_raises(repo_tmp, monkeypatch):
    monkeypatch.setattr(frozen_statements, "extract_body",
                        lambda html: "Minutes-style text with no decision.")
    with pytest.raises(RuntimeError, match="rate decision"):
        release.release_day("2026-10-28", "2026-12-09",
                            output_dir=repo_tmp / "results",
                            fetch_statement=fake_fetch_stmt,
                            fetch_market=lambda *a: ({}, set()))


def test_missing_prev_raises_keyerror(repo_tmp):
    with pytest.raises(KeyError):
        release.release_day("2026-01-01", "2026-12-09",
                            output_dir=repo_tmp / "results",
                            fetch_statement=fake_fetch_stmt,
                            fetch_market=lambda *a: ({}, set()))


def test_temporary_output_leaves_original_bodies_byte_identical(repo_tmp):
    original = release.BODIES_PATH.read_bytes()
    out = release.release_day('20261028', '20261209', output_dir=repo_tmp/'isolated',
        fetch_statement=fake_fetch_stmt, fetch_market=lambda *a: ({}, set()))
    assert release.BODIES_PATH.read_bytes() == original
    assert out['input_bodies_modified'] is False
    assert (repo_tmp/'isolated'/'release_statement_bodies.json').exists()
