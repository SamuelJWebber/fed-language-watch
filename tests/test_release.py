import json
import subprocess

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


def test_frozen_file_wins_over_live_stem_edits(tmp_path, monkeypatch):
    """F3 non-circular freeze test: if someone edits the live module
    stems later, release_score must STILL score with the frozen file."""
    from fedwatch import lexicon, release
    prev = "Inflation remains elevated. The Committee is patient."
    new = "Inflation remains elevated and robust. The Committee is patient."
    monkeypatch.setattr(lexicon, "HAWK_STEMS", ("totallydifferentstem",))
    monkeypatch.setattr(lexicon, "DOVE_STEMS", ("anotherbogustem",))
    out = release.release_score(prev, new)
    # frozen stems, not the monkeypatched ones: 'robust' is a frozen
    # hawk stem, so net_hawk must be +1
    assert out["score"]["net_hawk"] == 1
    assert out["drift"]["module_matches_frozen"] is False  # drift REPORTED
    assert out["drift"]["frozen_sha256"] == (
        "9f4f9dd85101a84dbd25e42acf27d7cb445a82dd1190de0782b60116ee700915")


@pytest.fixture()
def no_git_history(monkeypatch):
    """build_manifest() reads the freeze commits' times with `git log`. A
    shallow clone or a bundle restore has no such commits, and the drift
    logic tested here does not use the times, so the lookup is stubbed.
    The real times are checked by test_manifest_commit_times_match_git."""
    from fedwatch import freeze_manifest
    monkeypatch.setattr(freeze_manifest, "commit_time",
                        lambda commit: f"stub-time-{commit}")


def test_freeze_manifest_roundtrip(tmp_path, no_git_history):
    from fedwatch import freeze_manifest
    m = freeze_manifest.build_manifest()
    assert m["original_freeze"]["protocol_commits"][0]["commit"] == "b4db603"
    assert set(m["source_sha256"]) == set(freeze_manifest.SOURCE_FILES)
    path = tmp_path / "manifest.json"
    path.write_text(__import__("json").dumps(m))
    chk = freeze_manifest.check_manifest(path)
    assert chk["matches"] is True and chk["drift"] == {}


def test_live_matcher_edits_do_not_change_frozen_score(monkeypatch):
    from fedwatch import release, lexicon, statements
    monkeypatch.setattr(lexicon, '_count_stems', lambda *a: 999)
    monkeypatch.setattr(statements, 'word_diff', lambda *a: {'changes': []})
    out = release.release_score('The Committee is patient.', 'The Committee is patient and robust.')
    assert out['score']['net_hawk'] == 1


def test_cut_flag_does_not_need_market_outcome():
    from fedwatch.release import evaluate_disconfirming
    assert 'cut with net_hawk >= +2' in evaluate_disconfirming('cut', 2, None)


def test_driver_drift_is_reported_not_fatal(tmp_path, no_git_history):
    import json
    from fedwatch import freeze_manifest as fm
    m = fm.build_manifest()
    m['source_sha256']['fedwatch/release.py'] = 'old-driver-hash'
    path = tmp_path / 'manifest.json'; path.write_text(json.dumps(m))
    result = fm.check_manifest(path)
    assert result['matches'] is True
    assert 'fedwatch/release.py' in result['nonfatal_driver_drift']


def test_frozen_scoring_source_drift_blocks(tmp_path, no_git_history):
    import json
    from fedwatch import freeze_manifest as fm
    m = fm.build_manifest()
    m['source_sha256']['fedwatch/frozen_v1/lexicon.py'] = 'wrong'
    path = tmp_path / 'manifest.json'; path.write_text(json.dumps(m))
    assert fm.check_manifest(path)['matches'] is False


def _freeze_commits_or_skip():
    from fedwatch import freeze_manifest as fm
    try:
        return {c: fm.commit_time(c) for c in fm.FREEZE_COMMITS}
    except (subprocess.CalledProcessError, OSError):
        pytest.skip("freeze commits b4db603/7e7eb3c are not in local git "
                    "history (shallow clone or bundle restore); run "
                    "`git fetch --depth=1000 origin main` to check them")


def test_manifest_commit_times_match_git():
    """The hardening manifest records when the two protocol commits were
    made; those times must be the commits' own times in git."""
    from fedwatch import freeze_manifest as fm
    manifest = json.loads(fm.MANIFEST_PATH.read_text())
    recorded = {c["commit"]: c["committed"]
                for c in manifest["original_freeze"]["protocol_commits"]}
    assert set(recorded) == set(fm.FREEZE_COMMITS)
    assert _freeze_commits_or_skip() == recorded


def test_frozen_copies_equal_freeze_commit_source():
    """fedwatch/frozen_v1/ claims to be the scoring source of protocol
    commit 7e7eb3c. Compare it byte for byte with git's copy."""
    from fedwatch import freeze_manifest as fm
    _freeze_commits_or_skip()
    for name in ("lexicon", "statements", "decisions", "surprise"):
        at_commit = subprocess.run(
            ["git", "show", f"7e7eb3c:fedwatch/{name}.py"], cwd=fm.REPO_ROOT,
            capture_output=True, check=True).stdout
        copy = (fm.REPO_ROOT / "fedwatch" / "frozen_v1" / f"{name}.py").read_bytes()
        assert copy == at_commit, f"frozen_v1/{name}.py differs from 7e7eb3c"
