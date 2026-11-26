"""Offline tests for hawk/dove lexicon scoring."""

from fedwatch.lexicon import analyze, score_changes


def test_score_hawkish_shift():
    changes = [
        {"op": "replace", "old": "growth has moderated",
         "new": "growth is strong and inflation remains elevated"},
        {"op": "insert", "old": "", "new": "further tightening may be appropriate"},
    ]
    sc = score_changes(changes)
    assert sc["net_hawk"] > 0
    assert sc["hawk_added"] >= 3  # strong, inflat, elevated, tighten


def test_score_dovish_shift():
    changes = [
        {"op": "replace", "old": "inflation remains elevated",
         "new": "disinflation is underway though growth is slowing"},
        {"op": "delete", "old": "additional tightening", "new": ""},
    ]
    sc = score_changes(changes)
    assert sc["net_hawk"] < 0


def test_left_anchor_no_collision():
    # "disinflation" must not match the "inflat" hawk stem; "decrease"
    # must not match the "ease" dove stem.
    sc = score_changes([{"op": "insert", "old": "", "new": "disinflation decrease"}])
    assert sc["hawk_added"] == 0
    assert sc["dove_added"] == 1  # disinflat only


def test_analyze_groups_and_era_exclusion():
    diffs = [
        {"from": "20260101", "to": "20260318",
         "changes": [{"op": "insert", "old": "", "new": "inflation elevated strong"}]},
        {"from": "20260318", "to": "20260429",
         "changes": [{"op": "insert", "old": "", "new": "slowing moderate transitory"}]},
        {"from": "20260429", "to": "20260617",  # structural break boundary
         "changes": [{"op": "replace", "old": "a", "new": "inflation strong robust elevated tighten"}]},
        {"from": "20260617", "to": "20260729",
         "changes": [{"op": "replace", "old": "b", "new": "inflation strong"}]},
    ]
    decisions = [
        {"date": "20260318", "decision": "hold", "dgs2_change_bp": 5.0},
        {"date": "20260429", "decision": "hold", "dgs2_change_bp": -5.0},
        {"date": "20260617", "decision": "hike", "dgs2_change_bp": 10.0},
        {"date": "20260729", "decision": "hold", "dgs2_change_bp": 1.0},
    ]
    out = analyze(diffs, decisions)
    assert out["n_rows"] == 4
    assert out["n_decision_only_excluded"] == 2  # break is inclusive: 20260617 and 20260729 pairs
    hold = out["groups"]["hold"]
    assert hold["n"] == 2
    assert hold["pearson"] is None  # n < 3 guard
    hike = out["groups"]["hike"]
    assert hike["n"] == 0  # its only pair falls in the decision-only era


def test_groups_with_new_point():
    from fedwatch.lexicon import groups_with_new_point
    analysis = {"rows": [
        {"date": "a", "era": "full", "decision": "hike", "net_hawk": 1,
         "dgs2_change_bp": 5.0},
        {"date": "b", "era": "full", "decision": "hike", "net_hawk": 2,
         "dgs2_change_bp": 10.0},
        {"date": "c", "era": "full", "decision": "hold", "net_hawk": 0,
         "dgs2_change_bp": -1.0},
    ]}
    out = groups_with_new_point(analysis, {"decision": "hike", "net_hawk": 3,
                                           "dgs2_change_bp": 15.0})
    assert out["group"] == "hike" and out["n_before"] == 2 and out["n_after"] == 3
    assert out["pearson_after"] == 1.0
