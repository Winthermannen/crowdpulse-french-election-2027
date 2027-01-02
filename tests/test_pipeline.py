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
    daily_views,
    deepseek_says,
    failure,
)

from fetchers.attention import PACE
from fetchers.news import FEEDS, fetch_headlines
from fetchers.polymarket import EVENT_URL
from fetchers.repere import DATASET_URL
from fetchers.wikipedia_polls import PAGE_URL
from jury.prompt import PROMPT_VERSION, template_hash
from mcp_server.day_record import read_records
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
        # A probability has no percent sign: "Arthaud 0.5%" is a poll score.
        assert not re.search(r"(?<![\d.])0[.][35](?![\d%])|previous|yesterday|jury", text)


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
    headlines = fetch_headlines(NOW, candidates=TRACKED)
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


@pytest.mark.parametrize(
    "broken", ["odds", "odds network", "news", "poll", "ledger", "notes", "day records"]
)
def test_the_jury_is_not_paid_for_a_day_that_cannot_be_recorded(run, ledger, network, broken):
    if broken == "poll":
        network.answers[DATASET_URL] = failure(503)
        network.answers[PAGE_URL] = failure(503)
    elif broken == "day records":
        ledger.with_name("days").mkdir()
        (ledger.with_name("days") / "2026-12-20.json").write_text("{}", encoding="utf-8")
    elif broken == "odds":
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


# --- The day record ---


def day_record(ledger, date="2026-12-26"):
    return json.loads(ledger.with_name("days").joinpath(f"{date}.json").read_text("utf-8"))


def test_a_run_records_what_the_jurors_saw_and_said(run, ledger, network):
    network.answers[CLAUDE] = claude_says(answer("Claude's view.", le_pen=0.44, bardella=0.36))
    network.answers[DEEPSEEK] = deepseek_says(answer("DeepSeek's view."))

    run()

    record = day_record(ledger)
    assert record["date"] == "2026-12-26"
    assert record["prompt"] == {"version": PROMPT_VERSION, "sha256": template_hash()}
    poll = record["evidence"]["poll"]
    assert (poll["pollster"], poll["published"]) == ("Toluna Harris Interactive", "2026-12-20")
    assert record["evidence"]["source"].startswith("Repère 2027")
    assert record["failed_feeds"] == []
    claude, deepseek = record["jurors"]["claude"], record["jurors"]["deepseek"]
    assert (claude["model"], claude["build"]) == ("claude-opus-5-6", "")
    assert (deepseek["model"], deepseek["build"]) == ("deepseek-flash", "fp_1214")
    assert claude["answer"] == answer("Claude's view.", le_pen=0.44, bardella=0.36)
    assert deepseek["answer"] == answer("DeepSeek's view.")


def test_the_record_holds_each_headline_link_and_date_and_no_title_or_summary(run, ledger, network):
    run()

    headlines = fetch_headlines(NOW, candidates=TRACKED)
    record = day_record(ledger)
    assert [(h["source"], h["link"]) for h in record["headlines"]] == [
        (h.source, h.link) for h in headlines
    ]
    assert [h["published"] for h in record["headlines"]] == [
        h.published.isoformat().replace("+00:00", "Z") for h in headlines
    ]
    assert all(set(h) == {"source", "link", "published"} for h in record["headlines"])
    text = ledger.with_name("days").joinpath("2026-12-26.json").read_text("utf-8")
    assert not [t for h in headlines for t in (h.title, h.summary) if t and t in text]


def test_the_jurors_read_the_headlines_that_the_record_lists(run, ledger, network):
    run()

    prompt = network.sent_to(CLAUDE)[0]["messages"][0]["content"]
    assert all(h["link"] in prompt for h in day_record(ledger)["headlines"])


def test_a_feed_that_failed_is_in_the_record(run, ledger, network):
    network.answers[FEEDS[3].url] = OSError("HTTP Error 403: Forbidden")

    run()

    assert day_record(ledger)["failed_feeds"] == [
        {"feed": FEEDS[3].name, "error": "HTTP Error 403: Forbidden"}
    ]


def test_the_record_names_the_fallback_when_the_dataset_fails(run, ledger, network):
    network.answers[DATASET_URL] = OSError("down")

    run()

    evidence = day_record(ledger)["evidence"]
    assert evidence["source"].startswith("the list of polls on French Wikipedia")
    assert evidence["poll"]["pollster"] == "Harris"
    assert evidence["candidacies"] == evidence["events"] == []
    prompt = network.sent_to(CLAUDE)[0]["messages"][0]["content"]
    assert "Harris for M6, RTL et L'Express" in prompt
    assert "Who is running" not in prompt


def test_both_poll_sources_failing_records_nothing_and_asks_nobody(run, ledger, network):
    network.answers[DATASET_URL] = failure(503)
    network.answers[PAGE_URL] = failure(503)
    before = ledger.read_bytes()

    with pytest.raises(SystemExit, match="nothing is recorded for 2026-12-26.*no poll"):
        run()

    assert ledger.read_bytes() == before
    assert not ledger.with_name("days").exists()
    assert not [url for url in JURORS if network.sent_to(url)]


def test_a_record_is_written_once_and_a_second_run_leaves_it_alone(run, ledger, network):
    run()
    before = (ledger.with_name("days") / "2026-12-26.json").read_bytes()

    run(NOW + timedelta(hours=1))

    assert (ledger.with_name("days") / "2026-12-26.json").read_bytes() == before
    assert [p.name for p in ledger.with_name("days").iterdir()] == ["2026-12-26.json"]


def test_a_record_that_cannot_be_written_loses_neither_the_day_nor_its_alert(
    run, ledger, live_email, network
):
    ledger.with_name("days").write_text("a file where the folder should be", encoding="utf-8")

    with pytest.raises(SystemExit, match="2026-12-26 is recorded, but its day record is not"):
        run()

    assert len(rows(ledger)) == len(TRACKED)
    assert len(notes(ledger)) > 1, "the reasons are kept all the same"
    assert len(network.sent_to(RESEND)) == 1


def test_each_day_gets_a_record_of_its_own(run, ledger):
    run()
    run(NOW + timedelta(days=1))

    assert sorted(p.name for p in ledger.with_name("days").iterdir()) == [
        "2026-12-26.json",
        "2026-12-27.json",
    ]


def test_the_record_cannot_hold_the_market_odds(run, ledger, network):
    run()

    text = (ledger.with_name("days") / "2026-12-26.json").read_text("utf-8")
    assert not re.search("polymarket|crowd|79987", text, re.IGNORECASE)


# --- Public attention ---


def spike(times):
    """What Wikimedia answers for a page read `times` as much in the last 7 days as usual."""

    def views(url):
        served = daily_views(url)
        for item in served["items"][-7:]:
            item["views"] = round(item["views"] * times)
        return served

    return views


def test_a_spike_is_read_recorded_and_shown_to_the_jurors_without_a_count(run, ledger, network):
    network.pageviews["Bruno_Retailleau"] = spike(20)

    run()

    attention = day_record(ledger)["attention"]
    assert attention == {"flagged": [{"name": "Bruno Retailleau", "times": 20.0}], "unread": []}
    for url in JURORS:
        prompt = network.sent_to(url)[0]["messages"][0]["content"]
        assert "- Bruno Retailleau: 20 times a usual week" in prompt
        assert "2000" not in prompt and "14000" not in prompt  # no view counts


def test_a_usual_week_records_nobody_and_says_so_to_the_jurors(run, ledger, network):
    run()

    assert day_record(ledger)["attention"] == {"flagged": [], "unread": []}
    prompt = network.sent_to(CLAUDE)[0]["messages"][0]["content"]
    assert prompt.count("- Nobody this week") == 1


def test_when_wikimedia_is_down_the_day_goes_on_and_the_record_and_the_jurors_say_so(
    run, ledger, network
):
    network.all_pageviews = OSError("HTTP Error 429: Too Many Requests")

    run()

    named = [name for name in TRACKED if name != "Other"]
    assert day_record(ledger)["attention"] == {"flagged": [], "unread": named}
    assert len(rows(ledger)) == len(TRACKED), "the day is recorded"
    prompt = network.sent_to(CLAUDE)[0]["messages"][0]["content"]
    assert "Could not be read today" in prompt and "Nobody this week" not in prompt


def test_the_pages_are_read_one_at_a_time_and_spaced_out(ledger):
    waits = []

    main(ledger, clock=lambda: NOW, sleep=waits.append)

    # 11 candidates, one of them "Other": 10 requests, and 9 waits between them.
    assert waits.count(PACE) == len(TRACKED) - 2


def test_a_day_record_made_before_attention_was_read_is_still_readable(ledger, run):
    run()
    path = ledger.with_name("days") / "2026-12-26.json"
    old = json.loads(path.read_text("utf-8"))
    del old["attention"], old["evidence"]["panel"]
    path.write_text(json.dumps(old), encoding="utf-8")

    [record] = read_records(ledger.with_name("days")).values()
    assert record.attention is None and record.evidence.panel == ()
