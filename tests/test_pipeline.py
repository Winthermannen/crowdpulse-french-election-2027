"""Tests run the whole day. Only the network, the keys, the clock and the waiting are faked."""

import csv
import json
import logging
import re
from datetime import UTC, datetime, timedelta

import pytest
from fake_providers import (
    CLAUDE,
    DEEPSEEK,
    ROOT,
    TRACKED,
    FakeProviders,
    answer,
    claude_says,
    deepseek_says,
    failure,
)

from fetchers.news import FEEDS, fetch_headlines
from fetchers.polymarket import EVENT_URL
from pipeline import main

NOW = datetime(2026, 12, 26, 18, tzinfo=UTC)
JURORS = (CLAUDE, DEEPSEEK)
RESEND = "https://api.resend.com/emails"


@pytest.fixture(autouse=True)
def network(monkeypatch):
    """No test in this file can reach the real network, and none starts with email settings."""
    fake = FakeProviders()
    fake.install(monkeypatch)
    fake.answers[EVENT_URL] = (ROOT / "tests/fixtures/polymarket_event.json").read_bytes()
    for feed in FEEDS:
        fake.answers[feed.url] = (ROOT / f"tests/fixtures/news/{feed.name}.xml").read_bytes()
    for name in ("DRY_RUN", "RESEND_API_KEY", "ALERT_EMAIL_TO", "ALERT_EMAIL_FROM"):
        monkeypatch.delenv(name, raising=False)
    return fake


@pytest.fixture
def live_email(monkeypatch, network):
    """Settings under which a real email would go out, with Resend's documented response."""
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("ALERT_EMAIL_TO", "captain@example.com")
    monkeypatch.setenv("ALERT_EMAIL_FROM", "CrowdPulse <alerts@example.com>")
    network.answers[RESEND] = {"id": "49a3999c-0ce1-4ea6-ab68-afcd6dc2e794"}


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / "predictions.csv"
    path.write_bytes((ROOT / "data/predictions.csv").read_bytes().splitlines(keepends=True)[0])
    return path


@pytest.fixture
def run(ledger):
    return lambda now=NOW: main(ledger, clock=lambda: now, sleep=lambda seconds: None)


def rows(ledger):
    with ledger.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_a_run_records_the_crowd_and_the_jury_for_the_day(run, ledger, network):
    network.answers[CLAUDE] = claude_says(answer(le_pen=0.44, bardella=0.36))

    run()

    recorded = rows(ledger)
    assert [row["candidate"] for row in recorded] == TRACKED
    le_pen = recorded[TRACKED.index("Marine Le Pen")]
    assert le_pen["date"] == "2026-12-26"
    assert le_pen["question"] == "French Presidential Election Winner"
    # Recorded price 0.4995, normalised by hand in test_polymarket.py.
    assert float(le_pen["crowd_prob"]) == pytest.approx(0.493090, abs=1e-6)
    assert (le_pen["ai_claude"], le_pen["ai_deepseek"]) == ("0.44", "0.5")
    assert float(le_pen["ai_avg"]) == pytest.approx(0.47)


def notes(ledger):
    with ledger.with_name("jury_notes.csv").open(encoding="utf-8", newline="") as file:
        return [tuple(row) for row in csv.reader(file)]


def test_a_run_records_why_the_jury_rates_the_three_highest_as_it_does(run, ledger, network):
    chances = {"le_pen": 0.4, "bardella": 0.3, "philippe": 0.2, "other": 0.1}
    network.answers[CLAUDE] = claude_says(answer("Claude's view.", **chances))
    network.answers[DEEPSEEK] = deepseek_says(answer("DeepSeek's view.", **chances))

    run()

    assert notes(ledger) == [
        ("date", "candidate", "claude", "deepseek"),
        ("2026-12-26", "Marine Le Pen", "Claude's view.", "DeepSeek's view."),
        ("2026-12-26", "Jordan Bardella", "Claude's view.", "DeepSeek's view."),
        ("2026-12-26", "Édouard Philippe", "Claude's view.", "DeepSeek's view."),
    ]


def test_a_later_day_adds_a_candidate_that_moved_since_the_previous_one(run, ledger, network):
    chances = {"le_pen": 0.4, "bardella": 0.3, "philippe": 0.2, "other": 0.1}
    network.answers[CLAUDE] = claude_says(answer(**chances))
    network.answers[DEEPSEEK] = deepseek_says(answer(**chances))
    run()
    chances |= {"le_pen": 0.32, "other": 0.18}
    network.answers[CLAUDE] = claude_says(answer(**chances))
    network.answers[DEEPSEEK] = deepseek_says(answer(**chances))

    run(NOW + timedelta(days=3))

    explained = [name for date, name, *_ in notes(ledger) if date == "2026-12-29"]
    assert explained == ["Marine Le Pen", "Jordan Bardella", "Édouard Philippe", "Other"]


def test_a_move_is_measured_from_the_previous_recorded_day_and_not_the_first(run, ledger, network):
    days = [
        {"le_pen": 0.40, "bardella": 0.28, "philippe": 0.20, "attal": 0.02, "other": 0.10},
        {"le_pen": 0.40, "bardella": 0.28, "philippe": 0.20, "attal": 0.10, "other": 0.02},
        {"le_pen": 0.32, "bardella": 0.28, "philippe": 0.20, "attal": 0.10, "other": 0.10},
    ]
    for number, chances in enumerate(days):
        network.answers[CLAUDE] = claude_says(answer(**chances))
        network.answers[DEEPSEEK] = deepseek_says(answer(**chances))
        run(NOW + timedelta(days=number))

    # Since the first day Attal is up 8 points and Other is where it was. Since the second day
    # Attal is where he was and Other is up 8 points.
    explained = [name for date, name, *_ in notes(ledger) if date == "2026-12-28"]
    assert explained == ["Marine Le Pen", "Jordan Bardella", "Édouard Philippe", "Other"]


def test_a_day_with_an_unusable_reason_is_recorded_with_an_empty_one(run, ledger, network):
    network.answers[DEEPSEEK] = deepseek_says(answer({"Marine Le Pen": " "}))

    run()

    assert len(rows(ledger)) == len(TRACKED)
    assert notes(ledger)[1] == (
        "2026-12-26",
        "Marine Le Pen",
        "Polls and party news point this way.",
        "",
    )


def test_reasons_that_cannot_be_written_lose_neither_the_day_nor_its_alert(
    run, ledger, live_email, network
):
    ledger.with_name("jury_notes.csv").symlink_to("nowhere/jury_notes.csv")

    with pytest.raises(SystemExit, match="2026-12-26 is recorded, but its reasons are not"):
        run()

    assert len(rows(ledger)) == len(TRACKED)
    assert len(network.sent_to(RESEND)) == 1


def test_no_earlier_day_or_reason_reaches_a_juror(run, network):
    network.answers[CLAUDE] = claude_says(answer("The verdict on appeal decides it."))
    run()

    run(NOW + timedelta(days=1))

    for url in JURORS:
        _, second = network.sent_to(url)
        text = json.dumps(second, ensure_ascii=False)
        assert "verdict on appeal" not in text
        assert not re.search("0[.][35]|previous|yesterday|jury", text)


def test_the_jurors_are_asked_the_same_whatever_the_market_says(run, network, tmp_path):
    """The odds are fetched first, so this proves that they do not leak into the prompt."""
    run()
    event = json.loads(network.answers[EVENT_URL])
    prices = {"Marine Le Pen": 0.2935, "David Lisnard": 0.4995}  # the two leaders, swapped
    for market in event["markets"]:
        if (price := prices.get(market["groupItemTitle"])) is not None:
            market["outcomePrices"] = json.dumps([str(price), str(1 - price)])
    network.answers[EVENT_URL] = event
    other_ledger = tmp_path / "other" / "predictions.csv"
    other_ledger.parent.mkdir()
    other_ledger.write_bytes((ROOT / "data/predictions.csv").read_bytes().splitlines(True)[0])

    main(other_ledger, clock=lambda: NOW, sleep=lambda seconds: None)

    le_pen = TRACKED.index("Marine Le Pen")
    assert float(rows(other_ledger)[le_pen]["crowd_prob"]) == pytest.approx(0.289733, abs=1e-6)
    for url in JURORS:
        first, second = network.sent_to(url)
        assert first == second
        assert "polymarket" not in json.dumps(first).lower()


def test_the_news_summary_counts_the_headlines_but_quotes_none(run, ledger, network):
    """The ledger will be public, and the outlets keep the copyright in their texts."""
    run()

    [summary] = {row["news_summary"] for row in rows(ledger)}
    headlines = fetch_headlines(NOW)
    assert summary.startswith(f"{len(headlines)} election headlines from ")
    assert "elabe" in summary
    texts = [text for h in headlines for text in (h.title, h.summary, h.link) if text]
    assert not [text for text in texts if text in summary]


def test_the_alert_covers_what_was_recorded(run, live_email, network):
    network.answers[CLAUDE] = claude_says(answer(le_pen=0.44, bardella=0.36))

    run()

    [email] = network.sent_to(RESEND)
    assert "2026-12-26" in email["subject"]
    assert "Marine Le Pen" not in email["text"]  # 49.31% against 48.00%
    assert "David Lisnard\n  Crowd:       28.97%\n  AI average:  0.00%" in email["text"]


def test_without_an_explicit_false_the_email_is_only_logged(run, network, caplog):
    caplog.set_level(logging.INFO)

    run()

    assert not network.sent_to(RESEND)
    assert "DRY_RUN, email not sent" in caplog.text


def test_a_second_run_that_day_asks_nobody_and_changes_nothing(run, ledger, network):
    run()
    before, asked = ledger.read_bytes(), len(network.requests)

    run(NOW + timedelta(hours=1))

    assert ledger.read_bytes() == before
    assert len(network.requests) == asked


def test_a_run_that_failed_to_send_can_be_repeated(run, ledger, live_email, network):
    network.answers[RESEND] = [failure(500), network.answers[RESEND]]

    with pytest.raises(SystemExit, match="2026-12-26 is recorded, but.*500"):
        run()
    before = ledger.read_bytes()
    run()

    assert len(rows(ledger)) == len(TRACKED)
    assert ledger.read_bytes() == before
    first, second = network.sent_to(RESEND)
    assert first == second


def test_a_failed_juror_means_nothing_is_recorded_or_sent(run, ledger, live_email, network):
    network.answers[DEEPSEEK] = failure(400, "check your account")
    before = ledger.read_bytes()

    with pytest.raises(SystemExit, match="nothing is recorded for 2026-12-26.*deepseek.*400"):
        run()

    assert ledger.read_bytes() == before
    assert not ledger.with_name("jury_notes.csv").exists()
    assert not network.sent_to(RESEND)


def test_a_market_without_a_title_is_reported_like_any_other_failure(run, ledger, network):
    network.answers[EVENT_URL] = json.loads(network.answers[EVENT_URL]) | {"title": ""}
    before = ledger.read_bytes()

    with pytest.raises(SystemExit, match="(?s)nothing is recorded for 2026-12-26.*question"):
        run()

    assert ledger.read_bytes() == before


def test_a_recorded_day_that_cannot_be_read_back_is_reported(run, ledger):
    run()
    damaged = ledger.read_text(encoding="utf-8").replace(",0.5,", ",half,")
    ledger.write_text(damaged, encoding="utf-8")

    with pytest.raises(SystemExit, match="2026-12-26 is recorded, but.*predictions.csv"):
        run()


@pytest.mark.parametrize("broken", ["odds", "odds network", "news", "ledger", "notes"])
def test_the_jury_is_not_paid_for_a_day_that_cannot_be_recorded(run, ledger, network, broken):
    if broken == "odds":
        network.answers[EVENT_URL] = b"{}"
    elif broken == "odds network":
        network.answers[EVENT_URL] = failure(503)
    elif broken == "news":
        network.answers |= {feed.url: b"<rss/>" for feed in FEEDS}
    elif broken == "notes":
        ledger.with_name("jury_notes.csv").write_text("not,the,header\n", encoding="utf-8")
    else:
        ledger.write_text("date,candidate\n", encoding="utf-8")
    before = ledger.read_bytes()

    with pytest.raises(SystemExit, match="nothing is recorded for 2026-12-26"):
        run()

    assert ledger.read_bytes() == before
    assert not [url for url in JURORS if network.sent_to(url)]
