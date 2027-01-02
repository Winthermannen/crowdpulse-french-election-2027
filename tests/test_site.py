"""Builds the real site from a ledger, with npm's packages, and reads its pages.

It needs Node and `npm ci` in web/, and is skipped without them. What the numbers should be is
tested in test_dashboard.py: this checks that the pages show them, and that they hold together.
"""

import os
import re
import shutil
import subprocess
from html import unescape
from html.parser import HTMLParser

import pytest
from fake_providers import ROOT, answer
from test_dashboard import (
    SAME,
    explain,
    record,
    record_two_days,
    with_records,
)

from dashboard.document import main
from fetchers.attention import Attention
from fetchers.news import FailedFeed
from mcp_server.day_record import JurorRecord
from mcp_server.ledger import COLUMNS

WEB = ROOT / "web"
ASTRO = WEB / "node_modules" / ".bin" / "astro"
BASE = "/crowdpulse"  # as on GitHub Pages, where the site is not at the root
LOUD = "<script>alert(1)</script>"

pytestmark = pytest.mark.skipif(not ASTRO.exists(), reason="needs `npm ci` in web/")


def build(tmp_path, fill):
    """Build the site from the ledger that `fill` records, and return its pages by address."""
    ledger = tmp_path / "predictions.csv"
    ledger.write_text(",".join(COLUMNS) + "\n", encoding="utf-8")
    fill(ledger)
    main(tmp_path / "site.json", ledger)
    # Astro moves files into the folder, so it must be on the same disk as the project.
    output = WEB / ".astro" / f"test-{os.getpid()}"
    environment = os.environ | {
        "SITE_DATA": str(tmp_path / "site.json"),
        "DASHBOARD_URL": f"https://owner.example{BASE}/",
        "ASTRO_TELEMETRY_DISABLED": "1",
    }
    try:
        done = subprocess.run(
            [ASTRO, "build", "--outDir", output],
            cwd=WEB, env=environment, capture_output=True, text=True,
        )  # fmt: skip
        assert done.returncode == 0, done.stdout + done.stderr
        files = {f"/{path.relative_to(output)}": path for path in output.rglob("*.*")}
        return {
            name.removesuffix("index.html"): path.read_text("utf-8") if name.endswith("html") else ""
            for name, path in files.items()
        }
    finally:
        shutil.rmtree(output, ignore_errors=True)


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    """A pilot day, then the first day of the series, with text that tries to add markup."""

    def fill(ledger):
        record_two_days(ledger)
        explain(ledger, "2026-12-27", "Marine Le Pen")
        jurors = {
            "claude": JurorRecord(model="claude-opus-5-6", answer=answer(LOUD)),
            "deepseek": JurorRecord(model="deepseek-v4", answer=answer("x" * 601)),
        }
        failed = [FailedFeed("melenchon2027", LOUD)]
        with_records(
            ledger, "2026-12-29", jurors=jurors, failed_feeds=failed, attention=Attention()
        )

    return build(tmp_path_factory.mktemp("site"), fill)


@pytest.fixture(scope="module")
def pilot(tmp_path_factory):
    return build(tmp_path_factory.mktemp("pilot"), lambda ledger: record(ledger, "2026-12-27", **SAME))


@pytest.fixture(scope="module")
def empty(tmp_path_factory):
    return build(tmp_path_factory.mktemp("empty"), lambda ledger: None)


def words(html):
    """What a reader sees of it: the text, without tags and with single spaces."""
    html = re.sub(r"<(style|title|head).*?</\1>", " ", html, flags=re.DOTALL)
    html = re.sub(r"<!--.*?-->", "", html, flags=re.DOTALL)
    html = re.sub(r"</?(strong|b|a|tspan)\b[^>]*>", "", html)  # these do not separate words
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def section(page, name):
    return page.split(f'id="{name}"')[1].split("</section>")[0]


class Links(HTMLParser):
    """Collects what a page links to and loads, and the ids in it."""

    def __init__(self, text):
        super().__init__()
        self.links, self.loads, self.ids, self.current = [], [], set(), []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        given = dict(attrs)
        self.ids.add(given.get("id"))
        if tag == "a":
            self.links.append(given["href"])
            if given.get("aria-current"):
                self.current.append(given["href"])
        elif found := given.get("src") or (tag == "link" and given.get("href")):
            self.loads.append(found)


def test_the_start_page_sets_the_crowd_against_the_jury_and_links_each_leader(pages):
    page = pages["/"]

    assert "Who will win the French presidency in 2027?" in words(page)
    assert "On 29 December 2026 the crowd gives Édouard Philippe a 50% chance." in words(page)
    leaders = section(page, "leaders")
    assert re.search(r"Édouard Philippe .*Crowd 50% AI jury 49%.* Marine Le Pen", words(leaders))
    assert f'href="{BASE}/candidates/edouard-philippe/"' in leaders
    assert "Other" not in words(leaders)
    assert "names no leader between them" in words(page)


def test_the_tabs_are_on_every_page_and_mark_where_the_reader_is(pages):
    at = {
        "/": "/",
        "/candidates/": "/candidates/",
        "/candidates/marine-le-pen/": "/candidates/",
        "/polls/": "/polls/",
        "/scoreboard/": "/scoreboard/",
        "/days/2026-12-29/": "/scoreboard/",
        "/method/": "/method/",
    }
    for address, tab in at.items():
        found = Links(pages[address])
        assert found.current == [BASE + tab], address
        assert {BASE + path for path in at.values()} <= set(found.links), address


def test_a_candidates_page_holds_the_verdict_the_reading_and_the_earlier_verdicts(pages):
    page = pages["/candidates/marine-le-pen/"]

    verdict = words(section(page, "verdict"))
    assert f"Claude 30% {LOUD}" in verdict
    assert "DeepSeek 30% No usable reason given." in verdict
    assert "Written by the AI models and not fact-checked." in verdict
    assert "The poll points the same way" in words(section(page, "crowd"))
    earlier = words(section(page, "earlier"))
    assert "27 December 2026" in earlier and "Claude on Marine Le Pen." in earlier
    assert "No. 2 on Polymarket" in words(page)


def test_a_missing_day_is_only_bridged_and_each_forecaster_is_drawn(pages):
    chart = section(pages["/candidates/marine-le-pen/"], "trend").split("</svg>")[0]

    for forecaster in ("crowd", "claude", "deepseek"):
        assert chart.count(f'data-bridge="{forecaster}"') == 1  # nothing recorded for the 28th
        assert chart.count(f'data-mark="{forecaster}"') == 1
    assert "27 Dec · Crowd 50% · Claude 44% · DeepSeek 50%" in words(chart)


def test_the_poll_tab_shows_the_poll_with_what_french_rules_ask_for(pages):
    poll = words(pages["/polls/"])

    assert "On 29 December 2026 both jurors read this poll together with the news." in poll
    assert "It is one poll, not an average, and it was 9 days old." in poll
    assert (
        "Toluna Harris Interactive for M6, RTL et L'Express, fieldwork 15-17 décembre 2026, "
        "2 059 inscrits, dated 20 December 2026"
    ) in poll
    assert "M. Le Pen 50% D. Lisnard 50%" in poll
    assert "margins of error" in poll and "Commission des sondages" in poll
    assert "A poll is a snapshot, not a forecast." in poll


def test_the_site_says_what_the_jurors_of_prompt_version_3_read(pages, pilot):
    panel = "the latest poll of each pollster"
    attention = "whose Wikipedia page people read far more than usual"

    for address in ("/", "/polls/", "/days/2026-12-29/", "/method/"):
        assert panel in words(pages[address]) and attention in words(pages[address]), address
    poll = words(pages["/polls/"])
    assert re.search(r"They also read the latest poll of \d+ pollsters, which this page", poll)
    assert panel in words(pilot["/"]) and attention in words(pilot["/"]), "what the series adds"
    assert panel not in words(pages["/days/2026-12-27/"]), "a pilot day had only the news"


def test_the_scoreboard_has_the_gap_the_charts_and_every_day(pages):
    page = pages["/scoreboard/"]

    assert "Over the 1 day of the series, without the pilot, and all candidates" in words(page)
    assert "0.67" in words(page)
    gap = section(page, "gap")
    assert gap.count("data-alert-band") == 3 and gap.count("data-alert-line") == 6
    assert section(page, "trend").count("<figure") == 3
    days = words(section(page, "days"))
    assert "29 December 2026 start of the series" in days
    assert "27 December 2026 pilot, news only" in days


def test_a_days_page_has_each_answer_the_reasons_and_what_was_read(pages):
    pilot, first = pages["/days/2026-12-27/"], pages["/days/2026-12-29/"]

    assert "Marine Le Pen 50.00% 44.00% 50.00% 47.00% −3.00" in words(pilot)
    assert "4 election headlines from 3 sources" in words(pilot)
    assert "franceinfo (no longer configured) 1" in words(pilot)
    assert f'href="{BASE}/method/#source-lacroix"' in pilot
    assert "Pilot day: the jurors read only the news" in words(pilot)
    assert "Prompt version 2. Models: claude claude-opus-5-6, deepseek deepseek-v4." in words(first)
    assert f"Feeds that failed that day: melenchon2027: {LOUD}" in words(first)


def test_recorded_text_cannot_add_markup_and_the_site_needs_no_script(pages):
    for address, page in pages.items():
        assert "<script" not in page, address


def test_every_link_within_the_site_leads_somewhere_and_nothing_is_loaded_from_elsewhere(pages):
    found = {address: Links(page) for address, page in pages.items() if page}
    for address, page in found.items():
        for load in page.loads:
            assert load.startswith(f"{BASE}/") and load.removeprefix(BASE) in pages, load
        for link in page.links:
            if link.startswith("https://"):
                continue
            path, _, anchor = link.partition("#")
            target = path.removeprefix(BASE) if path else address
            assert target in found, f"{address} links to {link}"
            assert not anchor or anchor in found[target].ids, f"{address} links to {link}"


def test_a_pilot_shows_points_without_lines_and_says_what_is_missing(pilot):
    page = pilot["/candidates/marine-le-pen/"]

    assert "<polyline" not in page
    assert "the lines start with the second recorded day" in words(page)
    assert "No reason is kept for this day." in words(page)
    assert "Written by the AI models" not in words(page), "there is nothing to warn about"
    assert "See the odds in detail" in words(pilot["/"])
    assert "No poll is recorded yet" in words(pilot["/polls/"])
    assert "The series has not started." in words(pilot["/"])


def test_before_the_first_run_the_site_says_that_nothing_is_recorded(empty):
    for address in ("/", "/candidates/", "/scoreboard/"):
        assert "No day is recorded yet." in words(empty[address])
    assert "no Brier Score" in words(empty["/"])
    assert 'id="source-lacroix"' in empty["/method/"]
