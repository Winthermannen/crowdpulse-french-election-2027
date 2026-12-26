"""The Claude juror on a Claude subscription, asked through `claude -p`. SPEC.md, "AI jury"."""

import json
import logging
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

from jury.errors import JurorError, refused

COMMAND = "claude"
TIMEOUT = 600  # seconds; a juror thinks before it answers
# The default instructions are for a coding assistant, and mention the folder and the date.
SYSTEM_PROMPT = "You are a careful forecaster. Answer exactly as the user asks."
# Only these come from the caller's environment: where to find the command, and how to reach the
# network. Anything else, such as ANTHROPIC_BASE_URL or another juror's key, could send the token
# or the prompt elsewhere, or change what the command does.
PASSED_ON = (
    "PATH",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
    "https_proxy",
    "http_proxy",
    "no_proxy",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "NODE_EXTRA_CA_CERTS",
)
SETTINGS = {
    # A flagged request must end in a refusal, not move to another model: the ledger would
    # credit that model's forecast to Claude.
    "CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK": "1",
    "CLAUDE_CODE_DISABLE_ARTIFACT": "1",  # the built-in artifacts server is an MCP tool
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS": "1",
    "DISABLE_UPDATES": "1",  # the installed version is the pinned one
}

logger = logging.getLogger(__name__)


def ask(prompt: str, schema: dict[str, object], *, model: str, effort: str, token: str) -> str:
    """Put the prompt to the model in a new, empty conversation and return its answer as JSON.

    The command starts in an empty folder, with an empty home, no tools, no MCP servers and no
    stored session, so it can read nothing of this repository and remembers nothing of an
    earlier attempt. Raises `JurorError` if there is no complete answer from `model`.
    """
    command = shutil.which(COMMAND)
    if command is None:
        raise JurorError(f"the {COMMAND} command is not installed", temporary=False)
    arguments = [
        command,
        "-p",  # the prompt comes on stdin, where `ps` cannot show it
        "--model", model,
        "--effort", effort,
        "--output-format", "json",
        "--json-schema", json.dumps(schema),
        "--tools", "",
        "--disallowedTools", "mcp__*",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--system-prompt", SYSTEM_PROMPT,
    ]  # fmt: skip
    # Not `--bare`, which would ignore the token.
    with tempfile.TemporaryDirectory(prefix="juror-") as folder:
        work, home = Path(folder, "work"), Path(folder, "home")
        work.mkdir()
        home.mkdir()
        environment = (
            {name: os.environ[name] for name in PASSED_ON if name in os.environ}
            | SETTINGS
            | {
                "CLAUDE_CODE_OAUTH_TOKEN": token,
                "HOME": str(home),
                "CLAUDE_CONFIG_DIR": str(home / ".claude"),
            }
        )
        try:
            # Its own process group, so that a timeout can stop whatever the command started too.
            with subprocess.Popen(
                arguments,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=work,
                env=environment,
                text=True,
                encoding="utf-8",
                errors="replace",
                start_new_session=True,
            ) as process:
                try:
                    output, errors = process.communicate(prompt, timeout=TIMEOUT)
                except subprocess.TimeoutExpired as error:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.communicate()
                    raise JurorError(f"no answer within {TIMEOUT} seconds") from error
        except OSError as error:
            raise JurorError(f"the {COMMAND} command did not start: {error}") from error
    return _read_answer(output, errors, process.returncode, model, token)


def _read_answer(output: str, errors: str, exit_status: int, model: str, token: str) -> str:
    def hide(text: object) -> str:
        return str(text).replace(token, "[token]").strip()

    try:
        result = json.loads(output)
    except ValueError as error:
        detail = hide(errors)[-500:]
        raise JurorError(
            f"the output is not JSON (exit status {exit_status})"
            + (f": {detail}" if detail else "")
        ) from error
    if not isinstance(result, dict):
        raise JurorError(f"the output is not a JSON object (exit status {exit_status})")
    if result.get("is_error"):
        explanation = hide(result.get("result") or "no explanation")
        status = result.get("api_error_status")
        if isinstance(status, int) and not isinstance(status, bool):
            raise refused(status, explanation)
        raise JurorError(f"stopped with an error: {explanation}")
    if result.get("stop_reason") == "refusal":
        # The safety classifiers would decline the same request again.
        raise JurorError("stopped with refusal", temporary=False)
    if result.get("subtype") != "success":
        raise JurorError(f"stopped with {result.get('subtype')}")
    if exit_status != 0:
        raise JurorError(f"exit status {exit_status} after an answer")
    models = result.get("modelUsage")
    if not isinstance(models, dict) or set(models) != {model}:
        raise JurorError(f"expected modelUsage to name only {model}, found {models!r}")
    answer = result.get("structured_output")
    if not isinstance(answer, dict):
        raise JurorError(f"no structured answer, found {type(answer).__name__}")
    logger.info("claude answered with %s through the Claude subscription", model)
    return json.dumps(answer, ensure_ascii=False)
