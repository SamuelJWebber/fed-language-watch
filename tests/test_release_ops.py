"""Offline tests for fedwatch/release_ops.py: preflight, capture and
attach-outcome around the frozen 2026-12-09 protocol."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from fedwatch import freeze_manifest, release, release_ops
from fedwatch.frozen_v1 import statements as frozen_statements

REPO = Path(__file__).resolve().parents[1]
RESULTS = REPO / "results"

PREV_BODY = ("The Committee decided to maintain the target range for the "
             "federal funds rate at 3-3/4 to 4 percent, in support of the "
             "Federal Reserve's dual mandate. Economic activity is expanding "
             "at a strong pace. Inflation remains elevated.")
# strong -> solid swaps one hawk stem for another; "eased" adds a dove stem
HOLD_BODY = ("The Committee decided to maintain the target range for the "
             "federal funds rate at 3-3/4 to 4 percent, in support of the "
             "Federal Reserve's dual mandate. Economic activity is expanding "
             "at a solid pace. Inflation remains elevated but has eased.")
# a hike whose changed words carry no lexicon stem: net_hawk 0
HIKE_BODY = ("The Committee decided to raise the target range for the "
             "federal funds rate by 1/4 percentage point to 4 to 4-1/4 "
             "percent, in support of the Federal Reserve's dual mandate. "
             "Economic activity is expanding at a strong pace. Inflation "
             "remains elevated.")

CSV_PENDING = "observation_date,DGS2\n2026-12-07,3.50\n2026-12-08,3.52\n"
CSV_DONE = CSV_PENDING + "2026-12-09,3.44\n2026-12-10,3.47\n"
CSV_HIKE = CSV_PENDING + "2026-12-09,3.61\n"


def page(body: str) -> bytes:
    return ("<html><head><script>var x = 1;</script></head><body>"
            "<p>December 9, 2026</p><p>Federal Reserve issues FOMC statement"
            "</p><p>The Federal Open Market Committee approved the following "
            f"statement for release by a 12 - 0 vote:</p><p>{body}</p>"
            "<p>For media inquiries, please email media@example.gov</p>"
            "<p>Last Update: December 9, 2026</p></body></html>").encode()


def clock():
    return datetime(2026, 12, 9, 19, 5, 0, tzinfo=timezone.utc)


def make_fetch(body: str, csv_text: str, calls: list):
    def fetch(url):
        calls.append(url)
        if "pressreleases/monetary" in url:
            data = page(body)
        elif "fredgraph.csv" in url:
            data = csv_text.encode()
        else:
            raise AssertionError(f"unexpected URL {url}")
        return data, {"url": url, "method": "fake", "attempt": 1,
                      "errors_before_success": []}
    return fetch


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture()
def store(tmp_path):
    path = tmp_path / "bodies.json"
    path.write_text(json.dumps({"20261028": PREV_BODY}))
    return path


def capture(out, store, body=HOLD_BODY, csv_text=CSV_PENDING, calls=None,
            **kw):
    return release_ops.capture(
        "2026-10-28", "2026-12-09", output_dir=out, bodies_path=store,
        fetch=make_fetch(body, csv_text, [] if calls is None else calls),
        clock=clock, **kw)


# --- capture -------------------------------------------------------------------

def test_capture_keeps_raw_inputs_with_hashes(tmp_path, store):
    out = tmp_path / "out"
    receipt = capture(out, store)
    scored_bytes = (out / "release_20261209.json").read_bytes()
    scored = json.loads(scored_bytes)
    assert receipt["decision"] == scored["decision"] == "hold"
    assert receipt["net_hawk"] == scored["score"]["net_hawk"] == -1
    assert receipt["dgs2_status"] == "outcome_pending"
    assert "attach-outcome" in receipt["next_step"]
    assert receipt["scored_capture"]["sha256"] == sha(scored_bytes)
    saved_page = Path(receipt["statement_page"]["saved_to"])
    assert saved_page.name == "monetary20261209a_2026-12-09T190500Z.htm"
    assert saved_page.read_bytes() == page(HOLD_BODY)
    assert receipt["statement_page"]["sha256"] == sha(page(HOLD_BODY))
    saved_csv = Path(receipt["dgs2"]["saved_to"])
    assert saved_csv.read_bytes() == CSV_PENDING.encode()
    assert receipt["freeze_gate"]["matches"] is True
    assert json.loads((out / "release_20261209_capture.json").read_text()) == receipt


def test_capture_will_not_replace_the_first_capture(tmp_path, store):
    out = tmp_path / "out"
    capture(out, store)
    first = (out / "release_20261209.json").read_bytes()
    with pytest.raises(FileExistsError, match="attach-outcome"):
        capture(out, store, body=HIKE_BODY)
    assert (out / "release_20261209.json").read_bytes() == first
    capture(out, store, body=HIKE_BODY, overwrite=True)
    assert json.loads((out / "release_20261209.json").read_text())["decision"] == "hike"


def test_capture_uses_a_given_csv_without_fetching_fred(tmp_path, store):
    csv_path = tmp_path / "dgs2.csv"
    csv_path.write_text(CSV_DONE)
    calls = []
    receipt = capture(tmp_path / "out", store, csv_text="unused", calls=calls,
                      dgs2_csv=csv_path)
    assert not any("fredgraph" in u for u in calls)
    assert receipt["dgs2_status"] == "ok"
    assert receipt["dgs2"]["sha256"] == sha(CSV_DONE.encode())
    scored = json.loads((tmp_path / "out" / "release_20261209.json").read_text())
    assert scored["dgs2_outcome"]["move_bp"] == -8.0


def test_capture_turns_a_bad_fred_answer_into_pending(tmp_path, store):
    receipt = capture(tmp_path / "out", store,
                      csv_text="<html>Service Unavailable</html>")
    assert receipt["dgs2_status"] == "outcome_pending"
    assert "not a FRED CSV" in receipt["dgs2"]["error"]
    assert receipt["disconfirming_flags"] == [
        "outcome_pending: DGS2 move not yet available"]


def test_failed_capture_still_leaves_a_receipt(tmp_path, store):
    out = tmp_path / "out"
    with pytest.raises(RuntimeError, match="rate decision"):
        capture(out, store, body="The Committee decided to issue a notice.")
    receipt = json.loads((out / "release_20261209_capture.json").read_text())
    assert receipt["kind"].endswith("FAILED")
    assert receipt["statement_page"]["sha256"] == sha(
        page("The Committee decided to issue a notice."))
    assert not (out / "release_20261209.json").exists()


# --- attach-outcome --------------------------------------------------------------

def test_attach_outcome_reads_the_capture_and_never_rescores(tmp_path, store,
                                                             monkeypatch):
    out = tmp_path / "out"
    capture(out, store)
    scored_bytes = (out / "release_20261209.json").read_bytes()

    def no_scoring(*args, **kwargs):
        raise AssertionError("attach-outcome must not score the statement")
    monkeypatch.setattr(release, "release_score", no_scoring)
    monkeypatch.setattr(frozen_statements, "word_diff", no_scoring)
    monkeypatch.setattr(frozen_statements, "extract_body", no_scoring)
    calls = []
    result = release_ops.attach_outcome(
        "2026-12-09", output_dir=out, fetch=make_fetch("", CSV_DONE, calls),
        clock=clock)
    assert not any("pressreleases" in u for u in calls)
    assert result["decision"] == "hold" and result["net_hawk"] == -1
    assert result["dgs2_outcome"]["status"] == "ok"
    assert result["dgs2_outcome"]["move_bp"] == -8.0
    assert result["disconfirming_flags"] == []
    assert (out / "release_20261209.json").read_bytes() == scored_bytes
    assert result["scored_capture"]["sha256"] == sha(scored_bytes)
    assert json.loads((out / "new_point_20261209.json").read_text()) == {
        "date": "20261209", "decision": "hold", "net_hawk": -1,
        "dgs2_change_bp": -8.0}
    update = result["post_freeze_group_update"]
    assert update["group"] == "hold"
    assert update["n_after"] == update["n_before"] + 1
    assert Path(result["dgs2_source"]["saved_to"]).read_bytes() == CSV_DONE.encode()


def test_attach_outcome_waits_for_fred_then_attaches(tmp_path, store):
    out = tmp_path / "out"
    capture(out, store)
    pending_csv, done_csv = tmp_path / "pending.csv", tmp_path / "done.csv"
    pending_csv.write_text(CSV_PENDING)
    done_csv.write_text(CSV_DONE)
    args = ["attach-outcome", "--release", "2026-12-09", "--output-dir", str(out)]
    assert release_ops.main(args + ["--dgs2-csv", str(pending_csv)]) == 2
    pending = json.loads((out / "release_20261209_outcome.json").read_text())
    assert pending["disconfirming_flags"] == [
        "outcome_pending: DGS2 move not yet available"]
    assert not (out / "new_point_20261209.json").exists()
    # a pending outcome is replaced without --overwrite
    assert release_ops.main(args + ["--dgs2-csv", str(done_csv)]) == 0
    done = json.loads((out / "release_20261209_outcome.json").read_text())
    assert done["dgs2_outcome"]["move_bp"] == -8.0


def test_attach_outcome_keeps_the_first_attached_outcome(tmp_path, store):
    out = tmp_path / "out"
    capture(out, store)
    done_csv = tmp_path / "done.csv"
    done_csv.write_text(CSV_DONE)
    release_ops.attach_outcome("2026-12-09", output_dir=out, dgs2_csv=done_csv)
    with pytest.raises(FileExistsError):
        release_ops.attach_outcome("2026-12-09", output_dir=out,
                                   dgs2_csv=done_csv)
    release_ops.attach_outcome("2026-12-09", output_dir=out, dgs2_csv=done_csv,
                               overwrite=True)


def test_attach_outcome_fires_the_preregistered_hike_flag(tmp_path, store):
    out = tmp_path / "out"
    capture(out, store, body=HIKE_BODY)
    hike_csv = tmp_path / "hike.csv"
    hike_csv.write_text(CSV_HIKE)
    result = release_ops.attach_outcome("2026-12-09", output_dir=out,
                                        dgs2_csv=hike_csv)
    assert result["decision"] == "hike" and result["net_hawk"] == 0
    assert result["dgs2_outcome"]["move_bp"] == 9.0
    assert result["disconfirming_flags"] == [
        "hike with net_hawk <= 0 while DGS2 rose > 5bp"]


def test_attach_outcome_notes_agreement_with_an_outcome_in_the_capture(
        tmp_path, store):
    out = tmp_path / "out"
    done_csv = tmp_path / "done.csv"
    done_csv.write_text(CSV_DONE)
    capture(out, store, dgs2_csv=done_csv)
    result = release_ops.attach_outcome("2026-12-09", output_dir=out,
                                        dgs2_csv=done_csv)
    assert result["capture_had_outcome"] == {"move_bp": -8.0, "agrees": True}


def test_attach_outcome_rejects_a_file_that_is_not_a_capture(tmp_path):
    (tmp_path / "release_20261209.json").write_text(
        json.dumps({"release_date": "20261209", "score": {"net_hawk": 1}}))
    with pytest.raises(ValueError, match="not a scored capture"):
        release_ops.attach_outcome("2026-12-09", output_dir=tmp_path,
                                   dgs2_csv=tmp_path / "unused.csv")


# --- fetching and parsing --------------------------------------------------------

def _fails(url):
    raise OSError("read timed out")


def test_fetch_bytes_falls_back_to_the_second_method():
    body, receipt = release_ops.fetch_bytes(
        "https://example.test/x", fetchers=(("urllib", _fails),
                                            ("curl", lambda u: b"ok")),
        sleep=lambda s: None)
    assert body == b"ok" and receipt["method"] == "curl"
    assert len(receipt["errors_before_success"]) == 1


def test_fetch_bytes_raises_after_every_attempt():
    sleeps = []
    with pytest.raises(RuntimeError, match="every fetch"):
        release_ops.fetch_bytes("https://example.test/x", attempts=2,
                                fetchers=(("urllib", _fails), ("curl", _fails)),
                                sleep=sleeps.append)
    assert sleeps == [5]


@pytest.mark.parametrize("header", ["observation_date", "DATE", "﻿DATE"])
def test_parse_fred_csv_accepts_either_date_header(header):
    values, missing = release_ops.parse_fred_csv(
        f"{header},DGS2\n2026-12-08,3.52\n2026-12-09,.\n", "DGS2")
    assert values == {"2026-12-08": 3.52} and missing == {"2026-12-09"}


@pytest.mark.parametrize("text", [
    "", "<html><body>Service Unavailable</body></html>",
    "observation_date,DGS10\n2026-12-08,4.10\n"])
def test_parse_fred_csv_rejects_anything_else(text):
    with pytest.raises(ValueError):
        release_ops.parse_fred_csv(text, "DGS2")


# --- preflight --------------------------------------------------------------------

def test_preflight_passes_offline_on_this_repo():
    report = release_ops.preflight()
    failed = [c for c in report["checks"] if c["required"] and c["ok"] is False]
    assert report["ok"] and not failed, failed
    names = {c["check"] for c in report["checks"]}
    assert {"freeze_gate", "hashed_files_use_lf", "extractor_reads_saved_pages",
            "decisions_reproduce", "diff_chain_reproduces",
            "stored_scores_reproduce", "dry_run_score_is_zero"} <= names


def test_line_ending_check_names_the_crlf_file(tmp_path):
    files = [*freeze_manifest.SOURCE_FILES, "lexicon_v1_frozen.json",
             "freeze_manifest_v1_hardening.json"]
    for name in files:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"x = 1\n")
    (tmp_path / "fedwatch/frozen_v1/lexicon.py").write_bytes(b"x = 1\r\n")
    ok, detail = release_ops.check_line_endings(tmp_path)
    assert ok is False
    assert detail["crlf_files"] == ["fedwatch/frozen_v1/lexicon.py"]


def _results():
    def load(name):
        return json.loads((RESULTS / name).read_text())
    return (load("statement_bodies_full.json"),
            load("decisions_full.json")["rows"],
            load("statement_diffs_full.json"), load("lexicon_analysis.json"))


def test_saved_page_check_catches_a_body_the_extractor_would_not_give():
    bodies = _results()[0]
    assert release_ops.check_saved_pages(bodies, RESULTS / "page_evidence")[0]
    bodies["20260617"] += " Extra sentence."
    ok, detail = release_ops.check_saved_pages(bodies, RESULTS / "page_evidence")
    assert ok is False and detail["20260617"] == "DIFFERS"


def test_score_check_catches_a_tampered_stored_score():
    _, decisions, diffs, analysis = _results()
    assert release_ops.check_stored_scores(diffs, decisions, analysis)[0]
    analysis["rows"][5]["net_hawk"] += 1
    ok, detail = release_ops.check_stored_scores(diffs, decisions, analysis)
    assert ok is False
    assert detail["frozen_score_mismatches"] == [analysis["rows"][5]["date"]]


def test_diff_chain_check_catches_an_edited_body():
    bodies, _, diffs, _ = _results()
    assert release_ops.check_diff_chain(bodies, diffs)[0]
    bodies["20230201"] = bodies["20230201"].replace("inflation", "prices", 1)
    ok, detail = release_ops.check_diff_chain(bodies, diffs)
    assert ok is False and "20230201" in detail["diff_mismatches"]


def test_decision_check_catches_a_wrong_stored_decision():
    bodies, decisions, _, _ = _results()
    assert release_ops.check_decisions(bodies, decisions)[0]
    row = next(r for r in decisions if r["date"] == "20261028")
    row["decision"] = "hike"
    ok, detail = release_ops.check_decisions(bodies, decisions)
    assert ok is False and detail["mismatches"][0]["date"] == "20261028"


def test_live_preflight_with_injected_fetchers():
    bodies = _results()[0]

    def fed_page(url):
        assert url.endswith("monetary20261028a.htm")
        return page(bodies["20261028"]), {"method": "fake"}

    csv_bytes = CSV_DONE.encode()
    report = release_ops.preflight(
        live=True, fetch=fed_page,
        fred_fetchers=(("urllib", lambda u: csv_bytes), ("curl", _fails)))
    by_name = {c["check"]: c for c in report["checks"]}
    assert by_name["live_prev_statement_matches_store"]["ok"] is True
    assert by_name["live_fred_urllib"]["ok"] is True
    assert by_name["live_fred_curl"]["ok"] is False  # a note, not a failure
    assert by_name["live_fred_reachable"]["ok"] is True
    assert report["ok"] is True

    report = release_ops.preflight(
        live=True, fetch=fed_page,
        fred_fetchers=(("urllib", _fails), ("curl", _fails)))
    assert report["ok"] is False and report["failed"] == ["live_fred_reachable"]


def test_cli_preflight_prints_a_verdict(capsys):
    assert release_ops.main(["preflight"]) == 0
    assert "READY" in capsys.readouterr().out
