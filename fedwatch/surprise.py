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


_STOPWORDS = frozenset(
    "the a an and or of to in for on at by with from as is are was were be "
    "been it its this that these those".split())


def word_set(text: str) -> frozenset[str]:
    """Lowercased alphabetic content words (stopwords removed)."""
    return frozenset(
        w for w in ("".join(c if c.isalpha() else " " for c in text.lower())).split()
        if w not in _STOPWORDS)


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    """Set-overlap similarity in [0, 1]; 1.0 when both are empty."""
    if not a and not b:
        return 1.0
    union = a | b
    return len(a & b) / len(union) if union else 1.0


def jaccard_change(old_body: str, new_body: str) -> float:
    """Alternative language magnitude: 1 - word-set Jaccard similarity."""
    return round(1.0 - jaccard(word_set(old_body), word_set(new_body)), 4)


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


def add_jaccard_magnitude(rows: list[dict[str, Any]],
                          diffs: Sequence[Mapping[str, Any]],
                          bodies: Mapping[str, str]) -> None:
    """Attach the word-set Jaccard magnitude to each row (robustness check)."""
    prev_by_to = {d["to"]: d["from"] for d in diffs}
    for r in rows:
        prev = prev_by_to.get(r["date"])
        if prev and prev in bodies and r["date"] in bodies:
            r["language_change_jaccard"] = jaccard_change(bodies[prev],
                                                          bodies[r["date"]])


def add_dgs10(rows: list[dict[str, Any]],
              decisions_dgs10: Sequence[Mapping[str, Any]]) -> None:
    """Attach |DGS10 close-to-close move| to each row (tenor robustness)."""
    by_date = {d["date"]: d for d in decisions_dgs10}
    for r in rows:
        d = by_date.get(r["date"])
        if d and d.get("dgs10_change_bp") is not None:
            r["abs_move_bp_dgs10"] = abs(d["dgs10_change_bp"])


def analyze_move_metric(rows: Sequence[Mapping[str, Any]],
                        move_key: str) -> dict[str, Any]:
    """Group stats of language_change vs an arbitrary move column."""
    out: dict[str, Any] = {}
    for group in ("hold", "hike", "cut"):
        for era in ("full_statement", "decision_only"):
            sel = [r for r in rows if r["decision"] == group
                   and r["era"] == era and r.get(move_key) is not None]
            xs = [r["language_change"] for r in sel]
            ys = [r[move_key] for r in sel]
            out[f"{group}|{era}"] = {
                "n": len(sel),
                "pearson_r": pearson(xs, ys),
                "spearman_r": spearman(xs, ys),
            }
    return out


def analyze_metric(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for group in ("hold", "hike", "cut"):
        for era in ("full_statement", "decision_only"):
            sel = [r for r in rows if r["decision"] == group
                   and r["era"] == era and r.get(key) is not None]
            xs = [r[key] for r in sel]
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
    bodies = json.loads((here / "results/statement_bodies_full.json").read_text())
    add_jaccard_magnitude(rows, diffs, bodies)
    robustness = {
        "question": "do the group patterns replicate under a different "
                    "language-magnitude metric (word-set Jaccard vs "
                    "SequenceMatcher ratio)?",
        "metric_sequence_matcher": analyze_metric(rows, "language_change"),
        "metric_word_jaccard": analyze_metric(rows, "language_change_jaccard"),
        "caveat": "same retrospective-association limits as the primary "
                  "analysis; two correlated metrics over the same small "
                  "sample, not independent confirmation",
    }
    (here / "results/surprise_robustness.json").write_text(
        json.dumps(robustness, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    dgs10_path = here / "results/decisions_full_dgs10.json"
    if dgs10_path.exists():
        add_dgs10(rows, json.loads(dgs10_path.read_text())["rows"])
        tenor = {
            "question": "does the tenor of the yield move (2y vs 10y) change "
                        "the group patterns?",
            "dgs2": analyze_move_metric(rows, "abs_move_bp"),
            "dgs10": analyze_move_metric(rows, "abs_move_bp_dgs10"),
            "caveat": "same retrospective-association limits; 2y and 10y "
                      "moves on the same day are correlated, so tenors are "
                      "not independent samples",
        }
        (here / "results/surprise_tenor_robustness.json").write_text(
            json.dumps(tenor, indent=2, sort_keys=True) + "\n", encoding="utf-8")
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
