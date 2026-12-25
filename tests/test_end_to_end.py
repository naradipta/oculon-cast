"""The whole way: a real recording in, a Playwright test out, and that test run against the app.

Only Claude is scripted (kopi.py). The video, the gate pages, the command line
and the browser that runs the result are real.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from playwright.sync_api import Browser, sync_playwright

from conftest import FakeClaude
from demo.record import APP, serve
from kopi import GROUNDED, Kopi, check, did
from oculoncast.cli import main
from oculoncast.llm import ServiceError

HERE = Path(__file__).parent
VIDEO = HERE / "fixtures/kopi.mp4"
NODE = HERE / "demo/node_modules"
LOCATORS = {
    "txt_email": "getByTestId('email')",
    "txt_password": "getByTestId('password')",
    "chk_remember": "locator('#remember')",
    "btn_sign_in": "getByTestId('sign-in')",
    "btn_add_papua": "getByTestId('add-papua')",
    "lnk_cart": "page.getByTestId('cart-link');",
    "hdr_beans": "getByRole('heading', { name: 'Beans' })",
    "hdr_cart": "getByRole('heading', { name: 'Cart' })",
    "hdr_place_order": "getByRole('heading', { name: 'Place this order?' })",
    "lbl_added": "getByRole('status')",
    "lbl_total": "getByTestId('total')",
    "btn_checkout": "getByTestId('checkout')",
    "btn_confirm_order": "getByTestId('confirm-order')",
    "lbl_success": "getByTestId('success-banner')",
}

needs_node = pytest.mark.skipif(not NODE.exists(), reason="run `npm install` in tests/demo first")


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture(scope="module")
def site():
    server, url = serve()
    yield url
    server.shutdown()


def run_spec(spec: Path, url: str, **env: str) -> subprocess.CompletedProcess:
    folder = spec.parent
    if not (folder / "node_modules").exists():
        (folder / "node_modules").symlink_to(NODE)
        (folder / "playwright.config.ts").write_text("export default { timeout: 15000, expect: { timeout: 2500 } };")
    return subprocess.run(
        ["node_modules/.bin/playwright", "test", spec.name, "--reporter=line"],
        cwd=folder, env={**os.environ, "START_URL": url, **env}, capture_output=True, text=True, timeout=90,
    )  # fmt: skip


class Desk:
    """Someone working with the command line and the gate pages."""

    def __init__(self, workspace: Path, browser: Browser, claude: FakeClaude):
        self.workspace, self.browser, self.claude = workspace, browser, claude

    def ocast(self, *args: str) -> int:
        return main(list(args), send=self.claude, workspace=self.workspace)

    @property
    def run_dir(self) -> Path:
        [run_dir] = (self.workspace / "runs").iterdir()
        return run_dir

    def read(self, name: str):
        return json.loads((self.run_dir / name).read_text())

    @property
    def stage(self) -> str:
        return self.read("run.json")["stage"]

    def on_page(self, path: str, work) -> None:
        """Open a gate page, do the work, save, and put the download where the page says."""
        page = self.browser.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto((self.run_dir / path).as_uri())
        work(page)
        with page.expect_download() as download:
            page.locator("#save").click()
        download.value.save_as((self.run_dir / path).parent / download.value.suggested_filename)
        page.close()
        assert errors == []


def offline(question: dict) -> Exception:
    return ServiceError("Claude Code: Connection error")


@pytest.fixture(scope="module")
def segmented(tmp_path_factory, browser, site) -> Path:
    """A run that got through the video and then lost its connection. Each test continues a copy."""
    desk = Desk(tmp_path_factory.mktemp("segmented"), browser, FakeClaude(offline))
    assert desk.ocast("run", str(VIDEO), "--app", "kopi", "--url", site) == 2
    assert desk.stage == "segmented" and "Connection error" in desk.read("run.json")["error"]
    return desk.workspace


def continued(segmented: Path, workspace: Path, browser: Browser, script) -> Desk:
    shutil.copytree(segmented, workspace, dirs_exist_ok=True)
    desk = Desk(workspace, browser, FakeClaude(script))
    assert desk.ocast("resume", desk.run_dir.name) == 0
    assert desk.read("run.json")["error"] is None
    return desk


@pytest.fixture(scope="module")
def finished(segmented, tmp_path_factory, browser) -> Desk:
    """A run taken through all three gates by hand. The AI gets one step wrong on the way."""
    unsure = did("tap", "btn_sign_in", (281, 448), confidence=0.4, alternatives=["chk_remember"])
    grounded = [*GROUNDED[:4], unsure, unsure, *GROUNDED[5:]]
    checks = {
        "the total is 150000": check("text_equals", "lbl_total", "Rp150.000"),
        "a success message appears": check("text_contains", "lbl_success", "Order placed"),
        "the cart opens": check("visible", "hdr_cart"),  # checked already
    }
    desk = continued(segmented, tmp_path_factory.mktemp("work"), browser, Kopi(checks, grounded))
    assert desk.stage == "awaiting_labels"

    def name_widgets(page):
        rows = page.locator("tbody tr")
        assert rows.count() == 21
        for row in rows.all():
            element_id = row.get_by_label("Element id").input_value()
            row.get_by_label("Playwright locator").fill(LOCATORS.get(element_id, ""))
            if element_id == "btn_add_gayo":
                row.get_by_label("Keep this widget").uncheck()

    desk.on_page("gate_a/widgets.html", name_widgets)
    assert desk.ocast("resume", desk.run_dir.name) == 0
    assert desk.stage == "awaiting_review"

    def correct_step(page):
        first = page.locator("details").first
        assert "5. tap btn_sign_in" in first.locator("summary").inner_text()  # the doubtful one comes first
        assert page.locator("details[open]").count() == 1
        assert first.locator("img").first.evaluate("i => i.decode().then(() => i.naturalWidth)") == 1280
        first.get_by_role("button", name="Use chk_remember").click()
        assert page.locator("#problems").inner_text() == ""

    desk.on_page("gate_b/actions.html", correct_step)
    assert desk.ocast("resume", desk.run_dir.name) == 0
    assert desk.stage == "awaiting_validation"

    with (desk.run_dir / "gate_c/validations.txt").open("a") as file:
        file.write("@step 10  the total is 150000\n@step 12  a success message appears\n@step 10  the cart opens\n")
    assert desk.ocast("resume", desk.run_dir.name) == 0
    assert desk.stage == "done"
    return desk


def spec_of(desk: Desk) -> Path:
    return desk.run_dir / "output/kopi.spec.ts"


def test_the_generated_test_has_every_action_and_nothing_to_review(finished):
    steps = finished.read("actions.reviewed.json")
    truth = json.loads((HERE / "fixtures/kopi.truth.json").read_text())
    assert [(s["action"], s["element_id"]) for s in steps if s["action"] != "none"] == [
        (t["action"], t["element_id"]) for t in truth
    ]
    code = spec_of(finished).read_text()
    assert "REVIEW" not in code
    assert "rahasia123" not in code
    assert "To review (0)" in (finished.run_dir / "report.md").read_text()


def test_the_checks_follow_the_right_steps(finished):
    found = [(c["after_step"], c["type"], c["element_id"]) for c in finished.read("assertions.json")]
    assert found == [
        (6, "visible", "hdr_beans"),  # not step 7: the page loaded late, the tap caused it
        (9, "visible", "lbl_added"),
        (10, "visible", "hdr_cart"),
        (11, "visible", "hdr_place_order"),
        (12, "visible", "lbl_success"),
        (10, "text_equals", "lbl_total"),
        (12, "text_contains", "lbl_success"),
    ]


def test_every_question_is_counted(finished):
    asked = finished.read("run.json")["usage"]["questions"]
    assert asked == {"discover": 7, "classify": 12, "ground": 12, "checks": 3}
    assert f"Questions to Claude: {sum(asked.values())}" in (finished.run_dir / "report.md").read_text()


def test_the_correction_shows_up_in_the_score(finished, capsys):
    capsys.readouterr()
    assert finished.ocast("eval") == 0
    output = capsys.readouterr().out
    assert "Right element:       90% (9 of 10)" in output
    assert "Sure but wrong:      0% (0 of 10)" in output


@needs_node
def test_the_generated_test_passes_on_the_app(finished, site):
    result = run_spec(spec_of(finished), site, PASSWORD="rahasia123")
    assert result.returncode == 0, result.stdout + result.stderr


@needs_node
@pytest.mark.parametrize(
    "file,good,bad,symptom",
    [
        ("cart.html", "s + p, 0)", "s + p, 5)", "Rp150.005"),
        ("done.html", "Order placed. Thank you!", "Something went wrong", "Something went wrong"),
        ("cart.html", 'role="dialog"', 'role="dialog" hidden', "Place this order?"),
    ],
    ids=["wrong total", "failed order", "dialog does not open"],
)
def test_the_generated_test_fails_on_a_broken_app(finished, tmp_path, file, good, bad, symptom):
    broken = tmp_path / "app"
    shutil.copytree(APP, broken)
    text = (broken / file).read_text()
    assert good in text
    (broken / file).write_text(text.replace(good, bad))
    spec = tmp_path / "kopi.spec.ts"
    shutil.copy(spec_of(finished), spec)
    server, url = serve(broken)
    try:
        result = run_spec(spec, url, PASSWORD="rahasia123")
    finally:
        server.shutdown()
    assert result.returncode == 1 and symptom in result.stdout


@needs_node
def test_a_missing_password_is_named(finished, site):
    result = run_spec(spec_of(finished), site)
    assert result.returncode == 1 and "Set PASSWORD before running this test" in result.stdout


def test_repeating_a_run_asks_nothing_and_keeps_the_review(finished, capsys):
    asked, before = len(finished.claude.questions), spec_of(finished).read_text()
    assert finished.ocast("rerun", finished.run_dir.name, "--from", "ground") == 0
    assert finished.stage == "awaiting_review"
    assert json.loads((finished.run_dir / "gate_b/actions.1.json").read_text())[4]["element_id"] == "chk_remember"
    capsys.readouterr()
    finished.ocast("eval")
    assert "9 of 10" in capsys.readouterr().out  # still measured against what the person said

    (finished.run_dir / "gate_b/actions.1.json").rename(finished.run_dir / "gate_b/actions.json")
    assert finished.ocast("resume", finished.run_dir.name) == 0
    assert finished.ocast("resume", finished.run_dir.name) == 0  # validations.txt kept what was written
    assert spec_of(finished).read_text() == before
    assert len(finished.claude.questions) == asked


def test_what_a_person_wrote_into_the_test_is_kept_aside(finished, tmp_path, browser, capsys):
    shutil.copytree(finished.workspace, tmp_path, dirs_exist_ok=True, symlinks=True)
    desk = Desk(tmp_path, browser, FakeClaude([]))
    spec_of(desk).write_text("// mine")
    assert desk.ocast("rerun", desk.run_dir.name, "--from", "generate") == 0
    assert (desk.run_dir / "output/kopi.spec.1.ts").read_text() == "// mine"
    assert desk.ocast("rerun", desk.run_dir.name, "--from", "generate") == 0
    assert len(list((desk.run_dir / "output").glob("kopi*.ts"))) == 2  # nothing changed, nothing kept

    spec_of(desk).unlink()  # moved to a real project
    assert desk.ocast("status", desk.run_dir.name) == 0
    (tmp_path / "runs/broken").mkdir()
    (tmp_path / "runs/broken/run.json").write_text("{}")
    capsys.readouterr()
    assert desk.ocast("list") == 0
    output = capsys.readouterr().out
    assert "_kopi  done  kopi" in output and "broken" in output


@needs_node
def test_without_any_locator_the_test_is_marked_but_still_runs(segmented, tmp_path, browser, site):
    """Recordings of apps nobody can instrument: only role, label and text are known."""
    desk = continued(segmented, tmp_path, browser, Kopi())
    assert desk.ocast("resume", desk.run_dir.name, "--accept-proposed") == 0
    assert desk.ocast("resume", desk.run_dir.name) == 0
    assert desk.ocast("resume", desk.run_dir.name) == 0
    code = spec_of(desk).read_text()
    assert "REVIEW: locator guessed from the visible text, 7 look the same" in code
    result = run_spec(spec_of(desk), site, PASSWORD="rahasia123")
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_known_app_skips_gate_a(finished, segmented, tmp_path, browser):
    shutil.copytree(finished.workspace / "registry", tmp_path / "registry")
    script = Kopi()
    names = ["login"] * 7 + ["products"] * 2 + ["products", "cart", "cart", "done"]
    overlays = ["none"] * 9 + ["toast_added", "none", "modal_confirm_order", "none"]
    script.scripts["You recognize"] = [
        {"screen": name, "overlay": overlay, "confidence": 0.95} for name, overlay in zip(names, overlays)
    ]
    script.scripts["You list"] = []
    assert continued(segmented, tmp_path, browser, script).stage == "awaiting_review"


@pytest.mark.parametrize(
    "args,problem",
    [
        (["status", "nope"], "run not found"),
        (["run", "nope.mp4", "--app", "kopi"], "video not found"),
        (["run", str(VIDEO), "--app", "../x"], "invalid app name"),
        (["registry", "show", "--app", "../x"], "invalid app name"),
        (["eval"], "no reviewed runs"),
    ],
)
def test_mistakes_get_a_message_not_a_traceback(tmp_path, capsys, args, problem):
    assert main(args, send=FakeClaude([]), workspace=tmp_path) == 2
    assert problem in capsys.readouterr().err
