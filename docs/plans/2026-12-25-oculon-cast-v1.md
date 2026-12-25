# Oculon Cast v1: Implementation Plan

> **Finished 2026-12-25.** A second review before building changed a few things.
> Where they differ, `docs/ARCHITECTURE.md` and `docs/SCHEMAS.md` are right.
>
> - Dropped: compile stage, registry crawler, CSV, Appium fields, `--platform`,
>   and `eval run` (`rerun --from ground` then `eval` does the same).
> - Claude is reached through the installed Claude Code, not the paid API.
> - Scrolls on one screen need no AI call.
> - Claude sees a screenshot when it turns a sentence into a check.
> - Stage names are `uploaded`, `segmented`, `awaiting_labels`, `labeled`,
>   `awaiting_review`, `awaiting_validation`, `validated`, `done`.

**Goal:** take a screen recording to a runnable Playwright test, through three
human gates, with every stage resumable from disk.

**Inputs reviewed:** `docs/ARCHITECTURE.md`, `docs/SCHEMAS.md`,
`docs/ROADMAP.md`, the July 2026 Notion plan, and the code already in the repo.

**Decisions made by the project owner (2026-12-25):** Playwright (TypeScript)
is the first target; the missing prototypes are rebuilt from the documents;
anything may be restructured or rewritten.

## Review findings

### In the plan

| # | Finding | Resolution |
|---|---|---|
| P1 | `legacy/` prototypes are "port, don't rewrite" but exist nowhere | Rebuild from the documents |
| P2 | Discovery runs before classification, so "only unknown widgets appear" is impossible: nothing has said which screens are unknown | One interleaved stage: classify each settled frame; only `UNKNOWN` goes to discovery |
| P3 | Discovery samples every window (~29 Sonnet calls) while the cost model budgets a handful | Same fix as P2 |
| P4 | A delayed response makes a second window that looks like the same tap again | Grounding is told the previous step and the gap; it may answer `none` |
| P5 | Forced tool use is mandatory, but current Sonnet models reject it | Structured outputs (`output_config.format`), one path for every model |
| P6 | Crop self-verification uses the model that grounded (correlated errors) | Deterministic region check: a point outside the element's region triggers escalation |
| P7 | "Gate B edits are the eval dataset" but nothing keeps the original | `actions.proposed.json` is never edited; the reviewed copy is diffed against it |
| P8 | The eval harness is last, though everything depends on its number (Notion had it first) | `ocast eval score` costs nothing and works from any reviewed run |
| P9 | `getBy...` fallback for uninstrumented recordings is undefined | Role + visible text, then coordinates, always marked `REVIEW` |

### In the existing code

| # | Finding | Effect |
|---|---|---|
| C1 | `ocast run` **moves** the source video into the run folder | The user's recording disappears from where they saved it |
| C2 | Change signal averages over the whole frame | Typing, checkboxes and small toggles never form a window |
| C3 | Cost subtracts cached tokens from `input_tokens`, which already excludes them, and ignores cache writes | Reported cost is too low, and can go negative |
| C4 | Discovery sends native frames; regions are not on the 1280x800 canvas | Regions are wrong for every non-16:10 recording |
| C5 | Window type depends only on duration | Slow page loads and typing are labelled scrolls |
| C6 | `max_tokens=2048` and no truncation check | Dense screens fail with a `KeyError` |
| C7 | Same `element_id` on two screens: the second is dropped silently | Missing widgets on later screens |
| C8 | Old `widgets.labeled.json` survives a re-discovery | Labels attach to the wrong crops |
| C9 | CSV import breaks on Excel files (CRLF, `TRUE`); page has no charset | Corrupted labels |
| C10 | `failed` overwrites the stage; `updated_at` never updates | A failed run cannot resume |

## Global constraints

- Semantic vision is Claude only. `ffmpeg` and `Pillow` for signal processing.
- Python drives the sequence. No AI in upload, segment, action log, generate, report.
- One coordinate space: 1280x800 letterboxed canvas, pixel coordinates in
  prompts, normalized canvas regions on disk.
- No stage edits an earlier stage's artifact. Human-edited files are archived,
  never overwritten.
- Model IDs and thresholds live in `config.py` only.

## Pipeline

```
upload ─ segment ─ screens ─⏸A─ compile ─ ground ─⏸B─ assert ─⏸C─ generate ─ report
                   Haiku+Sonnet   Sonnet    Sonnet      (auto)    Sonnet (NL)
```

`run.json.stage` is the last thing that finished: `uploaded`, `segmented`,
`awaiting_labels`, `labels_imported`, `compiled`, `awaiting_review`,
`reviewed`, `awaiting_validation`, `validated`, `done`. A failure is recorded
in `run.json.error` and leaves the stage alone, so `resume` retries it.

## Tasks

### Task 1: Foundation
`geometry.py` (letterbox and exact inverse), `llm.py` (structured outputs,
refusal/truncation handling, correct cost), `runstate.py` (copy the video,
errors, timestamps, archive helper), `config.py`.

### Task 2: Segmentation
Local change signal, caret filter, scroll detection from consecutive frames.
Checked against a real recording of the demo app, not only synthetic frames.

### Task 3: Screens and Gate A
Classify, discover, resolve ids, `gate_a/widgets.html`.

### Task 4: Registry
Import labels, compile descriptions per screen, `registry show`,
`registry capture` (Playwright crawler).

### Task 5: Grounding and Gate B
Ground, region check, escalate, `actions.proposed.json`, `gate_b/actions.html`,
review import with corrections.

### Task 6: Assertions and Gate C
Transition proposals, `validations.txt`, closed vocabulary, clarifications.

### Task 7: Generator and report
Playwright TypeScript emitter, `report.md`.

### Task 8: Driver and CLI
`run`, `resume`, `status`, `list`, `rerun --from`, `registry`, `eval`.

### Task 9: Eval
`eval score` (free, from Gate B) and `eval run` (re-grounds with current config).

### Task 10: End-to-end proof
Record the demo app, run every stage with scripted model answers, then run the
generated spec in a real browser. Update all documents.

## Not in v1

Appium emitter, mobile registry capture, web UI, and every token optimization
in `docs/ROADMAP.md`. Baseline accuracy needs API credentials and a real
recording; the tooling is in v1, the number is not.
