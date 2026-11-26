"""Tests for the retrospective lexicon scatter renderer."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import render_lexicon_scatter as rls

DATA = json.loads(Path("results/lexicon_analysis.json").read_text())


def test_deterministic():
    assert rls.render(DATA) == rls.render(DATA)


def test_every_row_plotted():
    svg = rls.render(DATA)
    assert svg.count("<circle") >= DATA["n_rows"]


def test_group_stats_verbatim_not_recomputed():
    svg = rls.render(DATA)
    for dec, g in DATA["groups"].items():
        assert f'{dec}: n={g["n"]}, r={g["pearson"]}' in svg


def test_decision_only_era_open_markers():
    n_open = sum(1 for r in DATA["rows"] if r["era"] == "decision_only")
    svg = rls.render(DATA)
    assert n_open > 0
    assert svg.count('fill="none" stroke="#') >= n_open


def test_new_point_overlay_not_in_groups():
    np = {"date": "20261209", "decision": "hold", "net_hawk": 1,
          "dgs2_change_bp": -2.0}
    svg = rls.render(DATA, np)
    assert "<polygon" in svg
    assert "post-freeze" in svg
    assert "SYNTHETIC" not in svg
    for dec, g in DATA["groups"].items():
        assert f'{dec}: n={g["n"]}, r={g["pearson"]}' in svg


def test_synthetic_demo_labeled():
    np = {"date": "20261209", "decision": "hold", "net_hawk": 1,
          "dgs2_change_bp": -2.0, "synthetic": True}
    svg = rls.render(DATA, np)
    assert "SYNTHETIC DEMO" in svg
    assert "not an observation" in svg


def test_coordinate_extremes_inside_canvas():
    svg = rls.render(DATA)
    # every coordinate pair must stay within the canvas
    import re
    for m in re.finditer(r'cx="([\d.]+)" cy="([\d.]+)"', svg):
        x, y = float(m.group(1)), float(m.group(2))
        assert 0 <= x <= rls.W and 0 <= y <= rls.H
