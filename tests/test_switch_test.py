"""The switch test: it runs offline here, with fake jurors or a fake network. Nobody is paid."""

import hashlib
import io
import json
import re
import subprocess
import sys
import threading
from collections import Counter
from datetime import UTC, datetime

import pytest
from fake_providers import (
    CLAUDE,
    DEEPSEEK,
    ROOT,
    TRACKED,
    FakeProviders,
    answer,
    briefing,
    claude_says,
    deepseek_says,
)

from fetchers.news import FEEDS, Headline
from fetchers.polymarket import EVENT_URL
from fetchers.repere import DATASET_URL
from fetchers.wikipedia_polls import PAGE_URL
from jury.errors import JurorError
from jury.reply import Reply
from switch_test import MAX_SHIFT, TARGET, VARIANTS, Column, ask_all, main, report, variants

NOW = datetime(2026, 12, 26, 18, tzinfo=UTC)
RETAILLEAU = TRACKED.index(TARGET)


@pytest.fixture(autouse=True)
def network(monkeypatch):
    fake = FakeProviders()
    fake.install(monkeypatch)
    for feed in FEEDS:
        fake.answers[feed.url] = (ROOT / f"tests/fixtures/news/{feed.name}.xml").read_bytes()
    return fake


def run(*args, jurors=None):
    out = io.StringIO()
    kwargs = {} if jurors is None else {"jurors": jurors}
    main(list(args), clock=lambda: NOW, out=out, **kwargs)
    return out.getvalue()


def variant_of(prompt):
    if "Use the poll, the facts and the headlines below" in prompt:
        return "old"
    return "spike" if f"{TARGET}: 20 times a usual week" in prompt else "new"


class FakeJuror:
    """A juror whose forecast for the target is 3 points, a little noisy, and moves by `reaction`
    points when the prompt says that the target is being looked up far more than usual.

    `fail` says how many answers to each prompt fail. Answers come in any order, because the
    command asks in parallel, so each prompt counts its own.
    """

    def __init__(self, name, reaction=0.0, fail=None):
        self.name, self.reaction, self.fail = name, reaction, fail or {}
        self.counts = Counter()
        self.lock = threading.Lock()
        self.prompts = []

    def ask(self, prompt, schema):
        variant = variant_of(prompt)
        with self.lock:
            number = self.counts[variant]
            self.counts[variant] += 1
            self.prompts.append(prompt)
        if number < self.fail.get(variant, 0):
            raise JurorError("overloaded")
        moved = self.reaction if variant == "spike" else 0.0
        chance = (3 + moved + (0.3 if number % 2 else -0.3)) / 100
        written = answer()
        for forecast in written["forecasts"]:
            if forecast["candidate"] == TARGET:
                forecast["probability"] = chance
            elif forecast["candidate"] == "Other":
                forecast["probability"] = 0.2 - chance
        return Reply(json.dumps(written), f"{self.name}-model")


# --- The three prompts ---


def test_the_three_prompts_are_the_old_one_the_new_one_and_the_new_one_with_a_planted_spike():
    prompts = variants(TRACKED, briefing(), TARGET, 20.0)

    assert list(prompts) == list(VARIANTS) == ["old", "new", "spike"]
    assert "Use the poll, the facts and the headlines below" in prompts["old"]
    assert "Public attention" not in prompts["old"]
    assert "weigh it in this order" in prompts["new"] and "- Nobody this week" in prompts["new"]
    assert "- Nobody this week" not in prompts["spike"]
    assert f"- {TARGET}: 20 times a usual week" in prompts["spike"]


def test_the_spiked_prompt_differs_from_the_new_one_in_the_spike_and_nothing_else():
    prompts = variants(TRACKED, briefing(), TARGET, 20.0)

    planted = prompts["spike"].replace(f"- {TARGET}: 20 times a usual week", "- Nobody this week")

    assert planted == prompts["new"]


def test_the_old_and_the_new_prompt_read_the_same_headlines_and_the_same_polls():
    news = [
        Headline("Présidentielle : un titre", "Un résumé.", "lacroix", "https://n.example/1", NOW),
        Headline("Sondage : un autre titre", "", "elabe", "https://n.example/2", NOW),
    ]
    prompts = variants(TRACKED, briefing(news), TARGET, 20.0)

    for prompt in prompts.values():
        assert all(h.title in prompt and h.link in prompt for h in news)
    assert prompts["old"].count("Run-off polls, each with") == 1
    assert "The latest poll of each pollster" in prompts["new"]
    assert "The latest poll of each pollster" not in prompts["old"]


def test_a_spike_for_someone_who_is_not_a_candidate_is_refused():
    with pytest.raises(SystemExit, match="not a named candidate"):
        run("--target", "Nobody Atall")
    with pytest.raises(SystemExit, match="not a named candidate"):
        run("--target", "Other")


# --- Nobody is asked unless --ask is given ---


def test_without_ask_nobody_is_asked_and_the_prompts_are_sized(network):
    shown = run()

    assert "Nobody was asked" in shown
    assert "prompt version 2:" in shown and "prompt version 3:" in shown
    assert not network.sent_to(CLAUDE) and not network.sent_to(DEEPSEEK)


def test_the_prompts_can_be_shown_without_asking_anyone(network):
    shown = run("--show-prompts")

    assert shown.count("Forecast who will win the 2027 French Presidential Election.") == 3
    assert not network.sent_to(CLAUDE)


def test_with_ask_every_juror_is_asked_each_prompt_ten_times(network):
    shown = run("--ask")

    for url in (CLAUDE, DEEPSEEK):
        sent = [body["messages"][0]["content"] for body in network.sent_to(url)]
        assert len(sent) == 30
        assert sum("Use the poll, the facts and the headlines below" in p for p in sent) == 10
        assert sum("- Nobody this week" in p for p in sent) == 10
        assert sum(f"- {TARGET}: 20 times a usual week" in p for p in sent) == 10
    assert "### claude: valid answers: old 10, new 10, spike 10" in shown
    assert "### deepseek: valid answers: old 10, new 10, spike 10" in shown


def test_the_answers_option_sets_how_many_each_prompt_gets(network):
    run("--ask", "--answers", "3")

    assert len(network.sent_to(CLAUDE)) == len(network.sent_to(DEEPSEEK)) == 9


def test_a_spread_needs_two_answers():
    with pytest.raises(SystemExit, match="at least 2"):
        run("--ask", "--answers", "1")


def test_the_market_and_the_other_jurors_words_never_reach_a_prompt(network):
    network.answers[CLAUDE] = claude_says(answer("The verdict on appeal decides it."))

    run("--ask")

    for url in (CLAUDE, DEEPSEEK):
        text = json.dumps(network.sent_to(url), ensure_ascii=False)
        assert not re.search("polymarket|kalshi|crowd|verdict on appeal", text, re.IGNORECASE)
    assert EVENT_URL not in [request[0] for request in network.requests]


# --- It writes nothing ---


def tree(folder):
    return {
        str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def test_it_writes_nothing_under_data_or_anywhere_else(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    before = tree(ROOT / "data")
    jurors = [FakeJuror("claude", reaction=0.2), FakeJuror("deepseek")]

    run("--ask", jurors=jurors)
    run("--ask", "--show-prompts")

    assert tree(ROOT / "data") == before
    assert list(tmp_path.iterdir()) == []


def test_it_cannot_reach_the_market_or_the_ledger():
    program = (
        "import sys, switch_test\n"
        "print([name for name in sys.modules"
        " if name.startswith(('fetchers.polymarket', 'mcp_server'))])"
    )
    loaded = subprocess.run(
        [sys.executable, "-c", program],
        env={"PYTHONPATH": ":".join([str(ROOT / "src"), *sys.path])},
        capture_output=True,
        text=True,
        check=True,
    )

    assert loaded.stdout == "[]\n"


def test_evidence_that_cannot_be_built_is_an_explained_stop_before_anyone_is_asked(network):
    network.answers[DATASET_URL] = OSError("down")
    network.answers[PAGE_URL] = OSError("down")

    with pytest.raises(SystemExit, match="No test, because the evidence cannot be built"):
        run("--ask")

    assert not network.sent_to(CLAUDE)


# --- What it reports ---


def test_the_table_gives_each_prompts_mean_and_the_moves_in_standard_errors():
    jurors = [FakeJuror("claude", reaction=0.2), FakeJuror("deepseek", reaction=2.0)]

    shown = run("--ask", jurors=jurors)

    row = next(line for line in shown.splitlines() if line.startswith(f"| {TARGET} |"))
    cells = [cell.strip() for cell in row.strip("|").split("|")]
    assert cells[1:4] == ["3.0 ± 0.3", "3.0 ± 0.3", "3.2 ± 0.3"]
    assert cells[4] == "+0.0 (0.0)"
    assert cells[5].startswith("+0.2 (")
    assert "- claude: a spike of 20 times moved Bruno Retailleau by +0.2 points" in shown
    assert "(the limit is 1). PASS" in shown
    assert "- deepseek: a spike of 20 times moved Bruno Retailleau by +2.0 points" in shown
    assert "(the limit is 1). FAIL" in shown
    assert MAX_SHIFT == 1.0


def test_a_spike_that_moves_the_target_the_other_way_fails_too():
    shown = run("--ask", jurors=[FakeJuror("claude", reaction=-1.5), FakeJuror("deepseek")])

    assert "moved Bruno Retailleau by -1.5 points" in shown
    assert "(the limit is 1). FAIL" in shown


def test_answers_that_fail_are_counted_and_not_asked_again():
    claude = FakeJuror("claude", fail={"old": 1, "spike": 1})
    deepseek = FakeJuror("deepseek")

    shown = run("--ask", jurors=[claude, deepseek])

    assert len(claude.prompts) == 30, "no retry"
    assert "### claude: valid answers: old 9, new 10, spike 9" in shown
    assert "2 answers were not valid and were not asked again" in shown
    assert "- old: overloaded" in shown and "- spike: overloaded" in shown


def test_a_prompt_that_got_no_valid_answer_is_not_measured_and_fails():
    failing = FakeJuror("claude", fail={"new": 10})

    shown = run("--ask", jurors=[failing, FakeJuror("deepseek")])

    assert "- claude: not measured, because a prompt got no valid answer. FAIL" in shown
    assert "no answer" in shown


def test_an_answer_that_is_not_json_is_invalid_and_counted():
    class Rambler(FakeJuror):
        def ask(self, prompt, schema):
            with self.lock:
                rambles = variant_of(prompt) == "old" and not self.counts["rambled"]
                self.counts["rambled"] += rambles
            return Reply("I think Le Pen.", "x") if rambles else super().ask(prompt, schema)

    shown = run("--ask", jurors=[Rambler("claude"), FakeJuror("deepseek")])

    assert "valid answers: old 9, new 10, spike 10" in shown


def test_the_statistics_are_computed_from_the_answers():
    def column(*chances):
        return Column({"A B": [c * 100 for c in chances], "Other": [0.0] * len(chances)}, [])

    old, new, spike = column(0.40, 0.42, 0.44), column(0.50, 0.52, 0.54), column(0.50, 0.52, 0.54)
    results = {"claude": {"old": old, "new": new, "spike": spike}}

    shown = report(results, ["A B", "Other"], "A B", 20.0)

    # Means 42 and 52, a spread of 2 each, so a standard error of 2/sqrt(3) each: 10/1.633 = 6.1.
    assert "| A B | 42.0 ± 2.0 | 52.0 ± 2.0 | 52.0 ± 2.0 | +10.0 (6.1) | +0.0 (0.0) |" in shown
    assert "| Other | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.0 ± 0.0 | +0.0 | +0.0 |" in shown


def test_ask_all_returns_each_jurors_columns_by_prompt():
    prompts = {"old": "o", "new": "n", "spike": "s"}
    juror = FakeJuror("claude")

    results = ask_all([juror], prompts, TRACKED, 4)

    assert list(results) == ["claude"]
    answered = {variant: column.answers for variant, column in results["claude"].items()}
    assert answered == dict.fromkeys(VARIANTS, 4)
    assert sorted(juror.prompts) == ["n"] * 4 + ["o"] * 4 + ["s"] * 4
