# Files of a run

```
runs/<id>/
├── run.json                  where the run is, what it asked
├── input/<video>             a copy of the recording
├── frames/                   the still frames around each action
├── windows.json              2 segment
├── screens.json              3 discover: drafts for Gate A
├── gate_a/widgets.html       → you save widgets.labeled.json next to it
├── states.json               which screen each still frame shows
├── actions.proposed.json     6 what the AI said
├── gate_b/actions.html       → you save or edit actions.json next to it
├── actions.reviewed.json     what you made of it
├── gate_c/validations.txt    you write here
├── assertions.json           7 all checks
├── output/<video>.spec.ts    8 the test
├── report.md                 9
└── cache/                    Claude's answers, by request

registry/<app>/
├── registry.json             screens and widgets, shared by all runs of the app
└── crops/                    a picture of every widget
```

A stage never changes a file of an earlier stage. A file a person edited is moved
to `name.1.json` before a new one takes its place.

Regions are `[x0, y0, x1, y1]` from 0 to 1. In `windows.json` they refer to the
recording, in the registry to the 1280x800 canvas. Points are pixels of the
recording.

## run.json

`stage` is the last thing that finished or the gate that waits: `uploaded`,
`segmented`, `awaiting_labels`, `labeled`, `awaiting_review`,
`awaiting_validation`, `validated`, `done`. A failure goes to `error` and leaves
the stage as it is, so `resume` tries again.

```json
{
  "run_id": "2026-12-25_145804_kopi",
  "app": "kopi",
  "input_video": "input/kopi.mp4",
  "start_url": "https://staging.example.com",
  "stage": "awaiting_review",
  "error": null,
  "usage": {
    "questions": {"discover": 7, "classify": 12, "ground": 11},
    "input_tokens": 109689,
    "output_tokens": 11066
  },
  "counts": {"frames": 215, "windows": 12, "flagged": 0}
}
```

## windows.json

```json
{
  "fps": 10,
  "total_frames": 215,
  "windows": [{
    "index": 0,
    "frame_range": [14, 14],
    "type": "discrete",
    "direction": null,
    "frame_before": "frames/000013.png",
    "frame_after": "frames/000014.png",
    "diff_region": [0.1812, 0.29, 0.4813, 0.36]
  }]
}
```

`type` is `discrete`, or `continuous` for a scroll with its `direction`.

## states.json

One entry per still frame. Window `k` acts on state `k` and leads to state
`k + 1`.

```json
[{"frame": "frames/000013.png", "screen": "login", "overlay": null, "scrolled": false, "error": null}]
```

## registry.json

You may edit this file.

```json
{
  "screens": [{"screen": "login", "description": "...", "url": null, "overlays": []}],
  "elements": [{
    "element_id": "btn_sign_in",
    "screen": "login",
    "overlay": null,
    "role": "button",
    "visible_text": "Sign in",
    "description": "Wide dark button under the password field.",
    "dynamic_content": false,
    "expected_region": [0.1672, 0.61, 0.8328, 0.67],
    "reference_image": "crops/btn_sign_in.png",
    "locator": "getByTestId('sign-in')"
  }]
}
```

- `dynamic_content`: the text or picture differs between users or visits.
- `expected_region`: null if the widget was only seen after scrolling.
- `locator`: Playwright without `page.`, or null.

## actions.*.json

The same list in `actions.proposed.json`, `gate_b/actions.json` and
`actions.reviewed.json`.

```json
[{
  "step": 2,
  "window": 1,
  "at": 2.8,
  "screen": "login",
  "overlay": null,
  "frame_before": "frames/000027.png",
  "frame_after": "frames/000042.png",
  "action": "type",
  "element_id": "txt_email",
  "locator": null,
  "typed_text": "budi@example.com",
  "point": [424, 261],
  "confidence": 0.95,
  "alternatives": [],
  "escalated": false,
  "needs_review": false,
  "reasoning": "The email field now holds an address."
}]
```

- `action`: `tap`, `double_tap`, `hover`, `type`, `press_enter`, `select`,
  `scroll` or `none`.
- `locator`: for this step only. It wins over the registry. ocast fills it in when it
  recognizes a widget that is not in the registry.
- `typed_text`: `{{NAME}}` is read from the environment when the test runs.
- An inserted step needs only `action` and a target:
  `{"action": "tap", "locator": "getByTestId('help')"}`. Its `window` is null.

## validations.txt

`@step <number> <sentence>`, one per line. Lines that start with `#` are ignored.
`@step ?` marks a sentence whose step was removed at Gate B: give it a number or delete it.

## assertions.json

```json
[
  {"after_step": 10, "source": "auto", "type": "visible", "element_id": "hdr_cart", "expected": null},
  {"after_step": 10, "source": "the total is 150000", "type": "text_equals", "element_id": "lbl_total", "expected": "Rp150.000"}
]
```

`type`: `visible`, `not_visible`, `enabled`, `text_equals`, `text_contains`,
`count_equals` or `url_matches`. A new type also needs a line in `generate.py`.
