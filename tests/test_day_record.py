"""The record of each day. SPEC.md, "Day records"."""

import json
from datetime import UTC, date, datetime

import pytest
from fake_providers import answer, briefing

from fetchers.attention import Attention, Flagged

from mcp_server.day_record import (
    DayRecord,
    HeadlineLink,
    JurorRecord,
    PromptUsed,
    RecordError,
    read_records,
    records_beside,
    series_start,
    write_record,
)


def record(day=date(2026, 12, 26), **changes):
    fields = {
        "date": day,
        "prompt": PromptUsed(version="2", sha256="ab" * 32),
        "evidence": briefing().evidence,
        "headlines": [
            HeadlineLink(
                source="lacroix",
                link="https://news.example/1",
                published=datetime(2026, 12, 25, 8, 30, tzinfo=UTC),
            )
        ],
        "failed_feeds": [],
        "jurors": {"claude": JurorRecord(model="claude-opus-5-6", answer=answer())},
    }
    return DayRecord(**(fields | changes))


def test_a_record_is_written_as_readable_json_and_read_back_whole(tmp_path):
    folder = tmp_path / "days"
    written = record()

    write_record(folder, written)

    text = (folder / "2026-12-26.json").read_text(encoding="utf-8")
    assert text.endswith("}\n")
    assert "Toluna Harris Interactive" in text, "readable: nothing is escaped"
    assert "\\u00" not in text
    assert json.loads(text)["prompt"] == {"version": "2", "sha256": "ab" * 32}
    assert read_records(folder) == {date(2026, 12, 26): written}


def test_a_record_is_never_replaced(tmp_path):
    write_record(tmp_path, record())
    before = (tmp_path / "2026-12-26.json").read_bytes()

    with pytest.raises(RecordError, match="never replaced"):
        write_record(tmp_path, record(prompt=PromptUsed(version="3", sha256="cd" * 32)))

    assert (tmp_path / "2026-12-26.json").read_bytes() == before


def test_a_folder_that_does_not_exist_yet_holds_no_record(tmp_path):
    assert read_records(tmp_path / "days") == {}
    assert series_start({}) is None


def test_the_records_are_read_by_date_and_the_series_starts_with_the_first(tmp_path):
    for day in (date(2027, 1, 2), date(2027, 1, 1), date(2027, 1, 5)):
        write_record(tmp_path, record(day))

    records = read_records(tmp_path)

    assert list(records) == [date(2027, 1, 1), date(2027, 1, 2), date(2027, 1, 5)]
    assert series_start(records) == date(2027, 1, 1)


@pytest.mark.parametrize(
    "damage",
    [
        lambda text: "not json",
        lambda text: text.replace('"date": "2026-12-26"', '"date": "2026-12-27"'),
        lambda text: text.replace('"version": "2"', '"version": 2'),
        lambda text: text.replace('"headlines"', '"headline_titles"'),
        lambda text: json.dumps({**json.loads(text), "extra": 1}),
    ],
)
def test_a_damaged_record_is_an_error_that_names_the_file(tmp_path, damage):
    write_record(tmp_path, record())
    path = tmp_path / "2026-12-26.json"
    path.write_text(damage(path.read_text(encoding="utf-8")), encoding="utf-8")

    with pytest.raises(RecordError, match="2026-12-26.json"):
        read_records(tmp_path)


def test_other_files_in_the_folder_are_ignored(tmp_path):
    (tmp_path / "notes.txt").write_text("hello", encoding="utf-8")

    assert read_records(tmp_path) == {}


def test_the_records_sit_beside_the_ledger(tmp_path):
    assert records_beside(tmp_path / "predictions.csv") == tmp_path / "days"


def test_a_headline_has_no_field_for_a_title_or_a_summary():
    assert set(HeadlineLink.model_fields) == {"source", "link", "published"}
    with pytest.raises(ValueError):
        HeadlineLink(source="x", link="y", published=datetime.now(UTC), title="No")


def test_attention_is_written_without_any_count_and_read_back(tmp_path):
    written = record(attention=Attention((Flagged("Bruno Retailleau", 20.0),), ("Gabriel Attal",)))

    write_record(tmp_path, written)

    assert json.loads((tmp_path / "2026-12-26.json").read_text("utf-8"))["attention"] == {
        "flagged": [{"name": "Bruno Retailleau", "times": 20.0}],
        "unread": ["Gabriel Attal"],
    }
    assert read_records(tmp_path) == {date(2026, 12, 26): written}


def test_a_record_of_a_day_before_attention_was_read_has_none_which_is_not_nobody(tmp_path):
    write_record(tmp_path, record())

    [read] = read_records(tmp_path).values()

    assert read.attention is None
    assert json.loads((tmp_path / "2026-12-26.json").read_text("utf-8"))["attention"] is None


def test_the_panel_is_kept_with_the_evidence(tmp_path):
    written = record()
    assert written.evidence.panel, "the recorded evidence has a panel"

    write_record(tmp_path, written)

    assert read_records(tmp_path)[date(2026, 12, 26)].evidence.panel == written.evidence.panel
