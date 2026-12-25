# Oculon Cast

**Turn a screen recording into a Playwright test, using vision alone.**

Give it a video of someone using a web app. It finds the actions, works out
which element each one touched, and writes a `.spec.ts` you can run. The
recorded session needs no instrumentation, so QA sessions and bug report videos
work too.

**It costs nothing to run beyond a Claude plan you already have.** The AI part
goes through the installed Claude Code. There is no API key and no bill per use.

**[Panduan lengkap dalam bahasa Indonesia](docs/PANDUAN.md)**: installing, a first try with
the sample recording, every gate with pictures, and what to do when something fails.

*oculus* (eye) + *cast* (screencast).

```
recording ─► action windows ─► screens and widgets ─► steps ─► checks ─► kopi.spec.ts
              ffmpeg, Pillow     Claude + you          Claude + you  you
```

You check the result at three points, because the AI is not always right:

| Gate | You do | Why |
|---|---|---|
| **A** Widgets | Confirm names, add real locators if you know them | Once per screen. Later recordings of the same app skip it. |
| **B** Steps | Fix what the AI misread, least certain first | Two minutes here beat debugging a flaky test. |
| **C** Checks | Say in your own words what must be true | A recording has clicks. A test needs checks. |

## Install

Needs Python 3.11+, `ffmpeg`, and
[Claude Code](https://code.claude.com/docs/en/setup) signed in with a Claude plan
(Pro is enough).

```bash
git clone -b feat/complete-pipeline https://github.com/naradipta/oculon-cast.git
cd oculon-cast
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
claude auth login
```

Try it with the 22-second sample: `ocast run tests/fixtures/kopi.mp4 --app kopi`.

Frames of the recording are sent to Claude. Record with test data, not with real
customer data.

ocast refuses to start if Claude Code is signed in with an API key or a cloud
account, ignores `ANTHROPIC_API_KEY`, and stops when your plan's limit is used up
and paid credits would take over. Wait for the limit to reset, then
`ocast resume <id>`: nothing is asked twice.

### On a server

The AI does not run on your machine, so 8 GB of memory is more than enough: ocast and
Claude Code each peak below 200 MB. On Debian or Ubuntu:

```bash
sudo apt install python3-venv ffmpeg
curl -fsSL https://claude.ai/install.sh | bash
claude setup-token                       # on a computer with a browser; valid for a year
export CLAUDE_CODE_OAUTH_TOKEN=...       # on the server
```

The gates are files, so a script or an agent can pass them too: `--accept-proposed`
at Gate A, edit `gate_b/actions.json`, append to `gate_c/validations.txt`. `ocast`
exits with 0 when it needs you or is done, and with 2 when something is wrong.

A personal plan is for your own use. If the server answers for other people,
[Anthropic's terms](https://code.claude.com/docs/en/legal-and-compliance) ask for
API access instead.

## Use

```bash
ocast run kopi.mp4 --app kopi --url https://staging.example.com
```

The run stops at each gate and prints what to do and how to go on:

1. **Gate A.** Open `gate_a/widgets.html` in a browser, check the names, save the
   file it gives you as `gate_a/widgets.labeled.json`, then `ocast resume <id>`.

   ![Gate A: each widget with its picture, name, role and text](docs/images/gate-a.png)

   In a hurry, `ocast resume <id> --accept-proposed` keeps the proposed names.
2. **Gate B.** Open `gate_b/actions.html`, fix the steps, save as
   `gate_b/actions.json` (or edit that file by hand), then `ocast resume <id>`.

   ![Gate B: a step with the frames before and after, and a red dot where it was tapped](docs/images/gate-b.png)

3. **Gate C.** Write lines in `gate_c/validations.txt`, then `ocast resume <id>`:

   ```
   @step 10  the total is 150000
   @step 12  a success message appears
   ```

   Opening a new screen or dialog is checked already. If a sentence is unclear,
   ocast asks instead of guessing.

The result is `output/kopi.spec.ts` and a `report.md`:

```ts
  // 10. tap lnk_cart
  await page.getByTestId('cart-link').click();
  // check after 10: visible hdr_cart
  await expect(page.getByRole('heading', { name: 'Cart' })).toBeVisible();
  // check after 10: text_equals lbl_total
  await expect(page.getByTestId('total')).toHaveText("Rp150.000");
```

Run it in any project with Playwright Test 1.51 or newer:
`PASSWORD=... npx playwright test kopi.spec.ts`. Passwords are never read from the
video; the test takes them from the environment. `START_URL` overrides the
address.

**Lines marked `REVIEW`** are the ones to look at: a locator guessed from the
visible text, a screen position, or a step nobody confirmed. To fix locators for
good, put them in `registry/<app>/registry.json` and run
`ocast rerun <id> --from generate`.

## Commands

| Command | |
|---|---|
| `ocast run VIDEO --app NAME [--url URL]` | start with a new recording |
| `ocast resume ID [--accept-proposed]` | go on after a gate or a failure |
| `ocast rerun ID --from STAGE` | repeat from `segment`, `discover`, `ground`, `review`, `assert` or `generate` |
| `ocast status ID`, `ocast list` | where runs are |
| `ocast registry show --app NAME` | the named screens and widgets |
| `ocast eval [ID...]` | how often the AI was right, measured against your Gate B edits |

Everything is on disk in `runs/<id>/`, so a run can stop anywhere and go on
later. Claude's answers are kept there too: the same question is never asked
twice.

## Status

All stages work. With the real Claude and no corrections, on four recordings:

| App | Actions found | Generated test on the real app |
|---|---|---|
| Demo app in this repository | 12 of 12 | passes, and fails on three broken versions |
| Sauce Demo | 17 of 19 | passes |
| TodoMVC | 11 of 12 | passes |
| Toolshop | 8 of 8 | passes after writing 2 locators by hand |

No action was wrong. The 3 missed ones are taps on a field right before typing
in it, which the test does not need. These are practice apps, so your own may do
worse. Measure it: correct the steps at Gate B, then run `ocast eval`. Details
are in [docs/ROADMAP.md](docs/ROADMAP.md).

## Development

```bash
pip install -e ".[dev]" && playwright install chromium
(cd tests/demo && npm ci && npx playwright install chromium)
pytest                # Claude's answers are scripted, so this uses none of your plan
```

- [docs/PANDUAN.md](docs/PANDUAN.md): user guide in Indonesian
- [CLAUDE.md](CLAUDE.md): rules for changing this repository
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how it works and why
- [docs/SCHEMAS.md](docs/SCHEMAS.md): the files of a run
- [docs/ROADMAP.md](docs/ROADMAP.md): what is open
