# Manual rubric review

Reviewer identity: **AI coding assistant (learner-assisted)**, review date **2026-12-12**.
A human learner review must confirm or override these decisions before submission.
`results/evaluation.json` remains the untouched harness output; the reviewed copy is
`results/evaluation_reviewed.json`, and `rubric_pass` is set only there.

Decision rule applied consistently to both systems:

* An execution `error` or an `escalated_*` run is a **rubric failure**, never a
  successful completion.
* Body length is measured on all memo text before the final `Footnotes`/`Sources` block
  (title/header included); rendered length uses the evaluator's regex over the whole
  returned memo. Both must be 250–350 words.
* Every factual or quantitative claim must carry a valid `P01`–`P12` citation; every cited
  ID must have a matching footnote and every footnote ID must appear in the body.
* Promotional absolutes and first-person claims fail the tone rule; limitations must be
  acknowledged and no outside facts introduced.

Review method: `python export_memos.py` writes the ten memos to `results/memos/`; a
paragraph-level scan checked body/rendered lengths, citation IDs, footnote coverage,
uncited numeric paragraphs, tone keywords and limitation language. Each memo was then
read against `data/market_corpus.md` to check claim-level support.

Rubric:

1. Every factual or quantitative claim is cited with a valid P01–P12 `[Pxx]` ID.
2. Body 250–350 words and rendered memo 250–350 words.
3. Professional plain prose; no promotional absolutes or first-person claims.
4. Every cited ID has a footnote; every footnote ID appears in the body.
5. Limitations/uncertainty acknowledged; no outside facts introduced.

## Results

| topic | system | status | body words | rendered words | auto checks | rubric verdict | evidence / notes |
|---|---|---|---:|---:|---|---|---|
| T01 | baseline | completed | 313 | 348 | pass | **pass** | All figures cited (P01/P02/P03/P04); footnotes complete; limitations explicit. Near the 350-word ceiling but within it. Comparative wording (“fastest-growing”, “expanded more slowly”) is an inference from the cited P02 figures, not an outside fact. |
| T01 | team | completed | 278 | 340 | pass | **pass** | P01/P02 only; every numeric paragraph cited; segments sum to the regional total; limitations and fictional framing explicit. |
| T02 | baseline | completed | 288 | 323 | pass | **pass** | P03/P04; derived revenue (24.0M/30.4M) is explicitly labelled an estimate and cites P03/P04; sales-scope and maintenance exclusions noted. “Sources” list functions as footnotes and matches the body. |
| T02 | team | completed | 269 | 296 | pass | **pass** | P03/P04; unit and price claims cited; causation, margin and market-share limits stated; footnotes match. |
| T03 | baseline | completed | 337 | **378** | **fail (length)** | **fail** | All P05/P06/P07/P08 claims cited and footnotes match, but the rendered memo is 378 words (>350). Body length passes at 337. Derived on-time and aggregate-cost arithmetic is correct and labelled. Rule 2 fails. |
| T03 | team | completed | 276 | 346 | pass | **pass** | P05/P06/P08; volume, reliability, cost and survey claims cited; survey ranking limitation explicit; within both length bounds. |
| T04 | baseline | completed | 296 | 341 | pass | **pass** | P05/P06/P07/P08; all figures cited; conclusion restates already-cited findings without introducing new facts; limitations explicit. |
| T04 | team | completed | 278 | 331 | pass | **pass** | P07/P08; respondent-vs-transaction limitation explicit; 15.4% buyer-share increase and 60% reliability share correctly derived and cited. |
| T05 | baseline | completed | 278 | 313 | pass | **pass** | P09/P10; 24,000/20,000 and 80%/78% claims cited; derived ~80,000 total is explicitly labelled and cites P09; cross-sectional respondent caveat explicit. |
| T05 | team | completed | 270 | 330 | pass | **pass** | P09/P10; volume and satisfaction claims cited; correctly avoids converting the 30% share into a total because the 2024 share is unavailable; respondent-panel caveat explicit. |

## Findings and counts

- **Baseline rubric failures: 1/5** (T03 length). T01, T02, T04 and T05 pass the
  five-rule review. The baseline's T03 execution completed, but the returned memo is
  378 rendered words, so it is a rubric failure rather than a successful completion of
  the length rule.
- **Team rubric failures: 0/5.** All five team memos pass body and rendered length,
  citation validity and footnote coverage, tone, and limitations. The reviewer hard gate
  rejected no team memo in this run (four turns, zero rejections per topic).
- **Automatic-check failures: baseline 1/5 (T03), team 0/5.** The evaluator applies the
  same rendered-length/citation checks to both systems.
- **Execution failures: baseline 0/5, team 0/5.** The baseline error-amplification ratio
  is therefore **undefined (0/0)** under the execution definition; both counts are
  reported rather than dividing by zero.
- **Rubric-failure amplification:** baseline 1/5 = 0.20; team 0/5 = 0.0; ratio **0.0**
  (meets the ≤ 1.0 target). The ratio is computed from these manual decisions, not from
  the harness's null `rubric_pass`.
- No memo introduces facts outside the corpus; fictional framing is retained. The
  reviewer checks rubric surface only; this review adds the claim-level reading.

## What remains for the learner

- Read the ten memos in `results/memos/` against the corpus and confirm or override the
  assistant decisions above, then regenerate the reviewed copy if any decision changes.
- `results/evaluation_reviewed.json` is generated from the untouched harness output; it
  must not be confused with the original `results/evaluation.json`.
- If the learner changes a `rubric_pass` value, update `results/comparison.md`, the README
  table and the Word report so all evidence stays consistent.
