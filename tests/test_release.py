import json

import pytest

from fedwatch import lexicon
from fedwatch.release import (evaluate_disconfirming, freeze_lexicon_v1,
                              load_frozen, release_score, score_diff_with_stems,
                              stem_drift)

PREV = ("The Committee seeks to achieve maximum employment and inflation "
        "at the rate of 2 percent over the longer run. In support of these "
        "goals, the Committee decided to maintain the target range for the "
        "federal funds rate at 3-3/2 to 3-3/4 percent.")
NEW_HAWK = ("The Committee seeks to achieve maximum employment and "
            "inflation at the rate of 2 percent over the longer run. "
            "Inflation remains elevated and the Committee is attentive to "
            "inflation risks. In support of these goals, the Committee "
            "decided to raise the target range for the federal funds rate "
            "to 3-3/4 to 4 percent.")


def test_freeze_roundtrip_and_drift(tmp_path):
    path = tmp_path / "frozen.json"
    payload = freeze_lexicon_v1(path)
    assert payload["hawk_stems"] == list(lexicon.HAWK_STEMS)
    loaded = load_frozen(path)
    assert stem_drift(loaded)["module_matches_frozen"] is True
    loaded["sha256"] = "0" * 64
    assert stem_drift(loaded)["module_matches_frozen"] is False


def test_score_diff_with_stems_matches_module(tmp_path):
    path = tmp_path / "frozen.json"
    freeze_lexicon_v1(path)
    from fedwatch.statements import word_diff
    changes = word_diff(PREV, NEW_HAWK)["changes"]
    via_frozen = score_diff_with_stems(changes, list(lexicon.HAWK_STEMS),
                                       list(lexicon.DOVE_STEMS))
    assert via_frozen == lexicon.score_changes(changes)
    assert via_frozen["net_hawk"] > 0  # added 'inflation...elevated'


def test_release_score_uses_frozen_file(tmp_path):
    path = tmp_path / "frozen.json"
    freeze_lexicon_v1(path)
    out = release_score(PREV, NEW_HAWK, path)
    assert out["lexicon_version"] == "v1"
    assert out["drift"]["module_matches_frozen"] is True
    assert out["score"]["net_hawk"] > 0


def test_disconfirming_matrix():
    assert evaluate_disconfirming("hike", 0, 7.0)
    assert evaluate_disconfirming("hold", 3, -6.0)
    assert evaluate_disconfirming("cut", 2, 0.0)
    assert evaluate_disconfirming("hike", 2, 7.0) == []
    assert evaluate_disconfirming("hold", 1, -8.0) == []
    assert evaluate_disconfirming("cut", 1, 3.0) == []
    assert "outcome_pending" in evaluate_disconfirming("hike", 0, 9.0)[0] or \
        evaluate_disconfirming("hike", 0, None)[0].startswith("outcome_pending")
