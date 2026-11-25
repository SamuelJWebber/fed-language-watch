"""Language-change magnitude vs market-move size, split by decision type.

Question: does the SIZE of statement language change track the SIZE of the
same-day 2y Treasury move? Groups are split by decision type. The holds
group is a RETROSPECTIVE ASSOCIATION within unchanged rate decisions, not
an isolation of the language effect: a hold can itself surprise markets,
and same-day yields also move on guidance changes, press-conference
remarks and non-Fed news, none of which this controls for. Within
hikes/cuts the move additionally mixes in the decision surprise.

Language magnitude for the statement on date D = 1 - similarity of the
consecutive-statement diff ending at D (scheduled statements only; the
2026-06-17+ decision-only era is flagged, since near-total replacements
would dominate the magnitude scale).

Exploratory single-factor analysis over one regime; small n; NOT evidence
of predictive value. Pure functions are offline-tested; file IO is CLI-only.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

STRUCTURAL_BREAK = "20260617"  # decision-only statement era begins


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx == 0 or vy == 0:
        return None
    return round(cov / math.sqrt(vx * vy), 3)


def _ranks(xs: Sequence[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        mean_rank = (i + j) / 2.0 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = mean_rank
        i = j + 1
    return ranks


def spearman(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) < 3:
        return None
    return pearson(_ranks(xs), _ranks(ys))


def build_rows(diffs: Sequence[Mapping[str, Any]],
               decisions: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Join diff pairs (language magnitude at 'to' date) with decision rows."""
    move_by_date = {d["date"]: d for d in decisions}
    rows: list[dict[str, Any]] = []
    for diff in diffs:
        dec = move_by_date.get(diff["to"])
        if dec is None or dec.get("dgs2_change_bp") is None:
            continue
        rows.append({
            "date": diff["to"],
            "decision": dec["decision"],
            "language_change": round(1.0 - float(diff["similarity"]), 4),
            "change_blocks": diff["n_change_blocks"],
            "abs_move_bp": abs(dec["dgs2_change_bp"]),
            "era": "decision_only" if diff["to"] >= STRUCTURAL_BREAK else "full_statement",
        })
    return rows


def analyze(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for group in ("hold", "hike", "cut"):
        for era in ("full_statement", "decision_only"):
            sel = [r for r in rows if r["decision"] == group and r["era"] == era]
            xs = [r["language_change"] for r in sel]
            ys = [r["abs_move_bp"] for r in sel]
            out[f"{group}|{era}"] = {
                "n": len(sel),
                "pearson_r": pearson(xs, ys),
                "spearman_r": spearman(xs, ys),
            }
    return out


def main() -> int:
    here = Path(__file__).resolve().parent.parent
    diffs = json.loads((here / "results/statement_diffs_full.json").read_text())
    decisions = json.loads((here / "results/decisions_full.json").read_text())["rows"]
    rows = build_rows(diffs, decisions)
    result = {
        "method": "language_change = 1 - consecutive-scheduled-statement similarity; "
                  "abs_move_bp = |close-to-close DGS2| on release day; "
                  "exploratory single-factor, one regime, small n; "
                  "has NOT established predictive value",
        "n_pairs": len(rows),
        "groups": analyze(rows),
        "rows": rows,
    }
    out = here / "results/surprise_analysis.json"
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for k, v in sorted(result["groups"].items()):
        print(f"{k:<28} n={v['n']:<3} pearson={v['pearson_r']} spearman={v['spearman_r']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
