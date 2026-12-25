"""The only module that talks to Claude: through the installed Claude Code, on the user's own plan.

Claude Code only answers questions here. It gets no tools, settings or project
files, and every answer follows a schema. Failures come in two kinds:

- ResponseError: this one answer is unusable. The caller flags the item and moves on.
- ServiceError: Claude is not available, or would cost money. The stage stops
  and can be resumed.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from contextlib import suppress
from functools import cache
from pathlib import Path
from typing import Any, Callable, TypeVar

from . import config
from .runstate import OcastError, RunState, read_json, write_json

T = TypeVar("T")
_UNUSABLE = (ValueError, KeyError, TypeError, IndexError)
_PLAN_LOGINS = ("claude.ai", "oauth_token")  # every other way to sign in is billed per use
_OWN_VARIABLES = ("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR")


class ResponseError(OcastError):
    pass


class ServiceError(OcastError):
    pass


class Claude:
    """Questions with a fixed answer format. The same question is never asked twice."""

    ATTEMPTS = 2

    def __init__(self, state: RunState, folder: Path, send: Callable[[dict], dict] | None = None):
        self._state = state
        self._folder = folder  # one file per answer; delete the folder to ask again
        self._send = send or claude_code
        self._limit_reached = False

    def ask(
        self,
        *,
        stage: str,
        route: config.ModelRoute,
        system: str,
        content: list[dict],
        schema: dict,
        parse: Callable[[dict], T],
    ) -> T:
        """Ask one question and return `parse(output)`.

        `parse` turns the raw output into a domain object and raises
        ValueError, KeyError or TypeError if it makes no sense.
        """
        question = {
            "model": route.model, "effort": route.effort, "system": system, "content": content, "schema": schema,
        }  # fmt: skip
        answered = self._folder / f"{hashlib.sha256(json.dumps(question).encode()).hexdigest()[:32]}.json"
        if answered.exists():
            with suppress(*_UNUSABLE):
                return parse(read_json(answered))

        problem = ""
        for _ in range(self.ATTEMPTS):
            if self._limit_reached:
                raise ServiceError("your Claude plan's limit is used up, and going on would use paid credits. "
                                   "Resume after it resets")  # fmt: skip
            result = self._send(question)
            self._limit_reached = result.get("limit_reached", False)
            self._state.add_usage(stage, result["usage"])
            if result["stop_reason"] == "refusal":
                raise ResponseError("Claude declined this question")
            if "structured_output" not in result:
                problem = f"no answer in the right format ({result['subtype']})"
                continue
            output = result["structured_output"]
            try:
                parsed = parse(output)
            except _UNUSABLE as exc:
                problem = f"unusable answer ({type(exc).__name__}: {exc})"
                continue
            write_json(answered, output)
            return parsed
        raise ResponseError(f"{problem}, after {self.ATTEMPTS} attempts")


def claude_code(question: dict) -> dict:
    """One question to the installed Claude Code. Returns its closing `result` message."""
    _require_plan()
    message = {"role": "user", "content": question["content"]}
    with tempfile.TemporaryDirectory() as folder:  # empty, so there is nothing to pick up from a project
        system = Path(folder) / "system.txt"
        system.write_text(question["system"], encoding="utf-8")
        done = _run(
            "-p", "--safe-mode", "--strict-mcp-config", "--no-session-persistence", "--tools", "",
            "--model", question["model"], "--effort", question["effort"],
            "--system-prompt-file", str(system), "--json-schema", json.dumps(question["schema"]),
            "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            cwd=folder, input=json.dumps({"type": "user", "message": message, "parent_tool_use_id": None}) + "\n",
        )  # fmt: skip
    return read_events(done.stdout, done.stderr)


def read_events(stdout: str, stderr: str = "") -> dict:
    events = [json.loads(line) for line in stdout.splitlines() if line.startswith("{")]
    results = [event for event in events if event.get("type") == "result"]
    if not results:
        raise ServiceError(f"Claude Code stopped without an answer: {stderr.strip()[-500:]}")
    result = results[-1]
    if result["is_error"] and result["subtype"] == "success" and result["stop_reason"] != "refusal":
        raise ServiceError(f"Claude Code: {result['result']}")  # signed out, plan limit reached, no connection
    limits = [event["rate_limit_info"] for event in events if "rate_limit_info" in event]
    return {**result, "limit_reached": any(map(_credits_are_next, limits))}


def _credits_are_next(limit: dict) -> bool:
    """Whether the next question could be billed. Without paid credits Claude Code itself stops at the limit."""
    used = max((window["utilization"] for window in limit.get("unifiedWindows", {}).values()), default=0)
    credits = limit.get("overageStatus", "rejected") != "rejected"
    return limit.get("isUsingOverage", False) or (credits and used >= config.PLAN_LIMIT_STOP)


@cache
def _require_plan() -> None:
    """Stop before anything is billed: only a Claude plan is free to use."""
    try:
        login = json.loads(_run("auth", "status").stdout)["authMethod"]
    except (ValueError, KeyError) as exc:
        raise ServiceError("cannot tell how Claude Code is signed in. Run `claude auth status`") from exc
    if login == "none":
        raise ServiceError("Claude Code is not signed in. Run `claude auth login`, or `claude setup-token` on a server")
    if login not in _PLAN_LOGINS:
        raise ServiceError(f"Claude Code is signed in with {login}, which is billed per use. Sign in with a Claude plan")


def _run(*args: str, **options: Any) -> subprocess.CompletedProcess:
    # API keys and cloud accounts are left out of the environment, because Claude Code would bill them.
    env = {k: v for k, v in os.environ.items() if k in _OWN_VARIABLES or not k.startswith(("ANTHROPIC", "CLAUDE"))}
    try:
        return subprocess.run(
            ["claude", *args], env=env, capture_output=True, text=True, timeout=config.CLAUDE_TIMEOUT, **options
        )
    except FileNotFoundError as exc:
        raise ServiceError("Claude Code is not installed. See https://code.claude.com/docs/en/setup") from exc
    except subprocess.TimeoutExpired as exc:
        raise ServiceError(f"Claude Code gave no answer in {config.CLAUDE_TIMEOUT} seconds") from exc


def text_block(text: str) -> dict:
    return {"type": "text", "text": text}


def nullable(kind: str, description: str) -> dict:
    return {"type": [kind, "null"], "description": description}


def object_schema(**properties: dict) -> dict:
    """A closed object with every key required, so an answer never has gaps."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
