"""The poll and the facts on the dashboard. SPEC.md, "Dashboard", says what it shows of them."""

from datetime import date as Date
from html import escape

from fetchers.evidence import Duel, Evidence, Poll
from mcp_server.day_record import DayRecord, series_start

NOTICE = "https://www.commission-des-sondages.fr/"
MARGINS = (
    "Every poll has margins of error. The questions asked and the margins are in the pollster’s "
    "notice, filed with the Commission des sondages"
)


def long_date(day: Date) -> str:
    return f"{day.day} {day:%B %Y}"


def series_note(records: dict[Date, DayRecord], earlier: int) -> str:
    """Say where the series starts: the first day on which the jurors also read a poll.

    `earlier` is how many recorded days come before it.
    """
    start = series_start(records)
    if start is None:
        return (
            '<p class="series">The series has not started. The days recorded so far are a pilot, '
            "when the jurors read only the news. The series starts with the next daily run, "
            "which also gives them the latest poll and the basic facts of the election.</p>"
        )
    pilot = " Earlier days are a pilot with the news alone, and do not count." if earlier else ""
    return (
        f'<p class="series">The series started on {long_date(start)}, the first day on which the '
        f"jurors also read the latest poll and the basic facts of the election.{pilot}</p>"
    )


def is_pilot(day: Date, records: dict[Date, DayRecord]) -> bool:
    start = series_start(records)
    return start is None or day < start


def what_they_read(record: DayRecord | None, headlines: str) -> str:
    """The rule's sentence: what both jurors read that day."""
    if record is None:
        return headlines
    if record.attention is None:  # made under prompt version 2, which had one poll and no mood
        return f"{headlines}, the latest poll and the basic facts of the election"
    return (
        f"{headlines}, the latest poll of each pollster, the basic facts of the election and "
        "whose Wikipedia page people read far more than usual, a hint and never a count"
    )


def poll_section(records: dict[Date, DayRecord]) -> str:
    """The poll that the jurors read on the latest recorded day."""
    if not records:
        return ""
    record = records[max(records)]
    poll, evidence = record.evidence.poll, record.evidence
    rows = "".join(
        f'<tr><th scope="row">{escape(score.name)}</th><td>{score.percent:g}%</td></tr>'
        for score in poll.scores
    )
    duels = "".join(_duel(duel, record.date) for duel in evidence.duels)
    return (
        '<section id="poll"><h2>The poll the jurors read</h2>'
        f'<p class="intro">On {long_date(record.date)} both jurors read this poll together with '
        f"the news. It is one poll, not an average, and {_age(poll, record.date)}."
        f"{_panel(record)}</p>"
        f'<p class="poll-facts">{_who(poll)}</p>'
        f'<table class="figures"><thead><tr><th scope="col">Candidate</th>'
        f'<th scope="col">First round</th></tr></thead><tbody>{rows}</tbody></table>'
        f"{_duels(duels)}"
        f'<p class="note">{_where(record)}</p>'
        f'<p class="note">{escape(MARGINS)} (<a href="{NOTICE}">commission-des-sondages.fr</a>). '
        "A poll is a snapshot, not a forecast.</p></section>"
    )


def _duels(duels: str) -> str:
    if not duels:
        return ""
    return f'<h3>Run-off polls</h3><ul class="duels">{duels}</ul>'


def _duel(duel: Duel, seen: Date) -> str:
    age = (seen - duel.published).days
    return (
        f"<li>{escape(duel.a.name)} <strong>{duel.a.percent:g}%</strong> against "
        f"{escape(duel.b.name)} <strong>{duel.b.percent:g}%</strong> "
        f"({escape(duel.pollster)}, dated {long_date(duel.published)}, {age} days earlier)</li>"
    )


def _who(poll: Poll) -> str:
    sponsor = f" for {escape(poll.sponsor)}" if poll.sponsor else ""
    fieldwork = f"fieldwork {escape(poll.fieldwork)}" if poll.fieldwork else ""
    sample = escape(poll.sample)
    detail = ", ".join(part for part in (fieldwork, sample) if part)
    notice = f' (<a href="{escape(poll.link)}">notice</a>)' if poll.link else ""
    return (
        f"<strong>{escape(poll.pollster)}</strong>{sponsor}"
        f"{f', {detail}' if detail else ''}, dated {long_date(poll.published)}{notice}."
    )


def _age(poll: Poll, seen: Date) -> str:
    days = (seen - poll.published).days
    return "it is dated that day" if days <= 0 else f"it was {days} days old"


def _panel(record: DayRecord) -> str:
    """From prompt version 3 the jurors also read each pollster's latest poll."""
    if record.attention is None:
        return ""
    return (
        " They also read the latest poll of each pollster, which this page does not list, "
        "and weighed all of it in a fixed order."
    )


def _where(record: DayRecord) -> str:
    evidence = record.evidence
    checked = f" Candidacies checked on {long_date(evidence.checked)}." if evidence.checked else ""
    rest = (
        "; nothing else is added to the news."
        if record.attention is None
        else ", the latest poll of each pollster and whose Wikipedia page people read far "
        "more than usual, with the news."
    )
    return (
        f'Source: <a href="{escape(evidence.link)}">{escape(evidence.source)}</a>.{checked} '
        f"The jurors read {_read(evidence)}{rest}"
    )


def _read(evidence: Evidence) -> str:
    parts = ["the poll"]
    if evidence.candidacies:
        parts.append("who is running")
    if evidence.events:
        parts.append("the calendar of the election")
    return ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]


def day_notes(record: DayRecord | None, pilot: bool, repository: str) -> str:
    """What the jurors read besides the news that day, and the prompt and models that were used."""
    if record is None:
        text = (
            "Pilot day: the jurors read only the news, so no poll and no day record."
            if pilot
            else "No day record was kept for this day."
        )
        return f'<p class="note">{text}</p>'
    poll = record.evidence.poll
    sponsor = f" for {escape(poll.sponsor)}" if poll.sponsor else ""
    models = ", ".join(
        f"{escape(name)} {escape(juror.model)}{f' ({escape(juror.build)})' if juror.build else ''}"
        for name, juror in record.jurors.items()
    )
    failed = "".join(f"<li>{escape(f.feed)}: {escape(f.error)}</li>" for f in record.failed_feeds)
    return (
        f'<p class="note">Poll: {escape(poll.pollster)}{sponsor}, dated '
        f"{long_date(poll.published)} ({(record.date - poll.published).days} days before). "
        f"Prompt version {escape(record.prompt.version)}. Models: {models}. "
        f'<a href="{repository}/blob/main/data/days/{record.date}.json">'
        "The whole day record</a> lists the "
        f"{len(record.headlines)} headline links and each juror’s full answer.</p>"
        + (
            f'<p class="note">Feeds that failed that day:</p><ul class="failed">{failed}</ul>'
            if failed
            else ""
        )
    )
