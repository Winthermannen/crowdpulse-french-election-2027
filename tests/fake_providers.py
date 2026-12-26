"""A fake network with the jurors' providers on it, for every test that runs the jury.

The answers copy the shapes in each provider's documentation; no real answer is recorded yet.
"""

import io
import json
import threading
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path

import httpx2

ROOT = Path(__file__).parent.parent
TRACKED = json.loads((ROOT / "data/candidates.json").read_text(encoding="utf-8"))["candidates"]
CLAUDE = "https://api.anthropic.com/v1/messages"
GEMINI = "https://generativelanguage.googleapis.com/v1/interactions"
DEEPSEEK = "https://api.deepseek.com/chat/completions"
KEYS = {
    "ANTHROPIC_API_KEY": "claude-key",
    "GEMINI_API_KEY": "gemini-key",
    "DEEPSEEK_API_KEY": "deepseek-key",
}


def answer(**changes):
    """An answer as a juror writes it: Le Pen 0.5, Bardella 0.3, Other 0.2, except `changes`."""
    names = {"le_pen": "Marine Le Pen", "bardella": "Jordan Bardella", "other": "Other"}
    chances = {"Marine Le Pen": 0.5, "Jordan Bardella": 0.3, "Other": 0.2}
    chances |= {names[key]: value for key, value in changes.items()}
    return {
        "forecasts": [
            {"candidate": name, "probability": chances.get(name, 0.0)} for name in TRACKED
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


def gemini_says(written, **changes):
    return {
        "id": "v1_ChdXS0l4YWZX",
        "object": "interaction",
        "model": "gemini-4-carbon",
        "status": "completed",
        "created": "2026-12-26T18:00:00Z",
        "updated": "2026-12-26T18:00:30Z",
        "steps": [
            {"type": "thought", "signature": "EqQB"},
            {"type": "model_output", "content": [{"type": "text", "text": text_of(written)}]},
        ],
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
            GEMINI: gemini_says(answer()),
            DEEPSEEK: deepseek_says(answer()),
        }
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
            reply = self.answers[url]
            if isinstance(reply, list):
                reply = reply.pop(0) if len(reply) > 1 else reply[0]
        if isinstance(reply, Exception):
            raise reply
        status, content = reply if isinstance(reply, tuple) else (200, reply)
        return status, content if isinstance(content, bytes) else json.dumps(content).encode()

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
