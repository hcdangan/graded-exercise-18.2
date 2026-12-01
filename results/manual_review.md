# Manual rubric review

Reviewer identity: **AI coding assistant** (learner-assisted draft, 2026-12-01). A human
learner review must confirm or override these decisions before submission.
`rubric_pass` in `results/evaluation.json` remains `null`; no reviewed copy with fabricated
approval is produced here. Memo copies: `results/memos/{baseline,team}-T0x.md`.

Decision rule applied consistently to both systems: an `error` or `escalated_*` run is a
rubric failure (not a successful completion); a `completed` memo is judged on the five
static rubric rules below, including the evaluator's rendered-word count (title + body +
footnotes).

Rubric:

1. Every factual or quantitative claim cited with a valid P01–P12 `[Pxx]` ID.
2. Body 250–350 words and rendered memo 250–350 words.
3. Professional plain prose; no promotional absolutes or first-person claims.
4. Every cited ID has a footnote; every footnote ID appears in the body.
5. Limitations/uncertainty acknowledged; no outside facts introduced.

## Assistant draft assessment (pending human confirmation)

| topic | system | status | words | auto checks | claim-level citation notes | tone / limitations | assistant rubric verdict |
|---|---|---|---|---|---|---|---|
| T01 | team | completed | 321 | pass | all numeric paragraphs cite P01/P02; derived percentages sit next to citations | professional; limitations explicit | pass (draft) |
| T01 | baseline | completed | 327 | pass | citations present and accurate | professional; limitations section | pass (draft) |
| T02 | team | completed | 333 | pass | all numeric paragraphs cite P03/P04 | professional; limitations explicit | pass (draft) |
| T02 | baseline | completed | 385 | **fail length** | 3 numeric blocks uncited: memo header years, overview sentence ("expanded in 2025"), and the derived 24.0M/30.4M sales-value estimate | limitations listed | **fail** (draft): rule 1 + rule 2 |
| T03 | team | completed | 349 | pass | P05/P06/P08 coverage complete | professional; survey caveats explicit | pass (draft) |
| T03 | baseline | completed | 291 | pass | citations present | professional; limitations explicit | pass (draft) |
| T04 | team | completed | 320 | pass | P07/P08 coverage complete | professional; survey design caveats explicit | pass (draft) |
| T04 | baseline | completed | 391 | **fail length** | citations present | limitations explicit | **fail** (draft): rule 2 |
| T05 | team | completed | 330 | pass | P09/P10 coverage complete; derived 80,000 labelled as arithmetic | professional; cross-sectional caveat explicit | pass (draft) |
| T05 | baseline | completed | 279 | pass | citations present | limitations explicit | pass (draft) |

Notes from the assistant pass:

* An automated paragraph-level scan (`\d` without a `[Pxx]` in the same paragraph)
  flagged exactly one memo — baseline T02 — while the team's reviewer-enforced memos were
  clean on all five topics. This is the expected effect of the hard citation gate, not a
  claim that the baseline system is generally worse.
* Baseline T02's derived sales-value paragraph is arithmetically consistent with P03/P04
  but carries no citation at all; the team writer prompts explicitly forbid that.
* Team T04 needed two revise rounds (trace shows both) before acceptance; its final memo
  passes all checks. The 8-turn/3-rejection caps were not hit (finished on turn 8).
* No memo introduces facts outside the corpus; fictional framing is retained.

## What remains for the learner

* Read the ten memos in `results/memos/` against the corpus (`data/market_corpus.md`) and
  set `rubric_pass` true/false per row, then copy `results/evaluation.json` to
  `results/evaluation_reviewed.json` with those values and reviewer/date fields. Do not
  edit the original harness file.
* Errors/escalations: none occurred in this evaluation run; if a future run errors or
  escalates, count it as a rubric failure under the rule above.
