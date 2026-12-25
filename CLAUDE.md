# CLAUDE.md

Operating guide for AI coding sessions in this repository.
Read this before writing code. If a change contradicts anything here,
stop and raise it rather than silently deviating.

---

## What this project is

**Oculon Cast** turns screen recordings into Playwright tests, using
vision alone.

`screencast → action log → test script`

The name: *oculus* (eye) + *cast* (screencast). Repo `oculon-cast`,
Python package `oculoncast`, CLI `ocast`.

---

## Non-negotiable constraints

These are architectural commitments, not preferences. Violating them
invalidates the project's premise.

| Rule | Detail |
|---|---|
| **Native multimodal AI only** | All *semantic* visual work goes to Claude. **No OpenCV, no YOLO, no Tesseract, no external OCR, no trained CV models.** |
| **Signal processing is allowed** | `ffmpeg` (keyframe extraction, scene-change detection) and `Pillow` (resize, crop, letterbox, hash) are I/O and DSP, not computer vision. Permitted. |
| **Free to run** | Claude is reached through the installed Claude Code (`claude -p`) on the user's own plan. No API key, no SDK, nothing billed per use. |
| **Never send video to Claude** | It accepts images only. Keyframes are extracted client-side. |
| **One coordinate space** | Everything is 1280x800. Capture viewport = grounding canvas. Never change this without updating `FrameGeometry` and re-running the eval harness. |
| **Semantic locators over coordinates** | Generated scripts emit `getByTestId(...)` / accessibility IDs. Raw coordinates appear only when no semantic handle exists, and are marked `REVIEW` in the test. |
| **Deterministic Python orchestrates; AI is a service** | Python drives the pipeline. Claude is called at 4 defined points. Never build an agentic loop that lets the model decide the pipeline sequence. |

---

## Pipeline (3 human gates)

```
upload    video → runs/{run_id}/input/                 [no AI]
segment   ffmpeg → change signal → action windows      [no AI]
discover  which screen is each still frame             [Haiku]
          widgets of screens that are new              [Sonnet]
GATE A    user names widgets → registry
ground    frame pair + cached registry → step          [Sonnet]
          doubtful → second look with candidate crops  [Sonnet]
GATE B    user reviews / edits steps
checks    from screen transitions                      [no AI]
GATE C    from the user's plain-language validations   [Sonnet]
generate  steps + checks → .spec.ts                    [no AI]
report    what to review                               [no AI]
```

The order lives in `pipeline.py` (`STAGES`). Do not add Claude calls to
the stages without one: if you need to, the design is drifting.

Full detail: `docs/ARCHITECTURE.md`.

---

## Critical implementation rules

### Segmentation is windowing, NOT frame dedup

The single most common mistake. Do **not** "remove similar frames."

- A scroll produces 20+ different frames = **one** action. Naive dedup
  emits 20 fake scroll steps.
- A tap with a delayed network response changes frames 800ms later.
  The changed pair no longer brackets the tap.
- A tap with no visual change (disabled button) has **no** frame diff
  and gets deleted entirely by dedup.
- A logo that keeps turning means the screen is never still, and every
  action on that page ends up in one window.

Correct approach: compute a per-frame change signal, leave out small
parts that never stop changing, cluster consecutive changed frames into
**action windows**, then emit `(frame_before_window, frame_after_settle)`
per window. Classify each window as discrete (tap/type) or continuous
(scroll/swipe). One window = one action = at most one grounding call (plus
one second look). A scroll that stays on the same screen needs none: its
direction is measured.

### Coordinates must round-trip deterministically

Frames are letterboxed client-side into 1280x800 with uniform scaling
(never stretch). `FrameGeometry` records scale + padding offsets so
Claude's returned coordinates invert exactly to native device pixels.
If you skip client-side resizing, images are downscaled silently and every
coordinate drifts.

### Structured output, always

Never prompt for JSON and parse prose. Every call goes through
`Claude.ask()` in `llm.py`, which passes a JSON schema to Claude Code
(`--json-schema`). Keep schemas fixed, and check ids in the `parse`
function: a schema per screen would break the prompt cache.

### Registry text is cached, reference images are not sent

The registry rides in the **system prompt** as text, which Claude Code
caches. Reference element images are
sent **only** in the escalation path (2-3 candidates, below 0.75
confidence). Never attach the full image dataset per frame — it uses
up the plan and *degrades* accuracy.

### The run folder IS the state machine

Every stage writes artifacts to `runs/{run_id}/`. `run.json` holds the
current stage. Gates pause the pipeline; `ocast resume` picks up from
disk. No in-memory pipeline state may be required to continue a run.

### Model routing

Haiku 5.5 recognizes screens, Sonnet 5.6 does everything else. Model
IDs and thresholds live in `config.py`. Never hardcode them
elsewhere.

---

## Repo layout

```
src/oculoncast/
├── cli.py          ocast entrypoint
├── pipeline.py     order of the stages, gates, rerun
├── runstate.py     run folder, run.json, OcastError
├── config.py       models, thresholds, canvas
├── llm.py          the only module that calls Claude: schema, cache, no bills
├── geometry.py     letterbox to 1280x800 and back, crops
├── registry.py     screens and widgets of an app
├── locators.py     checks hand-typed locators, guesses the missing ones
├── segment/        video → action windows
├── discover.py     screens and widget drafts
├── labels.py       Gate A
├── ground.py       steps
├── review.py       Gate B
├── checks.py       checks and Gate C
├── generate.py     Playwright test
├── report.py       report.md
├── evaluate.py     accuracy from Gate B edits
├── pages.py        writes the gate pages
└── templates/      gate_a.html, gate_b.html
tests/
├── kopi.py         scripted Claude answers for fixtures/kopi.mp4
└── demo/           the app in that recording, and how it was recorded
```

---

## Conventions

- **Python 3.11+**, type hints everywhere, `from __future__ import annotations`.
- **Dataclasses** for internal structures; **JSON schemas** for anything
  crossing a stage boundary or going to Claude.
- **No stage may mutate a previous stage's artifact.** Write a new file.
- **Every Claude call is counted** in `run.json`, with its tokens. They
  are free, but the plan has limits.
- Problems the user can fix raise `OcastError`: a message, no traceback.
- **Fail loud on schema mismatch.** Claude Code retries API errors itself.
  Never silently continue past a failed grounding call — mark the step
  `needs_review` and keep going.
- **Confidence threshold is 0.75** (escalation) and **0.90**
  (auto-collapse in review UI). Both in `config.py`.
- Locator order: the step's own → registry → label or text seen in the
  recording → coordinates. The last two are marked `REVIEW`, and so are
  registry locators based on text or CSS paths.
- A guessed locator goes by the visible text. A picture does not show the
  HTML role: a button may be a link, a title plain text. Use the role only to
  tell apart elements with the same text.
- Least code that does the job. Before adding a field, option or file,
  name who uses it.

---

## CLI contract

```bash
ocast run <video> --app <name> [--url <address>]
ocast resume <run_id> [--accept-proposed]
ocast rerun <run_id> --from segment|discover|ground|review|assert|generate
ocast status <run_id>
ocast list
ocast registry show --app <name>
ocast eval [<run_id> ...]
```

`rerun` is essential for development: one stage again, against files on
disk, and Claude is only asked what it has not answered before.

---

## Gates: how humans interact

No web server in v1. Gates are files.

- **Gate A — widget labeling.** Generates
  `gate_a/widgets.html`: a **standalone HTML file with element crops
  embedded as base64**, no server, no framework. User labels in the
  browser, downloads `widgets.labeled.json`, drops it back in
  `gate_a/`.
- **Gate B — action review.** `gate_b/actions.json` is directly
  editable. `gate_b/actions.html` renders frames + confidence, sorted
  **worst-confidence-first** (not chronological), auto-collapsing
  anything above 0.90. Insert/delete of steps must be supported.
- **Gate C — validations.** Plain text, one per line:
  ```
  @step 12  after checkout, total should show 150000
  @step 12  success banner must appear
  ```

Gate B edits are also the eval dataset: `actions.proposed.json` is what
the AI said, `actions.reviewed.json` what the user made of it. Never
overwrite either with the other.

---

## Things that will bite you

1. **Typed text is partially unrecoverable.** Password fields show
   dots; autocorrect changes what landed. Convention: infer from the
   *after*-frame field content; masked fields become `{{PARAM}}`
   placeholders. Parameterized tests are better practice anyway.
2. **Scroll magnitude is approximate.** Never replay pixel
   deltas. Scroll steps produce no code: Playwright scrolls to what the
   next step needs.
3. **A model checking itself repeats its own mistake.** So the check on
   grounding is a position test in Python: is the point inside the
   element's known region?
4. **Registry drift.** App redesigns silently stale the registry.
   Monitor `UNKNOWN` + low-confidence rate; a spike means re-capture.
5. **Screens vs. overlays.** Modals and toasts are not screens. The
   classifier must support `screen + overlay` states or accuracy will
   look worse than it is.
6. **Assertions must be a closed vocabulary.** `visible`,
   `not_visible`, `text_equals`, `text_contains`, `url_matches`,
   `count_equals`, `enabled`. Free-form assertion codegen produces
   uncompilable output. If a widget reference can't be resolved,
   **return a clarification request with candidates** — never invent an
   `element_id`.

---

## Before you optimize

**There is no measured baseline on the owner's own apps yet.** `ocast eval`
produces it from any reviewed run. So far there are the demo app and three
public practice apps (`docs/ROADMAP.md`). Do not apply token optimizations
(perceptual-hash classification, diff-region cropping, Haiku-first
grounding, smaller canvas) until it is measured. See `docs/ROADMAP.md`.

Reducing the grounding canvas below 1280x800 is the one optimization to
treat as **high risk** — it directly degrades small-element
discrimination, which is the project's core success metric.

---

## Open decisions

Do not resolve these unilaterally in code. Raise them.

1. **Recording source** — instrumented browser vs. external mobile /
   manual QA recordings. The widget-labeling gate (Gate A) is what
   makes uninstrumented sources viable; if all sources are
   instrumentable, much of the video pipeline is redundant.
2. **Trademark** — "Oculon" is used by several unrelated software
   companies. Fine for internal/OSS. Requires a proper search before
   any commercial release.
