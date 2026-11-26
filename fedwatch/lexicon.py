"""Directional hawk/dove lexicon scoring of statement diffs.

The magnitude metrics in surprise.py answer "how much did the language
change". This module asks the directional question: did the change add
hawkish or dovish words, and does that direction track the same-day 2y
Treasury move?

Lexicon provenance (freeze-before-compute discipline, NOT
a priori preregistration - the 2015-2026 sample was fully observed
before this list was written): the lists below are a compact
first-pass lexicon in the style of standard central-bank-communication
net-hawkishness measures (hawk terms minus dove terms; genre references:
Hansen & McMahon 2016, Apel & Blix Grimaldi). They were FIXED ON
2026-11-25 BEFORE any lexicon correlation was computed and are NOT tuned
to this sample. One lexicon choice; a second independent list would be a
robustness check, not an update to this one.

Scoring: only CHANGED words count (insert/replace-new add; delete/
replace-old remove). net_hawk = (hawk added - hawk removed) - (dove
added - dove removed). Matching is left-anchored word-prefix, so
"disinflation" never matches the "inflat" stem and "decrease" never
matches "ease".

Same limits as surprise.py, verbatim in spirit: groups split by decision
type are RETROSPECTIVE ASSOCIATIONS, not isolation of a language effect;
the decision itself confounds hikes/cuts; same-day moves include non-FOMC
news; small decision groups across multiple policy cycles; NOT evidence of predictive value. Pure
functions are offline-tested; file IO is CLI-only.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from .surprise import STRUCTURAL_BREAK, pearson, spearman

# Retrospective lexicon (fixed before its correlations; see docstring). Left-anchored
# prefixes: \bstem matches word-initial occurrences only.
HAWK_STEMS = (
    "inflat", "elevated", "tighten", "restrictive", "overheat", "robust",
    "strong", "solid", "strengthen", "accelerat", "persistent",
    "upside risk", "vigilant", "wage pressure", "firming",
)
DOVE_STEMS = (
    "disinflat", "deflat", "slack", "soften", "moderat", "ease",
    "downside risk", "weak", "slow", "subdued", "transitory",
    "accommodat", "patient", "gradual", "cooling", "diminish",
    "below 2 percent",
)


def _count_stems(text: str, stems: Sequence[str]) -> int:
    text = text.lower()
    total = 0
    for stem in stems:
        total += len(re.findall(r"\b" + re.escape(stem), text))
    return total


def score_changes(changes: Sequence[Mapping[str, str]]) -> dict[str, int]:
    """Net hawkish shift of one consecutive-statement diff.

    insert/replace contribute their new text as added and their old text
    (replace only) as removed; delete contributes old text as removed.
    """
    added = " ".join(c.get("new", "") for c in changes
                     if c.get("op") in ("insert", "replace"))
    removed = " ".join(c.get("old", "") for c in changes
                       if c.get("op") in ("delete", "replace"))
    hawk_a, hawk_r = _count_stems(added, HAWK_STEMS), _count_stems(removed, HAWK_STEMS)
    dove_a, dove_r = _count_stems(added, DOVE_STEMS), _count_stems(removed, DOVE_STEMS)
    return {"hawk_added": hawk_a, "hawk_removed": hawk_r,
            "dove_added": dove_a, "dove_removed": dove_r,
            "net_hawk": (hawk_a - hawk_r) - (dove_a - dove_r)}


def analyze(diffs: Sequence[Mapping[str, Any]],
            decisions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Join lexicon scores with decisions/moves and correlate per group."""
    by_date = {d["date"]: d for d in decisions}
    rows = []
    for pair in diffs:
        dec = by_date.get(pair["to"])
        if dec is None:
            continue
        sc = score_changes(pair.get("changes", []))
        rows.append({
            "date": pair["to"], "from": pair["from"],
            "decision": dec["decision"],
            "dgs2_change_bp": dec["dgs2_change_bp"],
            "era": "decision_only" if pair["to"] >= STRUCTURAL_BREAK else "full",
            **sc,
        })
    groups: dict[str, Any] = {}
    full = [r for r in rows if r["era"] == "full"]
    for decision in ("hold", "hike", "cut"):
        grp = [r for r in full if r["decision"] == decision]
        xs = [r["net_hawk"] for r in grp]
        ys = [r["dgs2_change_bp"] for r in grp]
        groups[decision] = {
            "n": len(grp),
            "pearson": pearson(xs, ys),
            "spearman": spearman(xs, ys),
            "mean_abs_net_hawk": round(sum(abs(x) for x in xs) / len(xs), 2) if xs else None,
        }
    extremes = sorted(full, key=lambda r: abs(r["net_hawk"]), reverse=True)[:5]
    return {
        "lexicon": {"hawk_stems": list(HAWK_STEMS), "dove_stems": list(DOVE_STEMS),
                    "provenance": "first-pass list fixed 2026-11-25 before "
                                  "computing any of its own correlations; not "
                                  "tuned to them. NOT a priori preregistration: "
                                  "the sample was observed before the list was "
                                  "written"},
        "caveats": "Retrospective associations by decision type, not "
                   "isolation of a language effect; decision confounds "
                   "hikes/cuts; same-day moves include non-FOMC news; "
                   "small decision groups across multiple policy cycles; decision-only era (2026-06-17+) "
                   "excluded from groups (near-total replacements would "
                   "dominate word counts); NOT evidence of predictive "
                   "value.",
        "n_rows": len(rows),
        "n_decision_only_excluded": sum(1 for r in rows if r["era"] == "decision_only"),
        "groups": groups,
        "largest_shifts": extremes,
        "rows": rows,
    }


def groups_with_new_point(analysis: Mapping[str, Any], new_row: Mapping[str, Any],
                          group: str | None = None) -> dict[str, Any]:
    """Recompute one decision group's correlations WITH a post-freeze
    release row added (protocol: 'group correlations updated with the new
    point, flagged post-freeze'). The v1 groups are unchanged; the updated
    numbers are returned separately labeled. new_row needs date, decision,
    dgs2_change_bp, net_hawk. Decision-only-era rows are word-count
    dominated by near-total replacements, so the update is descriptive
    only."""
    grp = (group or new_row["decision"])
    rows = [r for r in analysis["rows"]
            if r["era"] == "full" and r["decision"] == grp]
    xs = [r["net_hawk"] for r in rows] + [new_row["net_hawk"]]
    ys = [r["dgs2_change_bp"] for r in rows] + [new_row["dgs2_change_bp"]]
    return {"group": grp, "n_before": len(rows), "n_after": len(xs),
            "pearson_after": pearson(xs, ys),
            "spearman_after": spearman(xs, ys),
            "label": "post-freeze point added; decision-only era; "
                     "descriptive, does not rewrite v1 group stats"}


def run_offline(results_dir: Path | str, output_dir: Path | str) -> dict[str, Any]:
    """Recompute from the saved diff/decision JSONs; no network."""
    results_dir = Path(results_dir)
    diffs = json.loads((results_dir / "statement_diffs_full.json").read_text())
    decisions = json.loads((results_dir / "decisions_full.json").read_text())["rows"]
    out = analyze(diffs, decisions)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "lexicon_analysis.json").write_text(json.dumps(out, indent=2))
    return out


def main(argv: Sequence[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", default="results")
    parser.add_argument("--output-dir", default="results")
    args = parser.parse_args(argv)
    out = run_offline(args.results_dir, args.output_dir)
    for dec, g in out["groups"].items():
        print(f"{dec}: n={g['n']} pearson={g['pearson']} spearman={g['spearman']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
