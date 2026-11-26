# PROPOSED addendum to the 2026-12-09 prospective protocol (NOT in force)

Status: proposal only, drafted 2026-11-26 in response to independent audit
finding F4. The frozen protocol (docs/prospective-protocol-2026-12-09.md,
commits b4db603/7e7eb3c) is UNCHANGED. This addendum takes effect only if
Sam explicitly adopts it before the statement drops; otherwise it is a
recorded interpretation note.

## The problem

The December meeting is a December meeting: the base case is a HOLD. The
hike-era association the lexicon tracks (net_hawk vs signed 2y move,
r=0.435 n=20) was measured almost entirely on statements that RAISED the
rate. In the full-era hold sample (n=60), net_hawk >= +3 occurred only 3
times, and the decision-only era (2026-06-17+) has seen net_hawk only in
-3..+1. A December hold therefore lands in a region where the frozen
score has almost no support: it cannot confirm the hike-era pattern, and
"no disconfirming flag fired" would say very little.

## Proposed statement (to add to the protocol if adopted)

1. A hold outcome on 2026-12-09 is, up front, NON-INFORMATIVE about the
   hike-era association: the frozen disconfirming patterns are
   asymmetric and mostly live in hike/cut space. We will say so in the
   release-day report rather than implying a hold validated anything.
2. A hold CAN still disconfirm via the frozen pattern already registered
   ("hold with net_hawk >= +3 while DGS2 fell > 5bp") - that stays.
3. Supplementary EXPLORATORY rule (post-freeze, flagged as such, never
   rewriting v1): for the short decision-only format, also record the
   raw added/removed stem counts (not just net), because with near-total
   replacements the net can hide a full vocabulary turnover. Descriptive
   only.

## What this does NOT do

- No change to frozen stems, thresholds, scoring, or disconfirming
  patterns.
- No retuning to any observed 2026-12-09 outcome (the statement does not
  exist yet at proposal time).
- No new significance language: the permutation checks stay marginal
  (hike signed-2y p=0.055), and nothing here upgrades them.
