# Architecture

Python runs the stages in a fixed order and asks Claude at four points. Claude
never decides what happens next, so the same video always takes the same path,
the number of questions has an upper bound, and every step leaves a file to look at.

```
1 upload     copy the video into runs/<id>/                       no AI
2 segment    frames → changes → action windows                    no AI
3 discover   which screen is each still frame?                    Haiku
             what is on the screens nobody named yet?             Sonnet
  ⏸ GATE A   a person names the new widgets → registry
5 ground     what did the user do in each window, and to what?    Sonnet
             doubtful → second look with close-ups                Sonnet
6 steps      actions.proposed.json                                no AI
  ⏸ GATE B   a person corrects the steps
7 checks     from screen changes                                  no AI
  ⏸ GATE C   from a person's own words                            Sonnet
8 generate   the .spec.ts                                         no AI
9 report     what to review                                       no AI
```

Classification (stage 4 in older documents) is part of stage 3: a widget search
only makes sense on a screen that turned out to be unknown.

`pipeline.py` holds this order. Each stage is a function that reads files,
writes new files and returns the name of the stage the run is now in.

## Vision by Claude, pixels by ffmpeg and Pillow

Everything about *meaning* goes to Claude. There are no template libraries, OCR
or trained models, because those need work for every app and every redesign.
Pillow and ffmpeg only answer questions about pixels: did something change,
where, and did it move.

## Segment: windows, not similar-frame removal

Removing similar frames gives 20 scroll steps for one scroll. Instead, changed
frames that follow each other closely form one **window**: one candidate action.

- A change is a count of changed pixels in a 320x200 thumbnail, not an average
  over the frame. One typed character is enough.
- A change smaller than a digit, measured on the full-size frame, is a blinking caret or the
  end of a progress bar.
- A small part of the screen that keeps changing for seconds is an animation, such as a
  turning logo, and is left out. Otherwise the screen is never still, and all actions
  on that page melt into one window.
- A window is a scroll only if neighbouring frames match a shifted copy of each
  other. Duration says nothing: a page that loads slowly is not a scroll.

Known gap: a tap that changes nothing on screen, on a disabled button for
example, leaves no window. Insert it at Gate B.

## Discover and Gate A

Haiku looks at every still frame and picks a known screen, or `UNKNOWN`. Sonnet
sees only the unknown ones and lists their widgets with a name, role, text,
description and box. A person confirms the names in one offline HTML page. The
result goes into `registry/<app>/registry.json`, shared by all recordings of the
app, so a second recording asks only about what is new.

Dialogs, menus and toasts are **overlays** of a screen, not screens.

A page can hold still before it is complete: fields without labels, then the
labels. If a new screen has a field without any text, the next still frame of it is
listed once more and replaces the first list, even if Haiku does not recognize it.

A long page looks different further down. When Haiku does not recognize it but Sonnet
does, the screen's description grows by what Sonnet saw, so it is recognized from then
on. Sonnet is told what is listed already and adds only what is new.

An empty locator is fine. For a recorded third-party app nobody has one.

## Ground

One call per window: the frame before, the frame after, where the change was,
what the previous step was, and the screen's widgets as text in the cached
system prompt. Text is enough to recognize "orange button, bottom right,
Checkout", costs less than pictures, and does not confuse similar widgets.

- A scroll on the same screen needs no call. Its direction was measured.
- `none` is an allowed answer: a slow response makes a second window without a
  second action.
- An answer is **doubtful** if the confidence is under 0.75, there is no
  element, or the point lies outside the area where that element is known to be.
  The last test does not rely on the model's opinion of itself. Doubtful answers
  get one second look with close-ups of at most 3 candidates. Still doubtful:
  `needs_review`. After the second look the position only counts among widgets that
  look the same, because a list that grows moves everything below it.
- Some widgets appear only after the screen was listed, such as "Remove" after
  "Add". Then the answer has no element, but its text, and the step gets a guessed
  locator of its own for a person to confirm.
- An unusable answer flags that step and the run goes on. If Claude cannot be
  reached, the run stops, and `resume` tries again.

Frames are letterboxed to 1280x800 before they are sent, and `FrameGeometry`
converts the answer back to pixels of the recording. Without this they would be
resized on the way and all positions would drift.

## Gate B

The AI's steps stay untouched in `actions.proposed.json`. The person's version
goes to `actions.reviewed.json`. The difference is the accuracy, which
`ocast eval` prints without any AI call. Because the review stays valid, a new
prompt or model can be scored at once: `rerun --from ground`, then `eval`.

## Checks

A test without checks passes on a broken app. Two sources:

- **Screen changes.** A step that opened a screen or a dialog must do so again.
  The check is the page's path if known, else its heading, else a text that no
  other screen shows. If only an icon is special to that screen, the test asks a person
  to write the check. Texts that change between visits and logos are not used.
- **A person's sentences.** Claude sees the sentence *and* the screenshot after
  the step, so 150000 becomes `Rp150.000` if the app writes it that way. The
  value always comes from the sentence, even if the screen shows another one.

There are seven check types and no free-form code. If a sentence fits no widget,
ocast asks and names the closest ones.

## Generate

Pure Python: the same input gives the same file. Locators, best first:

1. the step's own locator (Gate B)
2. the registry's locator (Gate A)
3. label or text, from what is visible → `REVIEW`
4. position on the screen → `REVIEW`

For 3 (`locators.py`): a picture shows the text of a widget, not its HTML. What looks
like a button may be a link, and a title plain text. So the text decides, and the role
only tells apart widgets with the same text. White space around the text is allowed,
because Playwright compares patterns with the raw HTML. Lookalikes get `.nth()`, numbers in
changing texts become a pattern, and a link may have a counter after its name.
Scrolls produce no code, since Playwright scrolls to what it needs. Hidden input
becomes `{{PASSWORD}}` and is read from the environment; if it is not set, the
test stops and says so.

## Talking to Claude

`llm.py` is the only module that does. It runs the installed Claude Code once per
question (`claude -p`), on the user's own plan, so there is no key and no bill.

- Claude Code gets no tools, no settings and an empty folder. It answers one
  question in a fixed JSON schema and exits.
- Nothing may be billed. Before the first question the sign-in is checked: only a
  Claude plan passes. API keys and cloud accounts are taken out of the
  environment, because `claude -p` would prefer them. If the plan's limit is used
  up and paid credits take over, the run stops.
- Schemas are fixed. Ids are checked in Python, with one retry.
- Answers are stored in `cache/`, keyed by the whole question.
- `run.json` counts the questions and tokens. They are free, but the plan has
  limits.

A local model was considered. One that reads screenshots well needs more memory
than the 8 GB server this is meant for.

## Limits

1. **Accuracy is measured on one demo app and three public practice apps**
   ([numbers](ROADMAP.md)). Your app may be denser.
2. Registries age. After a redesign, many `UNKNOWN` screens and doubtful steps
   mean: name the widgets again.
3. What the video does not show is lost: hidden text, taps without effect.
4. A video or animation on more than a quarter of the screen hides the actions made
   while it plays.
5. A position on the screen is only right if the recording shows nothing but the page, at
   its real size. On a Mac with a Retina display a recording has twice as many pixels, so
   give icon buttons a real locator.
6. A widget that appears only after scrolling has no known position, so the
   position test does not apply to it.
