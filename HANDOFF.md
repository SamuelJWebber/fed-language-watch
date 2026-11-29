# HANDOFF: fed-language-watch

Rewritten 2026-11-28 21:15 ET by Claude Code (cloud session). Rewrite this file, never append to it,
and keep it under 150 lines. `AUDIT_REPAIR_STATUS.md` is the 2026-11-26 audit handoff; it is history.

## What this repo is

It scores what each FOMC statement changes, word by word. A frozen hawk/dove lexicon gives a net_hawk
score, which is set against the same-day move in the 2-year Treasury yield (FRED DGS2). Everything up to
2026-10-28 is retrospective and exploratory. The 2026-12-09 statement is the one prospective test. Its
rules were frozen on 2026-11-25, before that statement existed (`docs/prospective-protocol-2026-12-09.md`).

## What is true now (checked 2026-11-28)

- **Freeze intact.** Protocol commits b4db603 and 7e7eb3c. `fedwatch/frozen_v1/` is byte-identical to
  7e7eb3c, the stems file hashes to 9f4f9dd8…, and the freeze gate passes.
- **`main` is 6884131 (2026-11-26), unchanged.** Branch `ccr-625af78d-jz8bby` adds four commits, not merged:
  1. Tests no longer need git history. On `main`, three manifest tests fail on a shallow clone
     (CalledProcessError). `.gitattributes` pins LF, because a CRLF checkout (the Git for Windows
     default) failed the freeze gate. Checked by cloning with `core.autocrlf=true`: on `main` the gate
     refuses, on the branch it passes.
  2. The permutation p-values in `lexicon_reconcile.py` changed with the Python version, because
     exact ties were dropped by float rounding. The stored values (made on 3.11) were 0.0550 and 0.0195;
     3.12 and later gave 0.0551 and 0.0196. Ties now count as at least as extreme, and the output is
     byte-identical on 3.11, 3.12 and 3.13. The file is regenerated. The README's three-decimal figures
     are unchanged, and a dated note says what moved.
  3. `fedwatch/release_ops.py` adds `preflight`, `capture` and `attach-outcome` around `release_day`.
     It touches no hashed or frozen file.
  4. README: the Dec 9 runbook, and a stale line fixed: the builder identity check was RESOLVED on 11-26.
- **Tests on the branch.** 95 pass on Python 3.11 and 3.13. On a shallow clone, 93 pass and 2 skip
  (freeze-commit checks), with a message naming the fetch command.
- **Committed results reproduce from committed inputs:** lexicon analysis, the 93-pair diff chain,
  101 decision rows, every v1 net_hawk under the December scoring function, the surprise robustness
  and tenor files, and the reconciliation. The preflight and the tests check this.
- **Seen live 2026-11-28, about 20:50 ET, from a cloud sandbox:**
  - `preflight --live` was READY. The frozen extractor gave back the stored 2026-10-28 body from the
    live Fed page.
  - FRED answered by urllib. curl failed there (HTTP/2 stream error).
  - A capture plus attach-outcome replay of the 2026-10-28 release, into a scratch folder, gave hold,
    net_hawk 1 and DGS2 -3.0 bp, equal to the committed rows.
- **FRED lag.** On 2026-11-28 evening the DGS2 series ended at 11-25, so a capture made on Dec 9 will
  end `outcome_pending`. That is expected; attach the outcome from Dec 10.
- **The repository is public.** Commit nothing personal.

## Dec 9 run (whoever the owner assigns; check the owner's task registry first)

Merge the branch first, or run from it. From the repo root, with full git history:

1. `PYTHONPATH=. python3 -m fedwatch.release_ops preflight --live` must print READY.
2. After 2:00 p.m. ET:
   `PYTHONPATH=. python3 -m fedwatch.release_ops capture --prev 2026-10-28 --release 2026-12-09`.
   Commit `results/release_20261209*.json` and `results/raw/` the same day.
3. From Dec 10: `PYTHONPATH=. python3 -m fedwatch.release_ops attach-outcome --release 2026-12-09`.
   Exit 2 means FRED still lacks the close; run again later.
4. `python3 scripts/render_lexicon_scatter.py --new-point results/new_point_20261209.json`.
5. Report exactly what the protocol lists: net_hawk with matched words, the decision, the DGS2 move,
   the flags, and the post-freeze group update labeled descriptive. No significance claim.

If capture stops with "could not parse the rate decision", the Fed changed the page or the phrasing.
Read the statement by hand. The protocol says unmatched phrasing scores neutral; do not edit the
frozen path to make it parse.

The capture and outcome files will show `fedwatch/release.py` under non-fatal driver drift. That is
old: release.py was revised four minutes after the hardening manifest (2026-11-26). It is not new
drift.

## What is next

- The owner decides whether to merge `ccr-625af78d-jz8bby` before Dec 9.
- The owner decides on the F4 addendum (`docs/proposed-addendum-…`) before the statement drops.
  Until adopted, it is a proposal only.
- After Dec 9: rewrite this file with the result, and add the point to the README tables as
  post-freeze.
- Candidate: a GitHub Actions workflow running pytest with `fetch-depth: 0` (public repo, so the
  minutes are free). Not added, because a push that adds a workflow needs a token with the
  `workflow` scope.
- Lexicon v2 (negation for "inflat"): exploratory, only after Dec 9, reported separately, never
  rewriting a v1 score.
- `results/history_merged.json` has no builder in the repo. It is a pre-restore artifact and equals
  `decisions_full.json` on all 93 rows (checked 11-28).

## Not verified

- The Dec 9 page layout. The extractor reads the 2026 decision-only pages, live and saved. A new
  template fails loudly rather than scoring wrong text.
- A Windows run of the suite. The CRLF failure and the fix were reproduced on Linux with
  `core.autocrlf=true` only.
- Which fetch method works wherever Dec 9 runs. Capture tries urllib, then curl.

## Rules that bind here

- Never edit `fedwatch/frozen_v1/`, `lexicon_v1_frozen.json`, `freeze_manifest_v1_hardening.json` or
  `docs/prospective-protocol-2026-12-09.md`. A later lexicon change is v2.
- Avoid changing `release.py`, `market.py`, `lexicon.py`, `statements.py` or `decisions.py` before
  Dec 9. They are hashed, and a change shows up as driver drift in the December record.
- The same-day DGS2 move is a daily association, not the statement's causal market reaction.
- No backdating. Dated files keep their dates; a correction is a dated note.
