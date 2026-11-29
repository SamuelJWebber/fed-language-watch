"""Audit-followup reconciliation of the directional lexicon claims.

Independent audit (2026-11-26) found three wording problems in the v1
lexicon claims. This module recomputes each from the saved diffs and the
saved DGS10 decisions file - no network:

1. signed-DGS10 row: the original tenor-robustness check scored |move|
   at the 10y, but the LEXICON table is signed-move; the like-for-like
   tenor check is signed net_hawk vs signed DGS10 change.
2. sub-era split: "20 hikes in one regime" was wrong - the 20 hikes are
   9 in 2015-2018 and 11 in 2022-2023; report both sub-eras.
3. permutation p-values for the hike-group correlations (20k shuffles,
   seed 1), because n=20 correlations need a randomization check.

Retrospective and exploratory, same limits as lexicon.py.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from .lexicon import STRUCTURAL_BREAK, score_changes
from .surprise import pearson, spearman
import math

def raw_pearson(xs, ys):
    mx, my = sum(xs)/len(xs), sum(ys)/len(ys)
    a, b = [x-mx for x in xs], [y-my for y in ys]
    return sum(x*y for x,y in zip(a,b))/math.sqrt(sum(x*x for x in a)*sum(y*y for y in b))

def ranks(xs):
    return [1 + sum(v < x for v in xs) + (sum(v == x for v in xs)-1)/2 for x in xs]


RESULTS = Path(__file__).resolve().parent.parent / "results"

# A shuffle whose |r| equals the observed |r| exactly (common here: net_hawk
# takes a few integer values, so many shuffles tie) can still compute a few
# units in the last place below it. A bare >= then drops some ties, and
# which ones depends on the Python version: 3.12 changed sum() of floats to
# compensated summation. With the same seed the hike 2y count was 1,100 on
# Python 3.11 and 1,102 on 3.13 (p 0.0550 vs 0.0551). Anything within
# TIE_TOL of the observed statistic counts as at least as extreme, the
# usual >= convention, so the count no longer depends on rounding.
TIE_TOL = 1e-12


def at_least_as_extreme(stat: float, observed: float) -> bool:
    return abs(stat) >= abs(observed) - TIE_TOL


def permutation_p(xs: list[float], ys: list[float],
                  n_perm: int = 20000, seed: int = 1) -> dict:
    """Two-sided permutation p for |pearson| and |spearman|. Ties with the
    observed statistic count as at least as extreme (see TIE_TOL). The
    reported r values are rounded to 12 decimals so the output file does
    not change in the last float digit between Python versions."""
    r_obs = raw_pearson(xs, ys)
    rx, ry = ranks(xs), ranks(ys)
    s_obs = raw_pearson(rx, ry)
    rng = random.Random(seed)
    cnt_r = cnt_s = 0
    for _ in range(n_perm):
        sh = ys[:]
        rng.shuffle(sh)
        if at_least_as_extreme(raw_pearson(xs, sh), r_obs):
            cnt_r += 1
        if at_least_as_extreme(raw_pearson(rx, ranks(sh)), s_obs):
            cnt_s += 1
    return {"pearson": round(r_obs, 12),
            "pearson_perm_p": round((cnt_r+1) / (n_perm+1), 4),
            "spearman": round(s_obs, 12),
            "spearman_perm_p": round((cnt_s+1) / (n_perm+1), 4),
            "n_perm": n_perm, "seed": seed,
            "ties": "counted as at least as extreme (tolerance 1e-12)"}


def run_offline(results_dir: Path | str = RESULTS,
                output_dir: Path | str = RESULTS) -> dict:
    results_dir = Path(results_dir)
    diffs = json.loads((results_dir / "statement_diffs_full.json").read_text())
    dec = json.loads((results_dir / "decisions_full_dgs10.json").read_text())["rows"]
    by_date = {d["date"]: d for d in dec}
    rows = []
    for pair in diffs:
        d = by_date.get(pair["to"])
        if d is None or pair["to"] >= STRUCTURAL_BREAK:
            continue
        rows.append({"date": pair["to"], "decision": d["decision"],
                     "dgs2_change_bp": d["dgs2_change_bp"],
                     "dgs10_change_bp": d["dgs10_change_bp"],
                     "net_hawk": score_changes(pair.get("changes", []))["net_hawk"]})

    hikes = [r for r in rows if r["decision"] == "hike"]
    out: dict = {"basis": "signed net_hawk vs signed same-day yield change; "
                          "retrospective, exploratory, small n; NOT "
                          "evidence of predictive value",
                 "hikes": {
        "n": len(hikes),
        "signed_2y": permutation_p([r["net_hawk"] for r in hikes],
                                   [r["dgs2_change_bp"] for r in hikes]),
        "signed_10y": permutation_p([r["net_hawk"] for r in hikes],
                                    [r["dgs10_change_bp"] for r in hikes]),
        "sub_eras": {}}}
    for label, lo, hi in (("2015-2018", "20150101", "20191231"),
                          ("2022-2023", "20220101", "20231231")):
        sub = [r for r in hikes if lo <= r["date"] <= hi]
        if len(sub) >= 3:
            out["hikes"]["sub_eras"][label] = {
                "n": len(sub),
                "signed_2y_pearson": pearson([r["net_hawk"] for r in sub],
                                             [r["dgs2_change_bp"] for r in sub]),
                "signed_2y_spearman": spearman([r["net_hawk"] for r in sub],
                                               [r["dgs2_change_bp"] for r in sub]),
                "signed_10y_pearson": pearson([r["net_hawk"] for r in sub],
                                              [r["dgs10_change_bp"] for r in sub])}
        else:
            out["hikes"]["sub_eras"][label] = {"n": len(sub)}
    path = Path(output_dir) / "lexicon_reconciliation_2026-11-26.json"
    path.write_text(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    print(json.dumps(run_offline(), indent=2))
