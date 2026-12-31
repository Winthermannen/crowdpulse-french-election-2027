"""Tests call the tools as an MCP client does. Only the network and the clock are faked."""

import asyncio
import csv
import io
import json
import logging
import shutil
import urllib.error
import urllib.request
from datetime import UTC, datetime
from email.message import Message
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from fetchers.news import FEEDS
from fetchers.polymarket import EVENT_URL
from mcp_server.server import create_server

ROOT = Path(__file__).parent.parent
FIXTURES = ROOT / "tests/fixtures"
FIXTURES_RECORDED_AT = datetime(2026, 12, 26, 12, tzinfo=UTC)
TRACKED = json.loads((ROOT / "data/candidates.json").read_text(encoding="utf-8"))["candidates"]
HEADER = (
    "date,market_id,question,candidate,crowd_prob,ai_claude,ai_deepseek,"
    "ai_avg,news_summary,actual_outcome"
)


class FakeNetwork:
    """Stands in for urlopen: serves `responses` by URL and keeps every request."""

    def __init__(self):
        self.responses = {}
        self.requests = []

    def urlopen(self, request, timeout):
        self.requests.append(request)
        response = self.responses[request.full_url]
        if isinstance(response, Exception):
            raise response
        return io.BytesIO(response)


@pytest.fixture(autouse=True)
def network(monkeypatch):
    """No test in this file can reach the real network."""
    fake = FakeNetwork()
    monkeypatch.setattr(urllib.request, "urlopen", fake.urlopen)
    return fake


RESEND_URL = "https://api.resend.com/emails"


@pytest.fixture(autouse=True)
def no_email_settings(monkeypatch):
    for name in ("DRY_RUN", "RESEND_API_KEY", "ALERT_EMAIL_TO", "ALERT_EMAIL_FROM"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def live_email(monkeypatch, network):
    """Settings under which a real email would go out, with Resend's documented response."""
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("ALERT_EMAIL_TO", "captain@example.com")
    monkeypatch.setenv("ALERT_EMAIL_FROM", "CrowdPulse <alerts@example.com>")
    network.responses[RESEND_URL] = b'{"id": "49a3999c-0ce1-4ea6-ab68-afcd6dc2e794"}'


@pytest.fixture
def ledger(tmp_path):
    """A copy of the ledger as Step 1 created it: the header alone."""
    path = tmp_path / "predictions.csv"
    path.write_text(HEADER + "\n", encoding="utf-8")
    return path


@pytest.fixture
def call(ledger):
    """Call a tool over MCP and return its structured result."""
    server = create_server(ledger, clock=lambda: FIXTURES_RECORDED_AT)

    def call_tool(name, **arguments):
        async def session():
            async with Client(server) as client:
                return (await client.call_tool(name, arguments)).structured_content

        return asyncio.run(session())

    return call_tool


def forecasts(**changes):
    """Le Pen 0.5, Bardella 0.3, Other 0.2 for everyone, except where `changes` says otherwise.

    Each change maps a column to the probabilities of those three.
    """
    leaders = ("Marine Le Pen", "Jordan Bardella", "Other")
    columns = ("crowd_prob", "ai_claude", "ai_deepseek")
    return [
        {"candidate": name}
        | {
            column: dict(zip(leaders, changes.get(column, (0.5, 0.3, 0.2)))).get(name, 0.0)
            for column in columns
        }
        for name in TRACKED
    ]


def snapshot(date="2026-12-26", **changes):
    return {
        "date": date,
        "market_id": "79987",
        "question": "French Presidential Election Winner",
        "news_summary": 'Le débat est fixé, dit "Le Pen".\nTrois candidats absents.',
        "forecasts": forecasts(**changes),
    }


def rows(ledger):
    with ledger.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_record_snapshot_appends_one_row_per_candidate(call, ledger):
    result = call("record_snapshot", **snapshot(ai_claude=(0.44, 0.36, 0.2)))

    assert result == {"date": "2026-12-26", "status": "recorded", "rows_added": 11}
    recorded = rows(ledger)
    assert [row["candidate"] for row in recorded] == TRACKED
    le_pen = recorded[TRACKED.index("Marine Le Pen")]
    assert float(le_pen.pop("ai_avg")) == pytest.approx(0.47)
    assert le_pen == {
        "date": "2026-12-26",
        "market_id": "79987",
        "question": "French Presidential Election Winner",
        "candidate": "Marine Le Pen",
        "crowd_prob": "0.5",
        "ai_claude": "0.44",
        "ai_deepseek": "0.5",
        "news_summary": 'Le débat est fixé, dit "Le Pen".\nTrois candidats absents.',
        "actual_outcome": "",
    }


def test_recording_another_day_leaves_existing_bytes_untouched(call, ledger):
    call("record_snapshot", **snapshot("2026-12-26"))
    before = ledger.read_bytes()

    call("record_snapshot", **snapshot("2026-12-27"))

    after = ledger.read_bytes()
    assert before.startswith(f"{HEADER}\n".encode())
    assert after.startswith(before)
    assert [row["date"] for row in rows(ledger)] == ["2026-12-26"] * 11 + ["2026-12-27"] * 11


def test_repository_ledger_is_accepted(call, ledger):
    shutil.copy(ROOT / "data/predictions.csv", ledger)

    assert call("record_snapshot", **snapshot("2099-01-01"))["status"] == "recorded"


def test_second_run_on_a_recorded_date_is_skipped(call, ledger):
    call("record_snapshot", **snapshot())
    before = ledger.read_bytes()

    for second_run in (snapshot(ai_claude=(0.1, 0.1, 0.8)), snapshot(ai_claude=(0.9, 0.9, 0.9))):
        result = call("record_snapshot", **second_run)

        assert result == {"date": "2026-12-26", "status": "already_recorded", "rows_added": 0}
        assert ledger.read_bytes() == before


@pytest.mark.parametrize(
    ("spoil", "message"),
    [
        (lambda day: day["forecasts"].pop(0), "Gabriel Attal"),
        (lambda day: day["forecasts"].append(day["forecasts"][0]), "Gabriel Attal"),
        (lambda day: day["forecasts"][0].update(candidate="Emmanuel Micron"), "Emmanuel Micron"),
        (lambda day: day["forecasts"][-1].update(crowd_prob=0.1), "crowd_prob"),
        (lambda day: day["forecasts"][-1].update(ai_claude=20), "ai_claude"),
        (lambda day: day["forecasts"][0].pop("ai_deepseek"), "ai_deepseek"),
        (lambda day: day.update(date="26/12/2026"), "date"),
        (lambda day: day.update(market_id="123"), "market_id"),
        (lambda day: day.update(question=""), "question"),
        (lambda day: day.update(news_summary=""), "news_summary"),
        # Python's csv module cannot read back a field longer than 131,072 characters.
        (lambda day: day.update(news_summary="x" * 131_073), "news_summary"),
    ],
)
def test_bad_snapshot_is_rejected_and_nothing_is_written(call, ledger, spoil, message):
    day = snapshot()
    spoil(day)

    with pytest.raises(ToolError, match=message):
        call("record_snapshot", **day)

    assert ledger.read_text(encoding="utf-8") == HEADER + "\n"


def test_probabilities_rounded_to_four_decimals_are_accepted(call):
    thirds = (0.3333, 0.3333, 0.3333)

    assert call("record_snapshot", **snapshot(ai_claude=thirds))["status"] == "recorded"


def test_a_total_that_is_off_by_exactly_the_tolerance_is_accepted(call):
    # In binary floats 1 - 0.999 is slightly more than 0.001.
    jury = (0.5, 0.3, 0.199)

    assert call("record_snapshot", **snapshot(ai_claude=jury))["status"] == "recorded"


@pytest.mark.parametrize(
    "damaged",
    ["", "date,candidate\n", HEADER, HEADER + "\n2026-12-25,79987,Q,Other,1,1,1,1,1,News,"],
    ids=["empty", "wrong header", "no newline after header", "no newline after last row"],
)
def test_damaged_ledger_is_not_appended_to(call, ledger, damaged):
    ledger.write_text(damaged, encoding="utf-8")

    with pytest.raises(ToolError, match="predictions.csv"):
        call("record_snapshot", **snapshot())

    assert ledger.read_text(encoding="utf-8") == damaged


def test_get_market_odds_returns_the_crowd_probability_of_every_tracked_candidate(call, network):
    network.responses[EVENT_URL] = (FIXTURES / "polymarket_event.json").read_bytes()

    odds = call("get_market_odds")

    assert odds["market_id"] == "79987"
    assert odds["question"] == "French Presidential Election Winner"
    assert list(odds["probabilities"]) == TRACKED
    assert odds["probabilities"]["Marine Le Pen"] == pytest.approx(0.493090, abs=1e-6)


def test_get_market_odds_reports_an_unusable_market(call, network):
    network.responses[EVENT_URL] = b"{}"

    with pytest.raises(ToolError, match="unexpected response shape"):
        call("get_market_odds")


def test_get_news_returns_the_latest_headlines(call, network):
    for feed in FEEDS:
        network.responses[feed.url] = (FIXTURES / f"news/{feed.name}.xml").read_bytes()

    headlines = call("get_news")["result"]

    assert headlines[0]["title"].startswith("Présidentielle 2027 : Équinoxe")
    assert headlines[0]["source"] == "lacroix"
    assert datetime.fromisoformat(headlines[0]["published"]) == datetime(
        2026, 12, 26, 12, 23, 23, tzinfo=UTC
    )


# Le Pen: crowd 50%, jury 44%. Bardella: crowd 30%, jury 36%. Everyone else agrees.
DIVERGING = {
    "ai_claude": (0.40, 0.40, 0.2),
    "ai_deepseek": (0.48, 0.32, 0.2),
}


@pytest.mark.parametrize("dry_run", ["true", "false"])
def test_no_email_when_nothing_is_flagged(call, network, live_email, monkeypatch, caplog, dry_run):
    monkeypatch.setenv("DRY_RUN", dry_run)
    caplog.set_level(logging.INFO)
    call("record_snapshot", **snapshot())

    result = call("send_divergence_alert", date="2026-12-26")

    assert result == {"status": "nothing_flagged", "flagged": [], "email_id": None}
    assert network.requests == []
    assert "email not sent" not in caplog.text


def test_several_flags_are_sent_as_one_email(call, network, live_email):
    call("record_snapshot", **snapshot(**DIVERGING))

    result = call("send_divergence_alert", date="2026-12-26")

    assert result == {
        "status": "sent",
        "flagged": ["Jordan Bardella", "Marine Le Pen"],
        "email_id": "49a3999c-0ce1-4ea6-ab68-afcd6dc2e794",
    }
    [request] = network.requests
    assert request.full_url == RESEND_URL
    assert request.get_method() == "POST"
    assert request.get_header("Authorization") == "Bearer re_test"
    assert request.get_header("Content-type") == "application/json"
    assert request.get_header("User-agent")  # Resend answers 403 without one.
    email = json.loads(request.data)
    assert email["from"] == "CrowdPulse <alerts@example.com>"
    assert email["to"] == "captain@example.com"
    assert email["subject"] == "CrowdPulse 2026-12-26: jury and crowd diverge on 2 candidates"
    assert (
        email["text"]
        == """\
French Presidential Election Winner, 2026-12-26

The AI jury's average and the crowd differ by 3 percentage points or more on:

Jordan Bardella
  Crowd:       30.00%
  AI average:  36.00%
  Difference:  +6.00 points
  Claude:      40.00%
  DeepSeek:    32.00%

Marine Le Pen
  Crowd:       50.00%
  AI average:  44.00%
  Difference:  -6.00 points
  Claude:      40.00%
  DeepSeek:    48.00%

News summary

Le débat est fixé, dit "Le Pen".
Trois candidats absents.
"""
    )


def test_the_dashboard_link_follows_the_news_summary_when_the_setting_is_given(
    call, network, live_email, monkeypatch
):
    monkeypatch.setenv("DASHBOARD_URL", " https://example.github.io/crowdpulse/ \n")
    call("record_snapshot", **snapshot(**DIVERGING))

    call("send_divergence_alert", date="2026-12-26")

    [request] = network.requests
    text = json.loads(request.data)["text"]
    assert text.endswith(
        "Trois candidats absents.\n\nDashboard: https://example.github.io/crowdpulse/\n"
    )


def test_the_email_has_no_dashboard_line_without_the_setting(
    call, network, live_email, monkeypatch
):
    monkeypatch.setenv("DASHBOARD_URL", "  ")
    call("record_snapshot", **snapshot(**DIVERGING))

    call("send_divergence_alert", date="2026-12-26")

    [request] = network.requests
    assert "Dashboard" not in json.loads(request.data)["text"]


def test_exactly_three_points_is_still_flagged_after_the_ledger_round_trip(call):
    jury = (0.5, 0.29, 0.21)
    day = snapshot(crowd_prob=(0.5, 0.26, 0.24), ai_claude=jury, ai_deepseek=jury)
    call("record_snapshot", **day)

    result = call("send_divergence_alert", date="2026-12-26")

    assert result["flagged"] == ["Jordan Bardella", "Other"]


@pytest.mark.parametrize("value", [None, "", "true", "TRUE", "1", "0", "no", "flase"])
def test_only_an_explicit_false_sends(call, network, live_email, monkeypatch, caplog, value):
    if value is None:
        monkeypatch.delenv("DRY_RUN")
    else:
        monkeypatch.setenv("DRY_RUN", value)
    caplog.set_level(logging.INFO)
    call("record_snapshot", **snapshot(**DIVERGING))

    result = call("send_divergence_alert", date="2026-12-26")

    assert result["status"] == "dry_run"
    assert result["flagged"] == ["Jordan Bardella", "Marine Le Pen"]
    assert network.requests == []
    [logged] = [record.getMessage() for record in caplog.records if "DRY_RUN" in record.message]
    email = json.loads(logged[logged.index("{") :])
    assert email["to"] == "captain@example.com"
    assert email["from"] == "CrowdPulse <alerts@example.com>"
    assert "jury and crowd diverge on 2 candidates" in email["subject"]
    assert "Difference:  -6.00 points" in email["text"]
    assert "Trois candidats absents." in email["text"]
    assert "re_test" not in caplog.text


def test_dry_run_needs_no_email_settings(call, network):
    call("record_snapshot", **snapshot(**DIVERGING))

    assert call("send_divergence_alert", date="2026-12-26")["status"] == "dry_run"
    assert network.requests == []


@pytest.mark.parametrize("value", ["false", " False "])
def test_explicit_false_is_recognised_however_it_is_written(
    call, network, live_email, monkeypatch, value
):
    monkeypatch.setenv("DRY_RUN", value)
    call("record_snapshot", **snapshot(**DIVERGING))

    assert call("send_divergence_alert", date="2026-12-26")["status"] == "sent"


@pytest.mark.parametrize("name", ["RESEND_API_KEY", "ALERT_EMAIL_TO", "ALERT_EMAIL_FROM"])
@pytest.mark.parametrize("value", ["", " \n"])
def test_missing_setting_is_named_before_anything_is_sent(
    call, network, live_email, monkeypatch, name, value
):
    monkeypatch.setenv(name, value)
    call("record_snapshot", **snapshot(**DIVERGING))

    with pytest.raises(ToolError, match=name):
        call("send_divergence_alert", date="2026-12-26")

    assert network.requests == []


def test_newline_pasted_after_the_api_key_is_ignored(call, network, live_email, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test\n")
    call("record_snapshot", **snapshot(**DIVERGING))

    call("send_divergence_alert", date="2026-12-26")

    assert network.requests[0].get_header("Authorization") == "Bearer re_test"


@pytest.mark.parametrize("key", ["re_secret\nre_secret", "re_secret…"])
def test_malformed_api_key_is_never_shown(call, network, live_email, monkeypatch, caplog, key):
    # http.client would raise an error that quotes the whole Authorization header.
    monkeypatch.setenv("RESEND_API_KEY", key)
    call("record_snapshot", **snapshot(**DIVERGING))

    with pytest.raises(ToolError, match="RESEND_API_KEY") as raised:
        call("send_divergence_alert", date="2026-12-26")

    assert "re_secret" not in str(raised.value) + caplog.text
    assert network.requests == []


@pytest.mark.parametrize("body", [b"{}", b"[]", b"<html>"])
def test_unexpected_success_response_says_the_email_may_be_sent(call, network, live_email, body):
    network.responses[RESEND_URL] = body
    call("record_snapshot", **snapshot(**DIVERGING))

    with pytest.raises(ToolError, match="may have been sent"):
        call("send_divergence_alert", date="2026-12-26")


def test_rejected_email_is_an_error_with_resends_explanation(call, network, live_email):
    body = io.BytesIO(b'{"message": "The `example.com` domain is not verified."}')
    network.responses[RESEND_URL] = urllib.error.HTTPError(
        RESEND_URL, 403, "Forbidden", Message(), body
    )
    call("record_snapshot", **snapshot(**DIVERGING))

    with pytest.raises(ToolError, match="403.*domain is not verified"):
        call("send_divergence_alert", date="2026-12-26")


def test_unreachable_resend_is_an_error(call, network, live_email):
    network.responses[RESEND_URL] = urllib.error.URLError("no route to host")
    call("record_snapshot", **snapshot(**DIVERGING))

    with pytest.raises(ToolError, match="no route to host"):
        call("send_divergence_alert", date="2026-12-26")


def test_second_run_repeats_the_same_request_so_resend_sends_it_once(call, network, live_email):
    for claude in ((0.40, 0.40, 0.2), (0.10, 0.70, 0.2)):
        call("record_snapshot", **snapshot(**DIVERGING | {"ai_claude": claude}))
        call("send_divergence_alert", date="2026-12-26")

    first, second = network.requests
    assert first.get_header("Idempotency-key") == "divergence-alert/2026-12-26"
    assert second.get_header("Idempotency-key") == "divergence-alert/2026-12-26"
    assert first.data == second.data


def test_alert_for_a_date_that_is_not_recorded_is_an_error(call, network, live_email):
    call("record_snapshot", **snapshot("2026-12-25", **DIVERGING))

    with pytest.raises(ToolError, match="2026-12-26 is not recorded"):
        call("send_divergence_alert", date="2026-12-26")

    assert network.requests == []


def test_server_exposes_exactly_the_four_tools(ledger):
    async def names():
        async with Client(create_server(ledger)) as client:
            return {tool.name for tool in await client.list_tools()}

    assert asyncio.run(names()) == {
        "get_market_odds",
        "get_news",
        "record_snapshot",
        "send_divergence_alert",
    }
