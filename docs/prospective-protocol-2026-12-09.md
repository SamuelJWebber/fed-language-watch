# Prospective scoring protocol: FOMC statement of 2026-12-09

Frozen 2026-11-25, before the 2026-12-09 statement exists. This converts
the retrospective lexicon work (README, 2026-11-25) into a prospective
rule set: everything below is fixed now, and the December statement gets
scored by exactly these rules. The next scheduled meeting is December
8-9, 2026 (statement on the 9th, SEP meeting), per
federalreserve.gov/monetarypolicy/fomccalendars.htm (checked 2026-11-25).

## Frozen components

1. **Lexicon**: `fedwatch/lexicon.py` HAWK_STEMS / DOVE_STEMS exactly as
   committed 2026-11-25 (see git history; the full stem lists are also
   embedded in results/lexicon_analysis.json under "lexicon").
2. **Matching**: left-anchored stem match, case-insensitive, word
   boundaries; "disinflation" never matches "inflat", "decrease" never
   matches "ease".
3. **Score**: on the word-level diff vs the 2026-10-28 statement,
   net_hawk = (hawk added - hawk removed) - (dove added - dove removed).
   Only changed words are scored; unchanged text contributes nothing.
4. **Decision**: read from the statement itself (target-range action:
   hold / hike / cut), as in results/decisions_full.json.
5. **Outcome**: same-day change in the 2-year Treasury constant-maturity
   yield (DGS2), statement day vs prior trading day; if the statement
   lands on a non-trading day, map to the next trading day and flag it,
   as in the existing pipeline.
6. **Era handling**: both the 2026-10-28 and 2026-12-09 statements are
   post-format-change (short, decision-only era), so the diff is
   like-for-like; the 2026-06-17 cross-format pair stays excluded from
   group stats. If the statement format changes again, this pair is
   excluded the same way and the exclusion is reported.

## What will be reported when the statement lands

- net_hawk for the 2026-12-09 vs 2026-10-28 diff, with the matched
  words listed;
- the decision and the same-day DGS2 move;
- the new point placed against the retrospective scatter
  (results/lexicon_analysis.json);
- group correlations updated with the new point included, flagged as
  post-freeze accumulation. One new observation is descriptive only; no
  significance claims will be drawn from it.

## Pre-registered disconfirming patterns

The retrospective hike-era association (positive net_hawk shifts paired
with positive 2y moves, n=20) is the claim most exposed to the new data
point. It is WEAKENED if December shows direction inconsistency, e.g.:

- a hike with net_hawk <= 0 while DGS2 rises more than 5bp, or
- a hold with net_hawk >= +3 while DGS2 falls more than 5bp, or
- a cut with net_hawk >= +2.

A single inconsistent point does not refute anything (one regime, small
n, decision confound all still apply); it is reported as evidence
against direction consistency, not as a verdict.

## Lock rules

- No lexicon edits after this commit may apply to the December score.
  If December's statement uses phrasing the lexicon misses, the edit
  must be committed before the statement day's market close is
  observed; otherwise the new phrasing scores as neutral for this
  release and the edit applies from the next release onward.
- Any change to matching, scoring, decision or outcome rules after this
  commit voids this protocol for December; the change and the reason
  are reported, and scoring falls back to descriptive.
- Scoring command (after the statement and DGS2 are saved):
  `PYTHONPATH=. python3 -m fedwatch.lexicon` (recomputes from saved
  diffs/decisions; the new rows are added by the existing ingest).
