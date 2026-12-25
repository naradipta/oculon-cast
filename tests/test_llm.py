from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from conftest import NO_ANSWER, reply
from oculoncast import config, llm
from oculoncast.llm import Claude, ResponseError, ServiceError, claude_code

SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
    "additionalProperties": False,
}
QUESTION = {
    "model": "claude-sonnet-5-6", "effort": "medium", "system": "rules",
    "content": [{"type": "text", "text": "hi"}], "schema": SCHEMA,
}  # fmt: skip


def ask(claude, **overrides):
    question = {
        "stage": "ground",
        "route": config.GROUND,
        "system": "rules",
        "content": [{"type": "text", "text": "hi"}],
        "schema": SCHEMA,
        "parse": lambda data: data["ok"],
    }
    return claude.ask(**{**question, **overrides})


def test_returns_the_parsed_output(make_claude):
    claude, fake = make_claude([{"ok": True}])
    assert ask(claude) is True
    assert fake.questions == [QUESTION]


def test_output_the_parser_rejects_is_asked_for_once_more(make_claude):
    claude, fake = make_claude([{"nope": 1}, {"ok": True}])
    assert ask(claude) is True
    assert len(fake.questions) == 2


def test_gives_up_after_the_second_bad_answer(make_claude):
    claude, _ = make_claude([{"nope": 1}, NO_ANSWER])
    with pytest.raises(ResponseError, match="error_max_structured_output_retries"):
        ask(claude)


def test_refusal_is_not_retried(make_claude):
    claude, fake = make_claude([reply(stop_reason="refusal")])
    with pytest.raises(ResponseError, match="declined"):
        ask(claude)
    assert len(fake.questions) == 1


def test_every_attempt_counts_for_its_stage(make_claude, state):
    claude, _ = make_claude([{"nope": 1}, {"ok": True}])
    ask(claude)
    assert state.usage == {"questions": {"ground": 2}, "input_tokens": 2000, "output_tokens": 200}


def test_the_same_question_is_never_asked_twice(make_claude, state):
    claude, fake = make_claude([{"ok": True}, {"ok": False}])
    assert ask(claude) is True
    assert ask(claude) is True
    assert (len(fake.questions), state.usage["questions"]) == (1, {"ground": 1})
    assert ask(claude, system="other rules") is False


def test_an_unusable_answer_is_not_kept(make_claude):
    claude, fake = make_claude([{"nope": 1}, {"nope": 1}, {"ok": True}])
    with pytest.raises(ResponseError):
        ask(claude)
    assert ask(claude) is True


# --- The installed Claude Code, replaced by a program that notes how it was called ---

PROGRAM = """\
#!{python}
import json, os, pathlib, sys
here, args = pathlib.Path(__file__).parent, sys.argv[1:]
if args == ["auth", "status"]:
    print(json.dumps({{"authMethod": (here / "login").read_text()}}))
    sys.exit()
call = {{"args": args, "stdin": json.loads(sys.stdin.read()), "env": dict(os.environ), "files": os.listdir()}}
call["system"] = pathlib.Path(args[args.index("--system-prompt-file") + 1]).read_text()
(here / "call.json").write_text(json.dumps(call))
print((here / "output").read_text())
"""
ALLOWED = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "isUsingOverage": False}}


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """Puts the stand-in on the PATH. Returns a function that sets the login and the output."""
    program = tmp_path / "claude"
    program.write_text(PROGRAM.format(python=sys.executable))
    program.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    llm._require_plan.cache_clear()

    def setup(*events: dict, login: str = "claude.ai") -> Path:
        (tmp_path / "login").write_text(login)
        (tmp_path / "output").write_text("\n".join(map(json.dumps, events)))
        return tmp_path / "call.json"

    yield setup
    llm._require_plan.cache_clear()


def test_claude_code_gets_the_question_and_nothing_else(installed, monkeypatch):
    call = installed({"type": "system", "subtype": "init"}, ALLOWED, reply({"ok": True}))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "plan")
    assert claude_code(QUESTION)["structured_output"] == {"ok": True}

    seen = json.loads(call.read_text())
    options = dict(zip(seen["args"], seen["args"][1:]))
    assert (options["--model"], options["--effort"]) == ("claude-sonnet-5-6", "medium")
    assert json.loads(options["--json-schema"]) == SCHEMA
    assert options["--tools"] == "" and "--safe-mode" in options
    assert seen["system"] == "rules"
    assert seen["stdin"]["message"] == {"role": "user", "content": QUESTION["content"]}
    assert seen["files"] == ["system.txt"]
    assert seen["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == "plan"


@pytest.mark.parametrize("name", ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK"])
def test_what_would_be_billed_never_reaches_claude_code(installed, monkeypatch, name):
    call = installed(reply({"ok": True}))
    monkeypatch.setenv(name, "1")
    claude_code(QUESTION)
    assert name not in json.loads(call.read_text())["env"]


@pytest.mark.parametrize(
    "login,problem", [("none", "not signed in"), ("api_key", "billed per use"), ("console", "billed per use")]
)
def test_without_a_plan_nothing_is_asked(installed, login, problem):
    call = installed(reply({"ok": True}), login=login)
    with pytest.raises(ServiceError, match=problem):
        claude_code(QUESTION)
    assert not call.exists()


@pytest.mark.parametrize(
    "limit,stops",
    [
        ({"isUsingOverage": True}, True),
        ({"overageStatus": "allowed", "unifiedWindows": {"five_hour": {"utilization": 0.99}}}, True),
        ({"overageStatus": "allowed", "unifiedWindows": {"five_hour": {"utilization": 0.5}}}, False),
        ({"overageStatus": "rejected", "unifiedWindows": {"five_hour": {"utilization": 0.99}}}, False),
    ],
)
def test_stops_before_paid_credits_take_over_but_keeps_the_answer(installed, state, tmp_path, limit, stops):
    installed({"type": "rate_limit_event", "rate_limit_info": limit}, reply({"ok": True}))
    claude = Claude(state, tmp_path / "cache")
    assert ask(claude) is True
    if stops:
        with pytest.raises(ServiceError, match="paid credits"):
            ask(claude, system="other rules")
    else:
        assert ask(claude, system="other rules") is True
    assert ask(claude) is True  # answered already, so it is always there


def test_what_claude_code_reports_is_passed_on(installed):
    limit = "You've hit your session limit"
    installed(reply(is_error=True, stop_reason="stop_sequence", terminal_reason="api_error", result=limit))
    with pytest.raises(ServiceError, match=limit):
        claude_code(QUESTION)


def test_no_output_at_all_is_an_error(installed):
    installed()
    with pytest.raises(ServiceError, match="without an answer"):
        claude_code(QUESTION)


def test_a_missing_claude_code_is_named(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    llm._require_plan.cache_clear()
    with pytest.raises(ServiceError, match="not installed"):
        claude_code(QUESTION)
