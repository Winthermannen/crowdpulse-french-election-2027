"""The Claude juror on a Claude subscription, through `claude -p`. SPEC.md, "AI jury": the rules.

The `claude` command is a fake one, and no request leaves the test.
"""

import json
import re
from pathlib import Path

import pytest
from fake_claude import FakeClaudeCode, claude_code_fails, claude_code_says
from fake_providers import CLAUDE, KEYS, ROOT, TRACKED, FakeProviders, answer, claude_says
from test_jury import NEWS, SCHEMA

from jury import claude_code
from jury.prompt import build_prompt
from jury.runner import JuryError, run_jury

TOKEN = "sk-ant-oat01-subscription-token"


@pytest.fixture(autouse=True)
def providers(monkeypatch):
    """The fake network, to see that nothing reaches Anthropic's API. Only the token is set."""
    fake = FakeProviders()
    fake.install(monkeypatch)
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", TOKEN)
    return fake


@pytest.fixture(autouse=True)
def subscription(providers, monkeypatch, tmp_path):
    """A fake `claude` command that answers, found first on PATH."""
    folder = tmp_path / "bin"
    folder.mkdir()
    fake = FakeClaudeCode(folder)
    fake.says(claude_code_says(answer(le_pen=0.4111, bardella=0.3889)))
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")
    return fake


@pytest.fixture
def waits():
    return []


@pytest.fixture
def run(waits):
    return lambda news=NEWS: run_jury(TRACKED, news, sleep=waits.append)


def option(argv, name):
    return argv[argv.index(name) + 1]


# --- What the juror asks, and how ---


def test_the_claude_juror_answers_through_the_claude_command(run, providers, subscription):
    forecasts = run()

    assert forecasts[TRACKED.index("Marine Le Pen")].ai_claude == 0.4111
    assert forecasts[TRACKED.index("Jordan Bardella")].ai_claude == 0.3889
    assert len(subscription.calls) == 1
    assert providers.sent_to(CLAUDE) == []  # the API was not used, and costs nothing


def test_the_command_is_started_as_documented(run, subscription):
    run()

    [call] = subscription.calls
    argv = call["argv"]
    assert argv[0] == "-p"
    assert option(argv, "--model") == "claude-opus-5-6"
    assert option(argv, "--effort") == "medium"
    assert option(argv, "--output-format") == "json"
    assert json.loads(option(argv, "--json-schema")) == SCHEMA
    assert "--bare" not in argv  # bare mode ignores CLAUDE_CODE_OAUTH_TOKEN
    # The text goes in on stdin, where `ps` cannot show it.
    assert call["stdin"] == build_prompt(TRACKED, NEWS)
    assert all("Présidentielle" not in argument for argument in argv)


def test_the_juror_has_no_tools_no_mcp_and_no_commands(run, subscription):
    run()

    argv = subscription.calls[0]["argv"]
    assert option(argv, "--tools") == ""
    assert option(argv, "--disallowedTools") == "mcp__*"
    assert "--strict-mcp-config" in argv
    assert "--mcp-config" not in argv
    assert "--disable-slash-commands" in argv
    assert "--no-session-persistence" in argv
    assert "--dangerously-skip-permissions" not in argv
    assert "--allowedTools" not in argv
    assert "--resume" not in argv
    assert "--continue" not in argv


def test_the_default_coding_instructions_are_replaced(run, subscription):
    run()

    argv = subscription.calls[0]["argv"]
    assert "forecaster" in option(argv, "--system-prompt")
    assert "--append-system-prompt" not in argv


def test_nothing_else_of_the_machine_reaches_the_command(run, subscription, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.example")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "other-token")
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(ROOT / "data"))
    monkeypatch.setenv("GEMINI_API_KEY", KEYS["GEMINI_API_KEY"])
    monkeypatch.setenv("DEEPSEEK_API_KEY", KEYS["DEEPSEEK_API_KEY"])
    monkeypatch.setenv("RESEND_API_KEY", "resend-key")
    monkeypatch.setenv("GITHUB_TOKEN", "github-token")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:3128")

    run()

    [call] = subscription.calls
    env = call["env"]
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == TOKEN
    assert env["HTTPS_PROXY"] == "http://proxy.example:3128"
    assert env["PATH"].split(":")[0] == str(subscription.folder)
    # Nothing that could send the token or the prompt elsewhere, or add a key or a setting.
    assert not [name for name in env if name.startswith(("ANTHROPIC_", "GEMINI", "DEEPSEEK"))]
    assert "RESEND_API_KEY" not in env
    assert "GITHUB_TOKEN" not in env
    assert env["CLAUDE_CONFIG_DIR"] != str(ROOT / "data")


def test_the_command_cannot_switch_to_another_model(run, subscription):
    run()

    env = subscription.calls[0]["env"]
    assert env["CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK"] == "1"
    assert env["CLAUDE_CODE_DISABLE_ARTIFACT"] == "1"
    assert env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    assert env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"
    assert env["CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS"] == "1"
    assert env["DISABLE_UPDATES"] == "1"


# --- Independence: a fresh, empty context each time ---


def test_the_command_starts_in_an_empty_folder_away_from_the_repository(run, subscription):
    run()

    [call] = subscription.calls
    assert call["cwd_listing"] == []
    assert call["home_listing"] == []
    for place in (call["cwd"], call["home"], call["env"]["CLAUDE_CONFIG_DIR"]):
        assert not Path(place).resolve().is_relative_to(ROOT)
        assert not ROOT.is_relative_to(Path(place).resolve())
    assert call["cwd"] != call["home"]


def test_every_attempt_starts_afresh_and_leaves_nothing_behind(run, subscription, waits):
    subscription.says(
        claude_code_says(answer(other=0.202)),
        claude_code_says(answer(other=0.202)),
        claude_code_says(answer()),
    )

    run()

    first, second, third = subscription.calls
    assert len({first["cwd"], second["cwd"], third["cwd"]}) == 3
    assert len({first["home"], second["home"], third["home"]}) == 3
    assert all(call["cwd_listing"] == [] == call["home_listing"] for call in subscription.calls)
    assert not [
        path
        for call in subscription.calls
        for path in (call["cwd"], call["home"])
        if Path(path).exists()
    ]
    assert all("--resume" not in call["argv"] for call in subscription.calls)
    assert waits == [5, 30]


def test_the_command_sees_the_candidates_and_the_news_and_nothing_else(run, subscription):
    run()

    [call] = subscription.calls
    text = json.dumps([call["argv"], call["stdin"]], ensure_ascii=False)
    assert not re.search("polymarket|kalshi|crowd|79987|predictions|ledger", text, re.IGNORECASE)
    assert TOKEN not in text  # it is in the environment only


# --- Which credential ---


def test_an_api_key_is_still_used_when_there_is_one(run, providers, subscription, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "claude-key")
    providers.answers[CLAUDE] = claude_says(answer(le_pen=0.44, bardella=0.36))

    forecasts = run()

    assert forecasts[TRACKED.index("Marine Le Pen")].ai_claude == 0.44
    assert subscription.calls == []
    assert providers.headers_to(CLAUDE)["authorization"] == "Bearer claude-key"


def test_without_a_credential_both_are_named_and_nothing_is_repeated(
    run, subscription, waits, monkeypatch
):
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")

    with pytest.raises(
        JuryError, match="claude: ANTHROPIC_API_KEY is not set, .*CLAUDE_CODE_OAUTH"
    ):
        run()

    assert subscription.calls == []
    assert waits == []


@pytest.mark.parametrize("value", ["", " \n"])
def test_a_blank_api_key_counts_as_missing_so_the_subscription_is_used(
    run, providers, subscription, monkeypatch, value
):
    # In Actions, a secret that was never made reaches the step as an empty string.
    monkeypatch.setenv("ANTHROPIC_API_KEY", value)

    assert len(run()) == len(TRACKED)
    assert len(subscription.calls) == 1
    assert providers.sent_to(CLAUDE) == []


@pytest.mark.parametrize("value", ["", " \n"])
def test_a_blank_token_counts_as_missing(run, subscription, monkeypatch, value):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", value)

    with pytest.raises(JuryError, match="CLAUDE_CODE_OAUTH_TOKEN"):
        run()

    assert subscription.calls == []


@pytest.mark.parametrize("token", ["secret\nsecret", "secret…"])
def test_a_malformed_token_is_never_shown(run, subscription, caplog, monkeypatch, token):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", token)

    with pytest.raises(JuryError, match="CLAUDE_CODE_OAUTH_TOKEN") as raised:
        run()

    assert "secret" not in str(raised.value) + caplog.text
    assert subscription.calls == []


# --- The same answer rules and failure behaviour as the other jurors ---


def test_an_invalid_answer_is_rejected_after_three_attempts(run, subscription, waits):
    subscription.says(claude_code_says(answer(other=0.202)))

    with pytest.raises(JuryError, match=re.escape("claude: ") + ".*sum to 1.0020"):
        run()

    assert len(subscription.calls) == 3
    assert waits == [5, 30]


def test_a_failed_claude_juror_means_no_jury_forecast(run, subscription):
    subscription.says(claude_code_fails(401, "Failed to authenticate. API Error: 401"), exit=1)

    with pytest.raises(JuryError, match="no jury forecast, because of claude:") as raised:
        run()

    assert "gemini" not in str(raised.value)


@pytest.mark.parametrize("status", [408, 429, 500, 529])
def test_a_temporary_failure_is_asked_again(run, subscription, waits, status):
    subscription.replies = [
        {"stdout": claude_code_fails(status, "busy"), "exit": 1},
        {"stdout": claude_code_says(answer())},
    ]

    assert len(run()) == len(TRACKED)
    assert len(subscription.calls) == 2
    assert waits == [5]


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_a_request_that_would_fail_again_is_not_repeated(run, subscription, waits, status):
    subscription.says(claude_code_fails(status, "Invalid bearer token"), exit=1)

    with pytest.raises(JuryError, match=f"claude: answered {status}.*Invalid bearer token"):
        run()

    assert len(subscription.calls) == 1
    assert waits == []


def test_an_error_without_a_status_is_asked_again(run, subscription, waits):
    subscription.replies = [
        {"stdout": claude_code_fails(None, "You've hit your session limit"), "exit": 1},
        {"stdout": claude_code_says(answer())},
    ]

    assert len(run()) == len(TRACKED)
    assert waits == [5]


def test_a_usage_limit_is_named(run, subscription):
    subscription.says(claude_code_fails(None, "You've hit your weekly limit · resets Mon"), exit=1)

    with pytest.raises(JuryError, match="claude: .*You've hit your weekly limit"):
        run()

    assert len(subscription.calls) == 3


@pytest.mark.parametrize(
    ("reply", "reason", "attempts"),
    [
        (claude_code_says("", stop_reason="refusal"), "claude: stopped with refusal", 1),
        (claude_code_says(answer(), structured_output=None), "claude: .*no structured", 3),
        (
            {k: v for k, v in claude_code_says(answer()).items() if k != "structured_output"},
            "claude: .*no structured",
            3,
        ),
        (
            claude_code_says(answer(), subtype="error_max_structured_output_retries"),
            "with error_max",
            3,
        ),
        (claude_code_says(answer(), structured_output=[1, 2]), "claude: .*no structured", 3),
        (
            claude_code_says(answer(), modelUsage={"claude-haiku-5-5": {"outputTokens": 3}}),
            "claude: .*claude-haiku-5-5",
            3,
        ),
        (
            claude_code_says(
                answer(), modelUsage={"claude-opus-5-6": {}, "claude-opus-5-5": {"outputTokens": 3}}
            ),
            "claude: .*claude-opus-5-5",
            3,
        ),
        (claude_code_says(answer(), modelUsage={}), "claude: .*model", 3),
        ([1, 2, 3], "claude: .*not a JSON object", 3),
        ("<html>", "claude: .*not JSON", 3),
        ("", "claude: .*not JSON", 3),
    ],
)
def test_an_incomplete_answer_is_never_used(run, subscription, reply, reason, attempts):
    subscription.says(reply)

    with pytest.raises(JuryError, match=reason):
        run()

    assert len(subscription.calls) == attempts


def test_a_command_that_fails_without_an_answer_is_asked_again_and_explains(
    run, subscription, waits
):
    subscription.says("", exit=1, stderr="Error: --json-schema is not a valid JSON Schema")

    with pytest.raises(JuryError, match=r"claude: .*status 1.*--json-schema is not a valid"):
        run()

    assert len(subscription.calls) == 3
    assert waits == [5, 30]


def test_a_command_that_takes_too_long_is_stopped_and_asked_again(
    run, subscription, waits, monkeypatch
):
    monkeypatch.setattr(claude_code, "TIMEOUT", 0.5)
    subscription.replies = [
        {"stdout": "{}", "sleep": 5},
        {"stdout": claude_code_says(answer())},
    ]

    assert len(run()) == len(TRACKED)
    assert waits == [5]
    assert len(subscription.calls) == 2


def test_a_missing_command_is_named_and_not_repeated(run, subscription, waits, monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent")

    with pytest.raises(JuryError, match="claude: the claude command is not installed"):
        run()

    assert waits == []


@pytest.mark.parametrize(
    ("reply", "shown"),
    [
        (
            {"stdout": claude_code_fails(None, f"Bad credential {TOKEN}"), "exit": 1},
            "Bad credential \\[token\\]",
        ),
        ({"stdout": "", "exit": 2, "stderr": f"seen {TOKEN}"}, "seen \\[token\\]"),
    ],
)
def test_the_token_never_appears_in_an_error_or_a_log(run, subscription, caplog, reply, shown):
    subscription.replies = [reply]

    with pytest.raises(JuryError, match=shown) as raised:
        run()

    assert TOKEN not in str(raised.value) + caplog.text


def test_the_model_that_answered_is_logged(run, caplog):
    caplog.set_level("INFO")

    run()

    assert "claude answered with claude-opus-5-6 through the Claude subscription" in caplog.text


# --- The pinned version, which the workflow installs ---


def pinned_version():
    workflow = (ROOT / ".github/workflows/daily_pulse.yml").read_text(encoding="utf-8")
    [version] = re.findall(r"@anthropic-ai/claude-code@(\d+\.\d+\.\d+)\b", workflow)
    return version


def test_the_workflow_pins_a_version_that_knows_the_model():
    version = tuple(map(int, pinned_version().split(".")))

    assert version >= (2, 1, 354)  # the first that supports Opus 5.6, per the Claude Code docs


def test_the_spec_records_the_pinned_version_and_where_the_method_was_verified():
    spec = (ROOT / "SPEC.md").read_text(encoding="utf-8")

    assert f"`{pinned_version()}`" in spec
    for source in (
        "https://code.claude.com/docs/en/legal-and-compliance",
        "https://code.claude.com/docs/en/authentication",
        "https://www.anthropic.com/legal/consumer-terms",
    ):
        assert source in spec


def test_the_workflow_passes_the_token_to_the_run():
    workflow = (ROOT / ".github/workflows/daily_pulse.yml").read_text(encoding="utf-8")

    assert "CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}" in workflow
    assert "ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}" in workflow
