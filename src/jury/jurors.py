"""The three jurors. SPEC.md, "AI jury", records where each API was verified."""

import json
import logging
import os
import urllib.error
import urllib.request
from http.client import HTTPException
from typing import Protocol

import anthropic

from jury import claude_code
from jury.errors import JurorError, refused

TIMEOUT = 600  # seconds; a juror thinks before it answers
USER_AGENT = "ai-jury/1.0"

logger = logging.getLogger(__name__)


class Juror(Protocol):
    name: str  # as in the ledger column `ai_<name>`

    def ask(self, prompt: str, schema: dict[str, object]) -> str:
        """Put the prompt to the model in a new conversation and return its answer as written.

        Raises `JurorError` if there is no complete answer.
        """


class Claude:
    name = "claude"
    model = "claude-opus-5-6"
    effort = "medium"
    url = "https://api.anthropic.com"
    # The most that the SDK allows without streaming is about 21,000. It includes thinking.
    max_tokens = 20_000

    def ask(self, prompt: str, schema: dict[str, object]) -> str:
        """Ask through the API if there is an API key, otherwise through a Claude subscription."""
        if os.environ.get("ANTHROPIC_API_KEY", "").strip():
            return self._ask_api(prompt, schema)
        if os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip():
            return claude_code.ask(
                prompt,
                schema,
                model=self.model,
                effort=self.effort,
                token=_key("CLAUDE_CODE_OAUTH_TOKEN"),
            )
        raise JurorError(
            "ANTHROPIC_API_KEY is not set, and neither is CLAUDE_CODE_OAUTH_TOKEN", temporary=False
        )

    def _ask_api(self, prompt: str, schema: dict[str, object]) -> str:
        client = anthropic.Anthropic(
            api_key=_key("ANTHROPIC_API_KEY"),
            base_url=self.url,  # otherwise ANTHROPIC_BASE_URL could send the key elsewhere
            timeout=TIMEOUT,
            max_retries=0,  # the runner retries, by the same rules for every juror
        )
        try:
            message = client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                messages=[{"role": "user", "content": prompt}],
                output_config={
                    "effort": self.effort,
                    "format": {"type": "json_schema", "schema": schema},
                },
            )
            if message.stop_reason != "end_turn":
                # The safety classifiers would decline the same request again.
                raise JurorError(
                    f"stopped with {message.stop_reason}",
                    temporary=message.stop_reason != "refusal",
                )
            logger.info("%s answered with %s", self.name, message.model)
            return "".join(block.text for block in message.content if block.type == "text")
        except anthropic.APIStatusError as error:
            raise refused(error.status_code, error.message) from error
        except anthropic.APIError as error:
            raise JurorError(f"no usable response: {error}") from error
        except (AttributeError, TypeError, ValueError) as error:  # the SDK does not check shapes
            raise JurorError(f"unexpected response: {error!r}") from error


class Gemini:
    name = "gemini"
    model = "gemini-4-carbon"
    url = "https://generativelanguage.googleapis.com/v1/interactions"

    def ask(self, prompt: str, schema: dict[str, object]) -> str:
        response = _post(
            self.url,
            {"x-goog-api-key": _key("GEMINI_API_KEY")},
            {
                "model": self.model,
                "input": prompt,
                "generation_config": {"thinking_level": "medium"},
                "response_format": {
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema,
                },
                "store": False,  # by default Google keeps the conversation
            },
        )
        try:
            if response["status"] != "completed":
                raise JurorError(f"stopped with {response['status']}: {response.get('errors')}")
            logger.info("%s answered with %s", self.name, response.get("model"))
            return "".join(
                content["text"]
                for step in response["steps"]
                if step["type"] == "model_output"
                for content in step["content"]
                if content["type"] == "text"
            )
        except (KeyError, TypeError) as error:
            raise JurorError(f"unexpected response shape: {error!r}") from error


class DeepSeek:
    name = "deepseek"
    model = "deepseek-flash"
    url = "https://api.deepseek.com/chat/completions"

    def ask(self, prompt: str, schema: dict[str, object]) -> str:
        # DeepSeek cannot enforce a schema. The prompt describes the form instead.
        response = _post(
            self.url,
            {"Authorization": f"Bearer {_key('DEEPSEEK_API_KEY')}"},
            {
                "model": self.model,
                "messages": [{"role": "user", "content": prompt}],
                "thinking": {"type": "enabled"},
                "reasoning_effort": "high",
                "response_format": {"type": "json_object"},
            },
        )
        try:
            [choice] = response["choices"]
            if choice["finish_reason"] != "stop":
                raise JurorError(f"stopped with {choice['finish_reason']}")
            logger.info(
                "%s answered with %s, %s",
                self.name,
                response.get("model"),
                response.get("system_fingerprint"),
            )
            return choice["message"]["content"] or ""
        except (KeyError, TypeError, ValueError) as error:
            raise JurorError(f"unexpected response shape: {error!r}") from error


JURORS: tuple[Juror, ...] = (Claude(), Gemini(), DeepSeek())


def _key(name: str) -> str:
    key = os.environ.get(name, "").strip()
    if not key:
        raise JurorError(f"{name} is not set", temporary=False)
    if not (key.isascii() and key.isprintable()):
        # The HTTP clients would refuse the header with an error that quotes the key.
        raise JurorError(
            f"{name} contains characters that cannot be part of a key", temporary=False
        )
    return key


def _post(url: str, headers: dict[str, str], body: dict[str, object]) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers=headers | {"Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            explanation = error.read().decode("utf-8", "replace")
        except (OSError, HTTPException):
            explanation = "(the explanation could not be read)"
        raise refused(error.code, explanation) from error
    except (OSError, HTTPException) as error:
        raise JurorError(f"no answer: {error}") from error
    except ValueError as error:
        raise JurorError(f"the response is not JSON: {error}") from error
