from fedwatch.decisions import parse_decision


def test_standard_hike():
    body = "The Committee decided to raise the target range for the federal funds rate to 3-3/4 to 4 percent."
    assert parse_decision(body)["decision"] == "hike"


def test_by_amount_cut():
    body = "decided to lower the target range for the federal funds rate by 1/2 percentage point, to 1 to 1-1/4 percent."
    d = parse_decision(body)
    assert d["decision"] == "cut"
    assert d["target_range_text"] == "to 1 to 1-1/4"


def test_keep_is_hold():
    body = "The Committee decided to keep the target range for the federal funds rate at 0 to 1/4 percent."
    assert parse_decision(body)["decision"] == "hold"


def test_2015_reaffirm_is_hold():
    body = "the Committee today reaffirmed its view that the current 0 to 1/4 percent target range remains appropriate."
    assert parse_decision(body)["decision"] == "hold"


def test_decided_today_variant():
    body = "the Federal Open Market Committee decided today to lower the target range for the federal funds rate by 1/2 percentage point, to 1 to 1-1/4 percent."
    assert parse_decision(body)["decision"] == "cut"


def test_non_rate_release_unknown():
    body = "The Federal Reserve on Tuesday announced the establishment of a temporary repurchase agreement facility."
    assert parse_decision(body)["decision"] == "unknown"
