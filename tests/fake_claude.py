"""A stand-in for the `claude` command, so that no test needs the real one, a login or a network.

The reply shapes copy what `claude -p --output-format json --json-schema` printed on 2026-12-26
(version 2.1.346, trimmed), and what it printed for an invalid token.
"""

import json
import stat
import sys
from pathlib import Path

from fake_providers import text_of

# What the fake does when the jury runs it: it records how it was started, then replies.
SCRIPT = """\
#!{python}
import json, os, pathlib, sys, time

here = pathlib.Path(__file__).parent
cwd = pathlib.Path.cwd()
home = os.environ.get("HOME")
call = {{
    "argv": sys.argv[1:],
    "stdin": sys.stdin.read(),
    "cwd": str(cwd),
    "cwd_listing": sorted(os.listdir(cwd)),
    "home": home,
    "home_listing": sorted(os.listdir(home)) if home else None,
    "env": dict(os.environ),
}}
with (here / "calls.jsonl").open("a") as calls:
    calls.write(json.dumps(call) + "\\n")
replies = json.loads((here / "replies.json").read_text())
reply = replies.pop(0) if len(replies) > 1 else replies[0]
(here / "replies.json").write_text(json.dumps(replies))
time.sleep(reply.get("sleep", 0))
sys.stderr.write(reply.get("stderr", ""))
sys.stdout.write(reply["stdout"])
sys.exit(reply.get("exit", 0))
"""


def claude_code_says(written, **changes):
    """The JSON that `claude -p` prints when the model answered through `--json-schema`."""
    return {
        "duration_api_ms": 3472,
        "stop_reason": "tool_use",
        "session_id": "7f2f1c1d-3b5a-4add-9240-b64be833dfda",
        "total_cost_usd": 0.026756,
        "usage": {"input_tokens": 2, "output_tokens": 301},
        "modelUsage": {"claude-opus-5-6": {"inputTokens": 2, "outputTokens": 301}},
        "permission_denials": [],
        "terminal_reason": "completed",
        "safety_stops": 0,
        "is_error": False,
        "num_turns": 2,
        "subtype": "success",
        "api_error_status": None,
        "result": text_of(written),
        "structured_output": written,
        "type": "result",
    } | changes


def claude_code_fails(status, message, **changes):
    """What it prints when the request failed, for instance with an invalid token."""
    return {
        "stop_reason": "stop_sequence",
        "total_cost_usd": 0,
        "usage": {"input_tokens": 0, "output_tokens": 0},
        "modelUsage": {},
        "terminal_reason": "api_error",
        "safety_stops": 0,
        "is_error": True,
        "num_turns": 1,
        "subtype": "success",
        "api_error_status": status,
        "result": message,
        "type": "result",
    } | changes


class FakeClaudeCode:
    """Puts an executable called `claude` first on PATH. Each run takes the next reply.

    A reply is the dict `run` takes: `stdout` (a string, or a JSON value to print as JSON),
    `exit`, `stderr` and `sleep`. The last one is repeated.
    """

    def __init__(self, folder: Path):
        self.folder = folder
        self.path = folder / "claude"
        self.path.write_text(SCRIPT.format(python=sys.executable), encoding="utf-8")
        self.path.chmod(self.path.stat().st_mode | stat.S_IXUSR)
        self.replies = [{"stdout": "{}"}]

    @property
    def replies(self):
        return json.loads((self.folder / "replies.json").read_text(encoding="utf-8"))

    @replies.setter
    def replies(self, replies):
        shaped = [reply | {"stdout": text_of(reply["stdout"])} for reply in replies]
        (self.folder / "replies.json").write_text(json.dumps(shaped), encoding="utf-8")

    def says(self, *outputs, **reply):
        """Reply with each output in turn: a dict is printed as JSON, a string as it is."""
        self.replies = [{"stdout": output, **reply} for output in outputs]

    @property
    def calls(self):
        file = self.folder / "calls.jsonl"
        if not file.exists():
            return []
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
