# fed-language-watch

Tracks what the FOMC *says*, not just what it does: fetches each statement,
diffs it word-for-word against the previous one, and (next step) scores the
changes on a hawk/dove lexicon and tests them against real 2-year Treasury
yield moves (FRED DGS2, keyless CSV).

Proven on live data 2026-11-24: Sep 16 -> Oct 28, 2026 diff recovered the rate
change (raise 1/4pt -> maintain), the growth upgrade (solid -> strong) and two
new hawkish dissents. See results/statement_diffs.json after a live run.

    PYTHONPATH=. python -m fedwatch.statements --live --n-recent 4
    PYTHONPATH=. python -m pytest tests/   # offline, fixture-based

## Market merge (added 2026-11-24)

DGS2 close-to-close on statement days (2pm ET release; caveat: includes all
non-FOMC news of the day, 3-meeting sample):

| meeting | action | DGS2 move |
|---|---|---|
| 2026-07-29 | maintain 3.50-3.75%, 3 hawkish dissents | -4.0 bp |
| 2026-09-16 | unanimous +25bp to 3.75-4.00% | +7.0 bp |
| 2026-10-28 | maintain, 2 hawkish dissents (Cook, Hammack) | -3.0 bp |

Reads as a sanity check, not a result: the unanimous hike sold off 2s (+7bp),
while the two hold-meetings with hawkish dissents saw small rallies.

## Full history (added 2026-11-24, second run)

`python3 -m fedwatch.statements --live --history-from 2015` now diffs every
consecutive FOMC statement pair since 2015 (94 pairs, results/statement_diffs_full.json).
Body extraction covers five statement eras via START_ANCHORS; six non-rate
releases are excluded by design (2019-10-11 balance-sheet notice, 2020-03-03/23/31
emergency actions, 2020-08-27 and 2025-08-22 framework revisions).
results/history_merged.json joins each statement date with its close-to-close
DGS2 move (same caveat as before: daily move includes all non-FOMC news).

First reads (n=93 merged rows, corr(1-similarity, |move|) = 0.12):
- Biggest single-day moves: 2023-12-13 -27bp (pivot hint, sim 0.976),
  2022-06-15 -25bp (75bp hike day), 2023-03-22 -21bp (SVB week).
- Structural break found by the differ: from 2026-06-17 the FOMC switched to
  short decision-only statements (~750-1000 chars vs ~2150 before). The June
  2026 similarity of 0.10 is a real format change, not an extraction artifact
  (verified by reading the page). That day moved +15bp.

## Methodology (updated 2026-11-24, third run)

- Inclusion: all 101 FOMC press releases since 2015-01-01 with extractable
  bodies; zero skipped. Distinct counts: 101 unique release dates
  (94 scheduled statements + 7 non-scheduled releases), 93 consecutive
  scheduled-statement diff pairs, 101 decision rows, 101 market-move
  observations (one per release, weekend releases mapped to next trading
  day). The 7 non-scheduled releases (listed in
  statements.NON_SCHEDULED with per-release labels) are INCLUDED in
  decision/move analysis - an emergency cut is still a rate action - and
  excluded only from the consecutive-statement language diff chain, which
  compares the 94 scheduled statements (93 pairs), because mixing release formats would
  distort language metrics.
- Decisions (fedwatch/decisions.py): parsed from the decision sentence across
  all era phrasings (decided to maintain/raise/lower/keep, "decided today",
  by-X-percentage-point, 2015-era reaffirmed-range). Result: 64 holds,
  21 hikes, 11 cuts, 5 unknown (exactly the 5 non-rate releases).
- Moves: close-to-close DGS2 on the release day; releases on non-trading days
  (Sunday 2020-03-15) use the next trading day, flagged in move_basis. Daily
  moves include all non-FOMC news of the day.
- Structural break: from 2026-06-17 statements switch to a compressed
  format (decision sentence plus brief context paragraphs; the classic
  outlook/goals/guidance/assessment/voting-detail paragraphs are gone).
  Verified against the LIVE Fed source on 2026-11-25 (04-29 full format vs
  06-17 compressed format), in addition to the original pages preserved in
  results/page_evidence/ (2026-04-29/06-17/07-29, saved BEFORE the claim
  was first made); the low similarity score is a genuine format change,
  not an extraction artifact.
- Exploratory correlations by decision type (language change vs |same-day 2y
  move|), now reproducible in fedwatch/surprise.py (results/surprise_analysis.json,
  supersedes earlier ad-hoc numbers - the era split and one unpaired hike
  shift them slightly): full-statement era - hold n=60 pearson=-0.149
  spearman=-0.088; hike n=20 pearson=0.213 spearman=0.44; cut n=9 pearson=-0.667
  (n too small to read). Decision-only era (2026-06-17+): hold n=3, hike n=1 -
  too few to say anything. The holds-only line is a retrospective association within
  unchanged rate decisions, NOT an isolation of the language effect: a hold
  can itself surprise, and same-day yields also move on guidance changes,
  press-conference remarks and non-Fed news, none of which this controls for.
  Within holds, larger language changes do NOT track larger moves in this
  sample. These are exploratory single-factor correlations per decision
  group: this analysis has NOT established any predictive value of
  language change for market moves. (2026-11-26 audit correction: an
  earlier wording here said "one regime each" - wrong for hikes, which
  span 2015-2018 and 2022-2023; see the lexicon section's sub-era
  split.)
- Metric robustness (results/surprise_robustness.json, 2026-11-25): the same
  groups re-scored with a word-set Jaccard magnitude instead of the
  SequenceMatcher ratio. The hold-era weak sample association persists (-0.217/-0.216 vs
  -0.149/-0.088) and the hike-era weak positive replicates (0.32/0.472 vs
  0.213/0.44); the cut-era negative does NOT (weakens from -0.667 to
  -0.259 on n=9), so that line is metric-fragile and should not be
  emphasized. Two correlated metrics over the same small sample - not
  independent confirmation, same retrospective-association limits.
- Tenor robustness (results/surprise_tenor_robustness.json, 2026-11-25):
  DGS10 moves added to all 101 decision rows
  (results/decisions_full_dgs10.json; the stored DGS2 moves were first
  validated by exact recomputation from FRED, 0/101 mismatches). The
  hold-era weak sample association persists at the 10y (pearson=-0.12, spearman=0.022),
  but the hike-era weak positive does NOT (0.213/0.44 at 2y becomes
  -0.05/0.005 at 10y) - the one pattern worth watching is
  tenor-specific and therefore not robust. Tenors on the same day are
  correlated, so this is not an independent sample either.

## Missing-data handling (verified 2026-11-24)

All 101 decision rows carry a DGS2 close-to-close move; zero are missing.
Releases falling on non-trading days are mapped to the next trading day and
flagged in move_basis rather than dropped. There is no imputation: any row
without a verifiable move would be listed explicitly here (none exist).

## Directional hawk/dove lexicon (added 2026-11-25, fedwatch/lexicon.py)

The surprise module scores HOW MUCH language changed; this scores WHICH
DIRECTION. A hawk/dove stem list (fixed 2026-11-25 before any of ITS
correlations were computed, not tuned to them; compact first-pass
list in the Hansen & McMahon net-hawkishness genre) counts changed words
only: net_hawk = (hawk added - hawk removed) - (dove added - dove
removed), left-anchored so "disinflation" never matches "inflat" and
"decrease" never matches "ease". This is NOT prospective
preregistration: the 2015-2026 sample was already fully observed when
the list was fixed, so the discipline is only that the list was frozen
before its own correlations were computed and was not tuned to them.
Everything below is retrospective and exploratory. Recomputed offline
from the saved diffs/decisions: PYTHONPATH=. python3 -m fedwatch.lexicon.

Full-statement era, net lexicon shift vs signed same-day yield move
(results/lexicon_analysis.json; signed-10y column from the 2026-11-26
reconciliation, results/lexicon_reconciliation_2026-11-26.json):

| group | n | 2y pearson | 2y spearman | 10y pearson | 10y spearman |
|---|---|---|---|---|---|
| hold | 60 | 0.083 | 0.071 | - | - |
| hike | 20 | 0.435 | 0.482 | 0.517 | 0.484 |
| cut | 9 | 0.415 | 0.413 | - | - |

Reading: the hold-era weak sample association persists under the directional score. The
hike group spans TWO sub-eras, not one regime (2026-11-26 audit
correction): 9 hikes in 2015-2018 (signed-2y pearson 0.43) and 11 in
2022-2023 (0.541) - both positive. Like-for-like tenor check
(results/lexicon_reconciliation_2026-11-26.json): the SIGNED 10y
correlation DOES replicate the signed 2y one (0.517/0.484); what failed
to replicate earlier was the MAGNITUDE metric (|move|), a different
quantity - so "stronger with direction than magnitude" is not a
like-for-like comparison and is descriptive only. Permutation checks
(20k shuffles, seed 1): hike signed-2y pearson p=0.055, spearman
p=0.033; signed-10y pearson p=0.020, spearman p=0.030 - marginal, and
20 hikes with the decision itself confounding the move cannot carry a
significance claim either way. (Correction 2026-11-28: the stored
p-values were 0.0550 and 0.0195, and they depended on the Python
version. Shuffles that tie the observed |r| exactly were dropped or
kept by float rounding, and Python 3.12 changed how sum() rounds. Ties
now count as at least as extreme. The counts are the same on Python
3.11, 3.12 and 3.13: 2y pearson p=0.0551, 10y pearson p=0.0196. The
three-decimal figures above are unchanged.) Lexicon shifts are sparse (largest
single statement shift is +4 words), so a few points drive every number
here. The cut-era 0.415 sits on n=9 and the cut group's magnitude
correlation was already metric-fragile; do not read it. Largest shifts
are listed in the results JSON for inspection. Same
retrospective-association limits as the surprise module: NOT evidence
of predictive value.

Known lexicon limitation (v2 candidate, NOT changed in v1): the
"inflat" stem has no negation handling - "inflation eased" and
"inflation rose" both count hawk. Left-anchoring blocks "disinflation"
matching, but within-sentence negation is unhandled. Any fix is lexicon
v2, exploratory, and never rewrites a v1 score.


## Audit repair execution notes (2026-11-26)

The original protocol commits b4db603/7e7eb3c and serialized stems file
remain unchanged. The stems file's frozen_utc records its actual later
serialization time (2026-11-26), not the freeze decision. Source copies
from commit 7e7eb3c are now in fedwatch/frozen_v1/. release_score uses
those matching, diff, and decision functions, and checks the separately
dated freeze_manifest_v1_hardening.json before running. That later
manifest hashes all scoring source and the stems file. No backdating.

Live execution: python -m fedwatch.release --prev 2026-10-28 --release
2026-12-09. Writes the result with decision, frozen score, DGS2 outcome
or outcome_pending, disconfirming flags, and (when available) separately
labeled post-freeze group update. Scoring is never a causal market claim.
A weekday FRED dot is missing data, not proof of a holiday. Missing
release-day or immediately preceding weekday values remain pending,
even when a later value exists. Unusual holiday cases need an independent
market calendar before mapping. This conservative handling avoids silently
substituting a different day's move.

Historical decisions builder: python -m fedwatch.build_decisions. The
101-row identity check was RESOLVED on 2026-11-26 (verdict IDENTICAL:
scripts/verify_decisions_identity.py,
results/verification/decisions_identity_2026-11-26T1944Z.json), and
release_type now reads statements.NON_SCHEDULED (see
AUDIT_REPAIR_STATUS.md). The stored historical rows were never
overwritten. The F4 addendum in docs/ is a proposal only, not an adopted
protocol.

## Release-day runbook for 2026-12-09 (added 2026-11-28)

`fedwatch/release_ops.py` wraps the frozen driver. It changes nothing
about scoring: `release_day`, the freeze gate, the outcome rule and the
pre-registered flags run exactly as committed. From the repo root:

1. Any day before: `PYTHONPATH=. python3 -m fedwatch.release_ops preflight --live`.
   This is read-only and must print READY. It checks the freeze gate, LF
   line endings, that `fedwatch/frozen_v1/` equals commit 7e7eb3c, and
   that the stored bodies reproduce the committed decisions, diffs and v1
   scores. It also checks that the frozen extractor gives back the stored
   bodies from the saved Fed pages and from the live 2026-10-28 page, and
   that FRED answers by urllib or by curl. Needs full git history: a
   shallow clone reports two checks UNVERIFIED.
2. Dec 9, after 2:00 p.m. ET:
   `PYTHONPATH=. python3 -m fedwatch.release_ops capture --prev 2026-10-28 --release 2026-12-09`.
   This scores the statement once through `release_day` and writes
   `results/release_20261209.json`. It also saves the raw page and the
   FRED CSV under `results/raw/`, with hashes and fetch times in
   `results/release_20261209_capture.json`. It will not overwrite an
   earlier capture. Commit these files the same day.
3. FRED posts a day's DGS2 close a business day or more later (on
   2026-11-28 the series still ended at 11-25), so step 2 normally ends
   `outcome_pending`. From Dec 10:
   `PYTHONPATH=. python3 -m fedwatch.release_ops attach-outcome --release 2026-12-09`
   (add `--dgs2-csv FILE` to use a CSV fetched another way). It reads the
   decision and net_hawk from the saved capture and never fetches or
   scores the statement again. It writes
   `results/release_20261209_outcome.json`, which carries the capture's
   SHA-256, plus `results/new_point_20261209.json`. Exit code 2 means
   still pending.
4. `python3 scripts/render_lexicon_scatter.py --new-point results/new_point_20261209.json`
   places the point on the retrospective scatter.

Replayed live on 2026-11-28 with the 2026-10-28 release into a scratch
folder: hold, net_hawk 1, DGS2 -3.0 bp, the same as the committed rows.
The capture reports `fedwatch/release.py` as non-fatal driver drift. That
was already true: release.py was revised at 03:08 ET on 2026-11-26, four
minutes after the hardening manifest was written.

Windows: `.gitattributes` keeps LF on checkout. A Git for Windows clone
with the default `core.autocrlf=true` used to get CRLF, and the freeze
gate (which hashes bytes) then refused to score. A Windows clone made
before that commit needs a fresh clone.
