"""The fallback: French Wikipedia's list of polls. SPEC.md, "Evidence source", explains the rules.

Only the normal page is read. Wikipedia's `robots.txt` closes the `/w/` API path to programs.
"""

import re
import unicodedata
from collections.abc import Callable
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from http.client import HTTPException

from fetchers.evidence import Evidence, EvidenceError, Poll, Score, could_anchor
from fetchers.http import get_bytes

PAGE_URL = (
    "https://fr.wikipedia.org/wiki/"
    "Liste_de_sondages_sur_l'%C3%A9lection_pr%C3%A9sidentielle_fran%C3%A7aise_de_2027"
)
SOURCE = "the list of polls on French Wikipedia (CC BY-SA)"
MAX_TOTAL = 101
FIXED_COLUMNS = 3  # pollster, fieldwork dates and sample come before the candidates
MONTHS = {
    "janv": 1, "fevr": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6,
    "juil": 7, "aout": 8, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}  # fmt: skip


def read_wikipedia(now: datetime, get: Callable[[str], bytes] = get_bytes) -> Evidence:
    """Return the latest first-round poll on the page, and nothing else: no run-offs, candidacies
    or calendar. Its date is when the fieldwork ended, because the page gives no publication date.

    Raises `EvidenceError` if the page cannot be read, or if what it says could show a juror
    betting odds.
    """
    try:
        page = get(PAGE_URL).decode("utf-8")
    except (OSError, HTTPException, ValueError) as error:
        raise EvidenceError(f"the Wikipedia page cannot be read: {error!r}") from error
    problems = []
    for year in (now.year, now.year - 1):
        try:
            poll = _latest_poll(page, year, now.date())
        except EvidenceError as error:
            problems.append(f"{year}: {error}")
            continue
        evidence = Evidence(SOURCE, PAGE_URL, poll, (), (), (), None)
        if could_anchor(evidence):
            raise EvidenceError("the poll's wording could show a juror betting odds or a forecast")
        return evidence
    raise EvidenceError(f"no poll on the Wikipedia page: {'; '.join(problems)}")


def _latest_poll(page: str, year: int, today: date) -> Poll:
    marker = page.find(f'id="Année_{year}"')
    start = page.find("<table", marker) if marker >= 0 else -1
    if start < 0:
        raise EvidenceError("no table for that year")
    rows = _grid(page[start : page.index("</table>", start)])
    if len(rows) < 3:
        raise EvidenceError("the table has no poll")
    names = [_name(cell.text) for cell in rows[0][FIXED_COLUMNS:]]
    pollster, sponsor = _pollster(rows[2][0].text)
    scores = []
    for name, cell in zip(names, rows[2][FIXED_COLUMNS:], strict=False):
        if name and (match := re.fullmatch(r"(\d+)(?:,(\d+))?", cell.text.strip())):
            scores.append(Score(name, float(f"{match[1]}.{match[2] or 0}")))
    total = sum(score.percent for score in scores)
    if len(scores) < 3 or not 0 < total <= MAX_TOTAL:
        raise EvidenceError(f"the first poll's scores are not usable ({len(scores)}, {total:g})")
    fieldwork = " ".join(rows[2][1].text.split())
    published = _end_of(fieldwork, year)
    if published > today + timedelta(days=1):
        raise EvidenceError(f"the first poll is dated {published}, in the future")
    return Poll(
        pollster=pollster,
        sponsor=sponsor,
        published=published,
        fieldwork=f"{fieldwork} {year}",
        sample=" ".join(rows[2][2].text.split()),
        scores=tuple(sorted(scores, key=lambda score: score.percent, reverse=True)),
        link=rows[2][0].link or PAGE_URL,
    )


def _name(header: str) -> str:
    """Return a column's surname: 'Glucksmann [ c ] ( PP )' is Glucksmann."""
    name = re.split(r"\s*[\[(]", " ".join(header.split()), maxsplit=1)[0]
    return "" if name.casefold() == "autres" else name


def _pollster(text: str) -> tuple[str, str]:
    """Split "Harris" and "pour M6, RTL et L'Express", which are on two lines."""
    pollster, _, sponsor = (" ".join(line.split()) for line in text.partition("\n"))
    return pollster, sponsor.removeprefix("pour ")


def _end_of(fieldwork: str, year: int) -> date:
    """Return the last day of '15-17 décembre' or '28 nov.-1er déc.'."""
    ends = re.findall(r"(\d{1,2})(?:er)?\s*([^\W\d_]+)", fieldwork)
    if not ends:
        raise EvidenceError(f"no date in {fieldwork!r}")
    day, month = ends[-1]
    letters = unicodedata.normalize("NFKD", month).encode("ascii", "ignore").decode().lower()
    number = next((n for prefix, n in MONTHS.items() if letters.startswith(prefix)), None)
    if number is None:
        raise EvidenceError(f"no month in {fieldwork!r}")
    try:
        return date(year, number, int(day))
    except ValueError as error:
        raise EvidenceError(f"no date in {fieldwork!r}") from error


class _Cell:
    def __init__(self, rowspan: int, colspan: int) -> None:
        self.rowspan, self.colspan = rowspan, colspan
        self.parts: list[str] = []
        self.link = ""

    @property
    def text(self) -> str:
        return "".join(self.parts)


class _Table(HTMLParser):
    """Collects a table's rows of cells. A line break inside a cell becomes a newline."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[_Cell]] = []
        self.cell: _Cell | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        fields = dict(attrs)
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th") and self.rows:
            self.cell = _Cell(_span(fields, "rowspan"), _span(fields, "colspan"))
            self.rows[-1].append(self.cell)
        elif self.cell is not None:
            if tag == "br":
                self.cell.parts.append("\n")
            elif tag == "a" and not self.cell.link and "external" in (fields.get("class") or ""):
                self.cell.link = fields.get("href") or ""

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th"):
            self.cell = None

    def handle_data(self, data: str) -> None:
        if self.cell is not None:
            self.cell.parts.append(data)


def _span(fields: dict[str, str | None], name: str) -> int:
    value = fields.get(name) or "1"
    return int(value) if value.isdigit() else 1


def _grid(table: str) -> list[list[_Cell]]:
    """Return the rows with every cell that a row span covers repeated in the rows below."""
    parser = _Table()
    parser.feed(table)
    carried: dict[int, tuple[_Cell, int]] = {}  # column -> the cell and the rows it still covers
    grid = []
    for row in parser.rows:
        cells, column, pending = [], 0, iter(row)
        while True:
            if column in carried:
                cell, left = carried[column]
                carried[column] = (cell, left - 1)
                if left - 1 <= 0:
                    del carried[column]
            else:
                cell = next(pending, None)
                if cell is None:
                    break
                if cell.rowspan > 1:
                    carried[column] = (cell, cell.rowspan - 1)
            cells.append(cell)
            column += 1
        grid.append(cells)
    return grid
