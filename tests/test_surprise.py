from fedwatch.surprise import analyze, build_rows, pearson, spearman


def test_pearson_perfect_and_flat():
    assert pearson([1, 2, 3], [2, 4, 6]) == 1.0
    assert pearson([1, 2, 3], [-2, -4, -6]) == -1.0
    assert pearson([1, 1, 1], [1, 2, 3]) is None  # zero variance
    assert pearson([1, 2], [1, 2]) is None  # too few points


def test_spearman_monotone_and_ties():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == 1.0
    # ties get mean ranks: [1,1,2] vs [5,6,7] ranks x=[1.5,1.5,3], y=[1,2,3]
    r = spearman([1, 1, 2], [5, 6, 7])
    assert r is not None and 0 < r < 1


def test_build_rows_joins_and_flags_era():
    diffs = [
        {"from": "20260129", "to": "20260318", "similarity": 0.9, "n_change_blocks": 5},
        {"from": "20260617", "to": "20260729", "similarity": 0.3, "n_change_blocks": 40},
        {"from": "20260101", "to": "20260129", "similarity": 0.95, "n_change_blocks": 2},
    ]
    decisions = [
        {"date": "20260318", "decision": "hold", "dgs2_change_bp": -4.0},
        {"date": "20260729", "decision": "hold", "dgs2_change_bp": 7.5},
        {"date": "20260129", "decision": "hike", "dgs2_change_bp": None},  # no move: excluded
    ]
    rows = build_rows(diffs, decisions)
    assert len(rows) == 2
    assert rows[0]["language_change"] == 0.1 and rows[0]["abs_move_bp"] == 4.0
    assert rows[0]["era"] == "full_statement"
    assert rows[1]["era"] == "decision_only"


def test_analyze_groups():
    rows = [
        {"decision": "hold", "era": "full_statement", "language_change": x / 10,
         "abs_move_bp": y, "change_blocks": 1, "date": "20260101"}
        for x, y in [(1, 2), (2, 4), (3, 6), (4, 8)]
    ]
    out = analyze(rows)
    assert out["hold|full_statement"]["n"] == 4
    assert out["hold|full_statement"]["pearson_r"] == 1.0
    assert out["hike|full_statement"]["n"] == 0
    assert out["hold|decision_only"]["n"] == 0


def test_word_set_strips_stopwords_and_case():
    from fedwatch.surprise import word_set
    assert word_set("The Committee AND the Committee") == frozenset({"committee"})


def test_jaccard_bounds_and_identity():
    from fedwatch.surprise import jaccard, word_set
    a = word_set("inflation remains elevated")
    assert jaccard(a, a) == 1.0
    assert jaccard(a, frozenset()) == 0.0
    assert jaccard(frozenset(), frozenset()) == 1.0


def test_jaccard_change_direction():
    from fedwatch.surprise import jaccard_change
    same = jaccard_change("policy stance remains appropriate",
                          "policy stance remains appropriate")
    diff = jaccard_change("policy stance remains appropriate",
                          "labor market cooled sharply")
    assert same == 0.0 and diff > same


def test_add_jaccard_magnitude_fills_rows():
    from fedwatch.surprise import add_jaccard_magnitude
    diffs = [{"from": "20250101", "to": "20250201"}]
    bodies = {"20250101": "alpha beta gamma", "20250201": "alpha beta delta"}
    rows = [{"date": "20250201"}]
    add_jaccard_magnitude(rows, diffs, bodies)
    assert 0.0 < rows[0]["language_change_jaccard"] < 1.0


def test_next_trading_day_and_move():
    from fedwatch.market import next_trading_day, close_to_close_move
    series = {"2026-11-20": 4.0, "2026-11-23": 4.05, "2026-11-24": 4.10}
    assert next_trading_day(series, "2026-11-21") == "2026-11-23"
    assert next_trading_day(series, "2026-11-24") == "2026-11-24"
    assert close_to_close_move(series, "2026-11-23") == 5.0
    assert close_to_close_move(series, "2026-11-21") is None


def test_add_dgs10_and_move_metric():
    from fedwatch.surprise import add_dgs10, analyze_move_metric
    rows = [{"date": "20250101", "decision": "hold", "era": "full_statement",
             "language_change": 0.1, "abs_move_bp": 4.0},
            {"date": "20250201", "decision": "hold", "era": "full_statement",
             "language_change": 0.2, "abs_move_bp": 8.0}]
    add_dgs10(rows, [{"date": "20250101", "dgs10_change_bp": -3.0},
                     {"date": "20250201", "dgs10_change_bp": 6.0}])
    assert rows[0]["abs_move_bp_dgs10"] == 3.0
    out = analyze_move_metric(rows, "abs_move_bp_dgs10")
    assert out["hold|full_statement"]["n"] == 2
