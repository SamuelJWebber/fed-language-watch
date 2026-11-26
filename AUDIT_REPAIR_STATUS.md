# Audit repair handoff, 2026-11-26 03:05 EST

Not a release-readiness verdict. Independent repair verification requested.

Tests at original repair review: weather 30, Fed 53. Later R1/R2 tests: Fed 56. Commands from each root: python3 -m pytest tests -q.
Weather input replay: python3 scripts/replay_audit.py. All four SNOTEL
paired artifacts reproduce 32 common dates, Stowe 23. Main decomposition
now has 32 SNOTEL dates and Stowe 24 at short lead because start-1 is
available. Observed-linear extrapolation and model-delta supplements have
separate smaller intersections and never silently shrink the main score.
Saved actuals JSON/CSV contain fetch timestamps and hashes. Older unsaved
actuals cannot be recovered; preserved unrestricted scores do match.

Fed: release driver accepts dashed dates, validates decisions, attaches
DGS2 or pending and evaluates the correct decision string. A cut flag
independent of market data is still evaluated when DGS2 is pending.
FRED dots remain missing, never proof of a holiday. Weekday predecessor
gaps remain pending for independent calendar review, not silently mapped.
Frozen source copies from original protocol commit 7e7eb3c drive matching,
diff and decision parsing; later source manifest is dated now, not
backdated. Original protocol and stems serialization bytes unchanged.
All 93 stored net_hawk rows reproduce using frozen source.

Open limitations to review:
- Historical decisions builder only synthetic-tested. Repeated live FRED
  reads timed out; 101-row historical builder identity check UNVERIFIED.
  Existing decisions were not overwritten. Builder release_type defaults
  to scheduled, so non-scheduled classification needs review before use.
- Non-weekend market holidays need a separately verified calendar. Pending
  is deliberate when exact same-day adjacency cannot be established.
- Model-delta persistence uses consecutive valid-day forecast series, not
  two valid instants from a single run. Its definition is labeled.
- ECMWF all-zero output at Copper/Stowe is established from cached runs,
  but vendor fill versus real model behavior is UNVERIFIED.
- A later, separate sensitivity supplement now includes deadband/median
  targets and descriptive IID-day bootstrap/Spearman correlations.
  Operational same-lead hourly persistence is still unavailable.
- Nominal lead is not actual publication-to-valid lead. Prior actual
  availability for forecast-based strata has not been verified.
- F4 hold addendum is a proposal only, no adopted protocol change.
- New point group update is emitted when market data and historical
  lexicon analysis exist; source scatter visualization RESOLVED
  2026-11-26: scripts/render_lexicon_scatter.py regenerates the
  retrospective scatter from results/lexicon_analysis.json (group stats
  copied verbatim, decision-only era plotted open but excluded, caveat
  footnote verbatim) and accepts --new-point for the 2026-12-09 overlay
  (plotted as a marked post-freeze point, never added to group stats);
  6 tests; SVG raster-inspected.

No email, deployment, GitHub push or external timestamp send occurred.
Private backup is allowed but should be hash/round-trip checked separately.


03:09 EST final-review fixes: only frozen_v1 source and frozen stem bytes
gate execution. Mutable driver hash drift is reported nonfatally without
regenerating the original hardening manifest. release_day now defaults
to writing an isolated release_statement_bodies.json in its output
folder, not the source statement store. Source-store mutation requires
explicit persist_bodies=True. Temporary-output isolation has a byte-level
regression test. replay_audit.py now writes and compares inside a copied
temporary results directory, leaving all committed artifact bytes intact.

---
2026-11-26 14:45 EST update - two open limitations RESOLVED:

1. Builder identity (was UNVERIFIED): RESOLVED, verdict IDENTICAL.
   scripts/verify_decisions_identity.py rebuilt all 101 rows of
   results/decisions_full.json from the in-repo builder over a fresh live
   FRED DGS2 pull (2964 obs, 2015-01-20..2026-11-24). Exact match on
   decision/target_range/dgs2_change_bp/release_type; move_basis under
   documented next-trading-day wording rule. Evidence: commit 730d247,
   results/verification/decisions_identity_2026-11-26T1944Z.json +
   preserved raw CSV results/raw/fred/dgs2_fredgraph_2026-11-26T1944Z.csv
   (sha256 d71fdc31...). build_decisions.py release_type now reads
   statements.NON_SCHEDULED (verbatim match with committed labels), so
   the "needs review before use" caveat is resolved. Note: the live pull
   used curl; urllib reads stall in this sandbox (not a FRED outage).
2. Weekday predecessor gaps: RESOLVED, verdict ALL_EXPLAINED.
   scripts/verify_weekday_gaps_calendar.py classified all 127 weekday
   DGS2 gaps as true market closures (federal holidays + Good Friday +
   Juneteenth-from-2022 + SIFMA specials). Zero FRED data holes.
   Independently anchored to SIFMA press releases: 2018-12-05 Bush full
   close (gap present); 2025-01-09 Carter was an EARLY close only, DGS2
   published 4.27, correctly not a gap. Evidence: commit d1f67d4,
   results/verification/weekday_gaps_calendar_2026-11-26T1944Z.json.

Scope note (accepted by Main): these findings are evidence about the
historical dataset as pulled 2026-11-26, not a rule that every future
missing FRED observation is a closure. The December run keeps the
missing-data safeguard: FRED dots stay "pending", never proof of a
holiday, unless confirmed against a verified closure source at run time.
