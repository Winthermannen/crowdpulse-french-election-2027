"""Tests build the site's document from a ledger. The expected numbers are worked out by hand."""

import datetime
import json
import re
from dataclasses import replace

import pytest
from fake_providers import ROOT, answer
from test_day_record import record as day_record

from dashboard.document import SPEC, main, slug
from dashboard.sources import spec_sources
from fetchers.attention import Attention
from fetchers.news import FEEDS, FailedFeed
from jury.forecast import JuryReasons
from mcp_server.day_record import JurorRecord, records_beside, write_record
from mcp_server.jury_notes import append_notes, notes_beside
from mcp_server.ledger import COLUMNS, Snapshot, append_snapshot

CANDIDATES = ("Marine Le Pen", "Édouard Philippe", "Other")
SAME = dict.fromkeys(("crowd_prob", "ai_claude", "ai_deepseek"), (0.5, 0.3, 0.2))


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / "predictions.csv"
    path.write_text(",".join(COLUMNS) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def site(tmp_path, ledger):
    """Write the document from the ledger as it is when the test asks, and return it."""

    def build():
        main(tmp_path / "site.json", ledger)
        return json.loads((tmp_path / "site.json").read_text(encoding="utf-8"))

    return build


def record(
    ledger,
    date,
    news="3 election headlines from 2 sources: lacroix 2, mediapart 1",
    names=CANDIDATES,
    **columns,
):
    """Record a day. Each column holds the probabilities of the candidates called `names`."""
    forecasts = [
        {"candidate": name} | {column: values[i] for column, values in columns.items()}
        for i, name in enumerate(names)
    ]
    snapshot = Snapshot(
        date=date,
        market_id="79987",
        question="French Presidential Election Winner",
        news_summary=news,
        forecasts=forecasts,
    )
    assert append_snapshot(ledger, snapshot, names) == len(names)


def record_two_days(ledger):
    record(
        ledger,
        "2026-12-27",
        news=(
            "4 election headlines from 3 sources, published 2026-12-20 to 2026-12-26: "
            "lacroix 2, mediapart 1, franceinfo 1"
        ),
        crowd_prob=(0.50, 0.30, 0.20),
        ai_claude=(0.44, 0.36, 0.20),
        ai_deepseek=(0.50, 0.30, 0.20),
    )
    record(
        ledger,
        "2026-12-29",
        crowd_prob=(0.30, 0.50, 0.20),
        ai_claude=(0.30, 0.49, 0.21),
        ai_deepseek=(0.30, 0.49, 0.21),
    )


def explain(ledger, date, *names):
    append_notes(
        notes_beside(ledger),
        datetime.date.fromisoformat(date),
        [JuryReasons(name, f"Claude on {name}.", f"DeepSeek on {name}.") for name in names],
    )


def with_records(ledger, *days, **changes):
    for day in days:
        write_record(
            records_beside(ledger), day_record(datetime.date.fromisoformat(day), **changes)
        )


def odds_of(day, name):
    [found] = [odds for odds in day["odds"] if odds["name"] == name]
    return found


def candidate(site, name):
    [found] = [found for found in site["candidates"] if found["name"] == name]
    return found


# --- The days ---


def test_before_the_first_run_there_are_no_days_and_the_sources_are_still_listed(site):
    empty = site()

    assert empty["days"] == [] and empty["candidates"] == [] and empty["poll"] is None
    assert empty["series"] == {
        "start": None,
        "pilot_days": 0,
        "counted_days": 0,
        "mean_gap": None,
    }
    assert len(empty["sources"]) == len(FEEDS)


def test_each_day_holds_every_answer_with_the_latest_day_and_the_favourite_first(ledger, site):
    record_two_days(ledger)

    latest, first = site()["days"]

    assert (latest["date"], first["date"]) == ("2026-12-29", "2026-12-27")
    assert [odds["name"] for odds in latest["odds"]] == [
        "Édouard Philippe",
        "Marine Le Pen",
        "Other",
    ]
    le_pen = odds_of(first, "Marine Le Pen")
    assert (le_pen["crowd"], le_pen["claude"], le_pen["deepseek"]) == (0.50, 0.44, 0.50)
    assert le_pen["jury"] == pytest.approx(0.47)
    assert le_pen["gap"] == pytest.approx(-0.03)


def test_a_day_says_how_far_the_jury_and_the_crowd_moved(ledger, site):
    record_two_days(ledger)

    latest, first = site()["days"]

    # The crowd: Philippe 30% to 50%. The jury's average: 33% to 49%.
    philippe = odds_of(latest, "Édouard Philippe")
    assert philippe["crowd_change"] == pytest.approx(0.20)
    assert philippe["jury_change"] == pytest.approx(0.16)
    assert {odds["jury_change"] for odds in first["odds"]} == {None}


def test_the_alert_line_and_the_mean_gap_are_worked_out_for_each_day(ledger, site):
    record(
        ledger,
        "2026-12-27",
        crowd_prob=(0.50, 0.30, 0.20),
        ai_claude=(0.44, 0.35, 0.21),
        ai_deepseek=(0.44, 0.34, 0.22),
    )

    built = site()

    assert built["alert_line"] == 0.03
    [day] = built["days"]
    assert day["diverging"] == 2
    assert day["mean_gap"] == pytest.approx(4.0)  # of 6, 4.5 and 1.5 points
    assert [odds["name"] for odds in day["odds"] if odds["diverges"]] == [
        "Marine Le Pen",
        "Édouard Philippe",
    ]


def test_a_day_says_which_sources_fed_it_and_which_are_no_longer_configured(ledger, site):
    record_two_days(ledger)

    news = site()["days"][1]["news"]

    assert (news["headlines"], news["first"], news["last"]) == (4, "2026-12-20", "2026-12-26")
    assert news["feeds"] == [
        {"id": "lacroix", "name": "La Croix", "headlines": 2},
        {"id": "mediapart", "name": "Mediapart", "headlines": 1},
        {"id": "franceinfo", "name": None, "headlines": 1},
    ]


def test_a_summary_it_cannot_read_is_kept_as_recorded(ledger, site):
    record(ledger, "2026-12-27", news="2 election headlines from 1 source", **SAME)

    news = site()["days"][0]["news"]

    assert news["text"] == "2 election headlines from 1 source"
    assert news["headlines"] is None and news["feeds"] == []


# --- The candidates ---


def test_the_five_highest_named_candidates_are_the_leaders(ledger, site):
    names = ("A One", "B Two", "C Three", "D Four", "E Five", "F Six", "Other")
    chances = (0.05, 0.1, 0.3, 0.15, 0.08, 0.02, 0.3)
    record(ledger, "2026-12-27", names=names, crowd_prob=chances, ai_claude=chances, ai_deepseek=chances)  # fmt: skip

    found = site()["candidates"]

    assert [(c["name"], c["rank"]) for c in found if c["leader"]] == [
        ("C Three", 1),
        ("D Four", 2),
        ("B Two", 3),
        ("E Five", 4),
        ("A One", 5),
    ]
    assert [c["name"] for c in found if not c["leader"]] == ["F Six"], "Other is nobody"


def test_every_candidate_has_a_readable_address(ledger, site):
    tracked = json.loads((ROOT / "data/candidates.json").read_text(encoding="utf-8"))["candidates"]

    assert slug("Jean-Luc Mélenchon") == "jean-luc-melenchon"
    assert slug("Édouard Philippe") == "edouard-philippe"
    assert len({slug(name) for name in tracked}) == len(tracked)

    record(ledger, "2026-12-27", **SAME)
    built = site()
    assert candidate(built, "Marine Le Pen")["slug"] == "marine-le-pen"
    assert odds_of(built["days"][0], "Marine Le Pen")["slug"] == "marine-le-pen"
    assert odds_of(built["days"][0], "Other")["slug"] is None


def test_a_candidate_who_is_no_longer_recorded_keeps_a_page_without_a_rank(ledger, site):
    record(ledger, "2026-12-27", **SAME)
    halves = dict.fromkeys(SAME, (0.5, 0.5))
    record(ledger, "2026-12-28", names=("Marine Le Pen", "Other"), **halves)

    found = site()["candidates"]

    assert [c["name"] for c in found] == ["Marine Le Pen", "Édouard Philippe"]
    gone = found[1]
    assert (gone["rank"], gone["leader"], gone["last_recorded"]) == (None, False, "2026-12-27")
    assert gone["reading"] is None


# --- The jury's reasons ---


def test_the_recorded_reasons_stand_with_the_day_and_the_candidate(ledger, site):
    record_two_days(ledger)
    explain(ledger, "2026-12-27", "Marine Le Pen")
    explain(ledger, "2026-12-29", "Édouard Philippe")

    latest, first = site()["days"]

    assert odds_of(latest, "Édouard Philippe")["reasons"] == {
        "claude": "Claude on Édouard Philippe.",
        "deepseek": "DeepSeek on Édouard Philippe.",
    }
    assert odds_of(latest, "Marine Le Pen")["reasons"] is None
    assert odds_of(first, "Marine Le Pen")["reasons"]["claude"] == "Claude on Marine Le Pen."


def test_a_day_record_adds_the_reasons_that_the_notes_leave_out(ledger, site):
    record_two_days(ledger)
    explain(ledger, "2026-12-29", "Marine Le Pen")
    jurors = {
        name: JurorRecord(model=name, answer=answer(f"{name} says so."))
        for name in ("claude", "deepseek")
    }
    with_records(ledger, "2026-12-29", jurors=jurors)

    day = site()["days"][0]

    assert odds_of(day, "Marine Le Pen")["reasons"]["claude"] == "Claude on Marine Le Pen."
    assert odds_of(day, "Édouard Philippe")["reasons"] == {
        "claude": "claude says so.",
        "deepseek": "deepseek says so.",
    }


def test_an_unusable_reason_in_a_day_record_is_empty_and_a_strange_answer_has_none(ledger, site):
    record(ledger, "2026-12-29", **SAME)
    jurors = {
        "claude": JurorRecord(model="c", answer=answer("x" * 601)),
        "deepseek": JurorRecord(model="d", answer={"something": "else"}),
    }
    with_records(ledger, "2026-12-29", jurors=jurors)

    [day] = site()["days"]

    assert odds_of(day, "Marine Le Pen")["reasons"] == {"claude": "", "deepseek": ""}


# --- The poll and the series ---


def test_until_a_day_has_a_record_every_day_is_a_pilot(ledger, site):
    record_two_days(ledger)

    built = site()

    assert built["series"]["start"] is None and built["poll"] is None
    assert [day["pilot"] for day in built["days"]] == [True, True]
    assert not any(day["starts_series"] for day in built["days"])
    assert all(day["record"] is None for day in built["days"])


def test_the_series_starts_with_the_first_record_and_leaves_the_pilot_out(ledger, site):
    record_two_days(ledger)  # mean gaps 2.00 and 0.67 points
    with_records(ledger, "2026-12-29")

    built = site()

    assert built["series"]["start"] == "2026-12-29"
    assert (built["series"]["pilot_days"], built["series"]["counted_days"]) == (1, 1)
    assert built["series"]["mean_gap"] == pytest.approx(2 / 3)
    assert [(day["pilot"], day["starts_series"]) for day in built["days"]] == [
        (False, True),
        (True, False),
    ]


def test_the_poll_has_its_pollster_sponsor_dates_and_notice(ledger, site):
    record_two_days(ledger)
    with_records(ledger, "2026-12-29")

    poll = site()["poll"]

    assert (poll["read_on"], poll["published"], poll["age"]) == ("2026-12-29", "2026-12-20", 9)
    assert poll["pollster"] == "Toluna Harris Interactive"
    assert poll["sponsor"] == "M6, RTL et L'Express"
    assert poll["fieldwork"] == "15-17 décembre 2026" and poll["sample"] == "2 059 inscrits"
    assert poll["link"].startswith("https://www.commission-des-sondages.fr/files/notices/2026/")
    assert poll["scores"][0] == {"name": "Marine Le Pen", "percent": 31}
    duel = poll["duels"][0]
    assert (duel["a"]["name"], duel["b"]["name"], duel["age"]) == ("M. Le Pen", "D. Lisnard", 9)
    assert poll["source"] == "Repère 2027, on data.gouv.fr, under the Licence Ouverte 2.0"
    assert poll["candidacies_checked"] == "2026-12-25"
    assert poll["also_read"] == ["who is running", "the calendar of the election"]


def test_the_poll_lists_only_what_the_jurors_really_read(ledger, site):
    record(ledger, "2026-12-29", **SAME)
    evidence = day_record(datetime.date(2026, 12, 29)).evidence
    bare = replace(evidence, candidacies=(), events=(), duels=())
    with_records(ledger, "2026-12-29", evidence=bare)

    poll = site()["poll"]

    assert poll["also_read"] == [] and poll["duels"] == []


def test_a_day_of_prompt_version_2_names_the_one_poll_and_the_facts(ledger, site):
    record_two_days(ledger)
    with_records(ledger, "2026-12-29")

    assert site()["days"][0]["record"]["also_read"] == [
        "the latest poll",
        "the basic facts of the election",
    ]
    assert site()["poll"]["panel"] == 0


def test_a_day_of_prompt_version_3_names_the_panel_and_the_public_attention(ledger, site):
    record_two_days(ledger)
    with_records(ledger, "2026-12-29", attention=Attention())
    panel = day_record(datetime.date(2026, 12, 29)).evidence.panel

    document = site()

    attention = "whose Wikipedia page people read far more than usual"
    assert document["days"][0]["record"]["also_read"] == [
        "the latest poll of each pollster",
        "the basic facts of the election",
        attention,
    ]
    assert document["poll"]["panel"] == len(panel) > 1
    assert document["poll"]["also_read"][-2:] == ["the latest poll of each pollster", attention]


def test_without_a_panel_the_jurors_are_not_said_to_have_read_one(ledger, site):
    record_two_days(ledger)
    evidence = replace(day_record(datetime.date(2026, 12, 29)).evidence, panel=())
    with_records(ledger, "2026-12-29", evidence=evidence, attention=Attention())

    document = site()

    assert document["days"][0]["record"]["also_read"][0] == "the latest poll"
    assert document["poll"]["panel"] == 0


def test_a_day_names_its_poll_prompt_models_and_failed_feeds_and_links_its_record(ledger, site):
    record_two_days(ledger)
    failed = [FailedFeed("melenchon2027", "HTTP Error 403: Forbidden")]
    with_records(ledger, "2026-12-29", failed_feeds=failed)

    kept = site()["days"][0]["record"]

    assert kept["link"].endswith("/blob/main/data/days/2026-12-29.json")
    assert (kept["pollster"], kept["poll_age"]) == ("Toluna Harris Interactive", 9)
    assert (kept["prompt_version"], kept["headlines"]) == ("2", 1)
    assert kept["models"] == [{"juror": "claude", "model": "claude-opus-5-6", "build": ""}]
    assert kept["failed_feeds"] == [
        {"feed": "melenchon2027", "error": "HTTP Error 403: Forbidden"}
    ]


# --- What the evidence says about the crowd's odds ---


def test_a_leader_is_read_only_from_the_poll_the_facts_and_the_headlines(ledger, site):
    record_two_days(ledger)
    with_records(ledger, "2026-12-29")

    reading = candidate(site(), "Marine Le Pen")["reading"]

    facts = " ".join(reading["facts"])
    assert "Toluna Harris Interactive’s poll, dated 20 December 2026, has Marine Le Pen at 31%" in facts  # fmt: skip
    assert "in place 1" in facts
    assert "In a run-off poll dated 20 December 2026 (Toluna Harris Interactive), Marine Le Pen has 50% against D. Lisnard with 50%" in facts  # fmt: skip
    assert "says Marine Le Pen has declared a candidacy for Rassemblement national" in facts
    assert "The one headline of the day is kept as a link only" in facts
    assert "The poll points the same way" in reading["summary"]
    assert "the full reason is uncertain" in reading["summary"]


def test_a_leader_the_poll_does_not_explain_is_said_to_be_uncertain(ledger, site):
    record_two_days(ledger)
    with_records(ledger, "2026-12-29")

    reading = candidate(site(), "Édouard Philippe")["reading"]

    assert "in place 5" in " ".join(reading["facts"])
    assert reading["summary"].startswith("The evidence held here does not explain this price.")


def test_below_the_leaders_a_low_price_is_not_called_unexplained(ledger, site):
    names = ("A One", "B Two", "C Three", "D Four", "E Five", "Édouard Philippe")
    chances = (0.3, 0.2, 0.2, 0.15, 0.1, 0.05)
    record(ledger, "2026-12-29", names=names, crowd_prob=chances, ai_claude=chances, ai_deepseek=chances)  # fmt: skip
    with_records(ledger, "2026-12-29")

    reading = candidate(site(), "Édouard Philippe")["reading"]

    assert "does not explain" not in reading["summary"]
    assert "the reason is uncertain" in reading["summary"]
    assert reading["facts"]


def test_without_a_day_record_no_reason_is_invented(ledger, site):
    record_two_days(ledger)

    reading = candidate(site(), "Marine Le Pen")["reading"]

    assert reading["facts"] == []
    assert "The reason is unknown" in reading["summary"]


def test_the_jury_knows_nothing_of_the_site():
    """The jurors' briefing, prompt and answers never read what the site says of the odds."""
    for path in (ROOT / "src" / "jury").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "dashboard" not in text and "site.json" not in text, path.name


# --- The sources ---


def test_it_lists_every_news_source_with_its_name_and_links(site):
    sources = site()["sources"]

    assert len(FEEDS) == 46
    assert [(source["id"], source["feed"]) for source in sources] == [
        (feed.name, feed.url) for feed in FEEDS
    ]
    [la_croix] = [source for source in sources if source["id"] == "lacroix"]
    assert la_croix["name"] == "La Croix" and la_croix["site"].startswith("https://")


def test_the_source_list_is_the_one_the_fetcher_reads():
    sources = spec_sources(SPEC.read_text(encoding="utf-8"))

    assert [source.id for source in sources] == [feed.name for feed in FEEDS]
    assert [source.feed for source in sources] == [feed.url for feed in FEEDS]


# --- The file ---


def test_running_it_twice_changes_nothing(tmp_path, ledger, site):
    record_two_days(ledger)
    before = ledger.read_bytes()
    site()
    first = (tmp_path / "site.json").read_bytes()

    site()

    assert (tmp_path / "site.json").read_bytes() == first
    assert ledger.read_bytes() == before


@pytest.mark.parametrize("damaged", ["predictions.csv", "jury_notes.csv", "days/2026-12-29.json"])
def test_damaged_data_writes_nothing(tmp_path, ledger, damaged):
    record_two_days(ledger)
    path = tmp_path / damaged
    path.parent.mkdir(exist_ok=True)
    path.write_text("not,the,header\n", encoding="utf-8")

    with pytest.raises(SystemExit, match=f"not built.*{path.name}"):
        main(tmp_path / "site.json", ledger)

    assert not (tmp_path / "site.json").exists()


def test_the_repository_ledger_builds(tmp_path):
    main(tmp_path / "site.json", ROOT / "data/predictions.csv")

    assert json.loads((tmp_path / "site.json").read_text(encoding="utf-8"))["days"]


def test_the_readme_title_names_the_election_and_links_the_dashboard():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert readme.startswith("# CrowdPulse: 2027 French Presidential Election\n")
    assert re.search(r"\[[^\]]*dashboard[^\]]*\]\(https://[^)]+\)", readme, re.IGNORECASE)
