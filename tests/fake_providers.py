"""A fake network with the jurors' providers on it, for every test that runs the jury.

The answers copy the shapes in each provider's documentation; no real answer is recorded yet.
"""

import io
import json
import threading
import urllib.error
import urllib.request
from datetime import UTC, date, datetime, timedelta
from urllib.parse import unquote
from email.message import Message
from pathlib import Path

import httpx2

from fetchers.attention import Attention
from fetchers.polls import fetch_evidence
from fetchers.repere import DATASET_URL, ROWS_URL
from fetchers.wikipedia_polls import PAGE_URL
from jury.briefing import Briefing

ROOT = Path(__file__).parent.parent
TRACKED = json.loads((ROOT / "data/candidates.json").read_text(encoding="utf-8"))["candidates"]
CLAUDE = "https://api.anthropic.com/v1/messages"
DEEPSEEK = "https://api.deepseek.com/chat/completions"
KEYS = {
    "ANTHROPIC_API_KEY": "claude-key",
    "DEEPSEEK_API_KEY": "deepseek-key",
}


EVIDENCE_FILES = {
    "intentions-vote-vague-reference.csv": "reference_wave.json",
    "duels-second-tour.csv": "runoffs.json",
    "candidatures-presidentielle-2027.csv": "candidacies.json",
    "calendrier-presidentielle-2027.csv": "calendar.json",
    "sondages-presidentielle-2027.csv": "polls.json",
}


def recorded_evidence():
    """Every address that the poll and the facts are read from, with what the service answered.

    The dataset's listing is trimmed to the files that are read. The rest are as recorded on
    2026-12-31, from the real tabular API and the real Wikipedia page.
    """
    folder = ROOT / "tests/fixtures/evidence"
    dataset = json.loads((folder / "dataset.json").read_text(encoding="utf-8"))
    served = {DATASET_URL: dataset, PAGE_URL: (folder / "wikipedia.html").read_bytes()}
    for resource in dataset["resources"]:
        if resource["title"] in EVIDENCE_FILES:
            page = json.loads((folder / EVIDENCE_FILES[resource["title"]]).read_text("utf-8"))
            served[ROWS_URL.format(id=resource["id"])] = page
    return served


PAGEVIEWS = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/fr.wikipedia/"


def daily_views(url, per_day=100):
    """What Wikimedia answers for the days in the address: the same views every day."""
    start, end = (datetime.strptime(part, "%Y%m%d").date() for part in url.split("/")[-2:])
    days = (end - start).days + 1
    return {
        "items": [
            {"timestamp": f"{start + timedelta(days=n):%Y%m%d}00", "views": per_day}
            for n in range(days)
        ]
    }


def briefing(headlines=(), today=date(2026, 12, 26), attention=Attention()):
    """What the jurors may read: the date, these headlines, the recorded poll and facts, and who
    is looked up (nobody unless told)."""
    served = recorded_evidence()

    def get(url):
        content = served[url]
        return content if isinstance(content, bytes) else json.dumps(content).encode()

    evidence = fetch_evidence(datetime(2026, 12, 26, 18, tzinfo=UTC), get)
    return Briefing(today, list(headlines), evidence, attention)


def answer(reasons="Polls and party news point this way.", **changes):
    """An answer as a juror writes it: Le Pen 0.5, Bardella 0.3, Other 0.2, except `changes`.

    `reasons` is one text for every candidate, or a dict of the texts that differ, by name.
    """
    names = {
        "le_pen": "Marine Le Pen",
        "bardella": "Jordan Bardella",
        "philippe": "Édouard Philippe",
        "attal": "Gabriel Attal",
        "other": "Other",
    }
    chances = {"Marine Le Pen": 0.5, "Jordan Bardella": 0.3, "Other": 0.2}
    chances |= {names[key]: value for key, value in changes.items()}
    given = reasons if isinstance(reasons, dict) else dict.fromkeys(TRACKED, reasons)
    return {
        "forecasts": [
            {
                "candidate": name,
                "probability": chances.get(name, 0.0),
                "reason": given.get(name, "Nothing in the news moves this."),
            }
            for name in TRACKED
        ]
    }


def text_of(content):
    return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)


def claude_says(written, **changes):
    return {
        "id": "msg_01XFDUDYJgAACzvnptvVoYEL",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "EqQB"},
            {"type": "text", "text": text_of(written)},
        ],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "stop_details": None,
        "usage": {"input_tokens": 1200, "output_tokens": 300},
    } | changes


def deepseek_says(written, **changes):
    choice = {
        "index": 0,
        "finish_reason": "stop",
        "logprobs": None,
        "message": {
            "role": "assistant",
            "content": None if written is None else text_of(written),
            "reasoning_content": "Let me think.",
        },
    }
    return {
        "id": "930c60df-bf64-41c9-a88e-3ec75f81e00e",
        "object": "chat.completion",
        "created": 1798308000,
        "model": "deepseek-flash",
        "system_fingerprint": "fp_1214",
        "choices": [choice | changes],
    }


def failure(status, message="overloaded"):
    return status, {"error": {"code": "error", "message": message}}


class FakeProviders:
    """Stands in for the network: answers by URL and keeps every request.

    A list of answers is given out one request at a time, and its last one is repeated.
    """

    def __init__(self):
        self.answers = {
            CLAUDE: claude_says(answer()),
            DEEPSEEK: deepseek_says(answer()),
        } | recorded_evidence()
        # Page views, for an address that is not in `answers`: by article, and for anyone else
        # `all_pageviews`, a usual week. A value is what the service answers, or a function of the
        # address, or an exception to raise.
        self.pageviews = {}
        self.all_pageviews = daily_views
        self.requests = []
        self.lock = threading.Lock()

    def install(self, monkeypatch):
        """Replace the network, so that no request can leave the test, and set the keys."""
        monkeypatch.setattr(urllib.request, "urlopen", self.urlopen)
        monkeypatch.setattr(
            httpx2.HTTPTransport,
            "handle_request",
            lambda transport, request: self.handle_request(transport, request),
        )
        # The key and the prompt must go to Anthropic, whatever a developer's shell says.
        monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.example")
        for name in ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_CUSTOM_HEADERS", "CLAUDE_CODE_OAUTH_TOKEN"):
            monkeypatch.delenv(name, raising=False)
        for name, key in KEYS.items():
            monkeypatch.setenv(name, key)

    def _reply(self, url, headers, body):
        with self.lock:
            self.requests.append((url, {k.lower(): v for k, v in headers.items()}, body))
            reply = self._answer(url)
            if isinstance(reply, list):
                reply = reply.pop(0) if len(reply) > 1 else reply[0]
        if isinstance(reply, Exception):
            raise reply
        status, content = reply if isinstance(reply, tuple) else (200, reply)
        return status, content if isinstance(content, bytes) else json.dumps(content).encode()

    def _answer(self, url):
        if url not in self.answers and url.startswith(PAGEVIEWS):
            article = unquote(url.removeprefix(PAGEVIEWS).split("/")[-4])
            served = self.pageviews.get(article, self.all_pageviews)
            return served(url) if callable(served) else served
        return self.answers[url]

    def urlopen(self, request, timeout):
        status, body = self._reply(request.full_url, dict(request.header_items()), request.data)
        if status != 200:
            raise urllib.error.HTTPError(
                request.full_url, status, "Error", Message(), io.BytesIO(body)
            )
        return io.BytesIO(body)

    def handle_request(self, transport, request):
        """Replaces the transport under the Anthropic SDK."""
        status, body = self._reply(str(request.url), dict(request.headers), request.read())
        return httpx2.Response(status, headers={"content-type": "application/json"}, content=body)

    def sent_to(self, url):
        return [json.loads(body) for to, _, body in self.requests if to == url]

    def headers_to(self, url):
        return next(headers for to, headers, _ in self.requests if to == url)
