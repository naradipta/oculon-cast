# Roadmap

Last updated: 2026-12-26

## Known so far

Real Claude, no corrections at Gate A or B. The three public apps ran from start to
finish with the current code on 2026-12-26. The demo's answers are from the evening
before; only its test was generated again.

| | Demo | Sauce Demo | TodoMVC | Toolshop |
|---|---|---|---|---|
| Actions found | 12 of 12 | 17 of 19 | 11 of 12 | 8 of 8 |
| Wrong actions | 0 | 0 | 0 | 0 |
| Steps marked for review | 0 | 3 | 2 | 2 |
| Questions to Claude | about 33 | 75 | 41 | 52 |
| Minutes, three at a time | 2 (alone) | 6.5 | 2.7 | 5.5 |
| Test on the real app | passes | passes | passes | passes after 2 locators by hand |

- The demo's count includes one late page load that is rightly no action.
- The 3 missed actions are taps on a field right before typing in it. They look like a
  moving pointer, and the test works without them.
- Toolshop needed a locator for the "+" button, which is an icon, and for a step label
  that looks like "1 CART" but is written "Cart".
- Only the demo test was tried on broken versions of the app: wrong total, failed
  order, dialog that does not open. It fails on each for the right reason.
- The recordings were made by a script with calm pauses. A person's recording is harder.

## Next: a real app

These are practice apps. Record a flow you know by heart in your own app, 10 to 15
actions, correct the steps at Gate B, then run `ocast eval`. Every reviewed run after
that adds to the number.

## After the number is known

These trade accuracy for a smaller share of the plan's limits, so do not start
before there is accuracy to compare with.

| Idea | Saves | Risk |
|---|---|---|
| Send one full frame plus a crop of what changed, instead of two frames | about 40% of grounding | low |
| Compare frames by hash, and ask Haiku only about new ones | a third of the questions | low |
| Ground with Haiku first, Sonnet if in doubt | about a third of grounding | medium |
| Smaller canvas than 1280x800 | 40% of image tokens | **high**: small widgets get lost |

A trained screen classifier was rejected: it needs labelled data for every app
and every redesign, which is the problem this project avoids.

## Not in v1

| | Comes back when |
|---|---|
| Appium output, mobile recordings | someone needs a mobile test. Add an emitter next to `generate.py` and a locator field. |
| Registry crawler | probably never. An app you can crawl is an app you can record with Playwright codegen. |
| Web UI | people who do not use a terminal need the gates |
| Drag, long press, several tabs | a real recording needs them |

## Decided

- **2026-12-25** Playwright (TypeScript) is the first output.
- **2026-12-25** Haiku 5.5 classifies, Sonnet 5.6 does the rest.
- **2026-12-25** Free to run: Claude Code on the user's plan, no paid API.
- **2026-12-25** Meant to run on a server with 8 GB of memory.

## Open

1. **Where do recordings come from?** If every flow can be recorded with
   Playwright codegen, that is exact and free, and this project is not needed
   for it. It earns its place on QA sessions, bug report videos, third-party
   apps and old recordings.
2. **Will `claude -p` stay part of the plan?** Anthropic announced a separate
   monthly credit for it in 2026 and then
   [paused that](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan).
   If it returns, ocast stops before paid credits are used, but runs per month
   would be limited.
3. **Trademark.** Several unrelated software companies use "Oculon". Fine for
   internal or open-source use. Do a class 42 search before selling anything.
