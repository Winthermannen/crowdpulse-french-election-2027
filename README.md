# CrowdPulse

CrowdPulse tests the Wisdom of the Crowd against an AI Jury on the 2027 French Presidential Election.

Each day it will record, for every tracked candidate, the probability of winning according to:

- **The crowd**: implied probability from Polymarket.
- **The AI Jury**: Claude, Gemini and DeepSeek, each forecasting independently from the latest news, without seeing the market odds or each other's answers.

When the jury average and the crowd differ by 3 percentage points or more on any candidate, CrowdPulse sends one consolidated alert email.

## Hypothesis

A jury of independent frontier models, given only the news, can forecast the election at least as accurately as a prediction market. The election result settles it: both sides are scored with a multi-class Brier Score, where lower is better.

## Scoreboard

_Placeholder. The live scoreboard arrives in Step 5._

## Status

Step 3 of 6, MCP server: it reads the Polymarket odds and election news from many public feeds, records snapshots and sends the divergence alert. The AI Jury does not exist yet, so there are no forecasts to record. See [SPEC.md](SPEC.md) for the rules, architecture, data schema and roadmap.

## Tests

Requires Python 3.11 or later and pip 25.1 or later.

```
pip install -e . --group dev
pytest          # offline, from recorded responses in tests/fixtures
pytest -m live  # optional: calls the real Polymarket and news endpoints
```
