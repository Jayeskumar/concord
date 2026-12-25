# Results

> **PLACEHOLDER: no real runs have been recorded yet.**
>
> Every number in this file must come from `concord report eval/runs/` after real agent
> runs against a real Meko datapack (protocol: `eval/README.md`). Until then this file stays
> a placeholder. Do not type numbers into it by hand.

## Before/after table

_Paste the output of `concord report eval/runs/ -o docs/RESULTS.md` here (or let the command
overwrite this file)._

## What each column means

| Column | Source |
|---|---|
| Decision followed | share of runs where every hidden DEC-0001 check passed (`eval/hidden_checks.json`) |
| Decision violations | hidden DEC-0001 check hits per run |
| Rule violations | executable checks compiled from the repo (ADR-0003, ADR-0004, ruff line length) |
| Rework commits | commits whose subject starts with fixup!/squash!/revert or says "fix lint/review/tests" |
| Repeated prompts | entered by the operator: times a rule had to be restated during the run |
| Commits citing context | share of runs with at least one `Follows:` trailer naming a rule or decision |
| Tests pass | share of runs where `python -m unittest discover -s tests -t .` passed |

## Screenshots to capture during the real runs

- Meko portal: the datapack's knowledge files (rulebook, ADRs) and memory list (RULE and DECISION lines).
- Meko portal: Learnings tab promoting DEC-0001 to collective memory.
- Meko portal: Conversations, with the decision trace card for the design session.
- Codex: the `context_search` call and the DEC-0001 hit, before it writes code.
