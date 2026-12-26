# CrowdPulse

CrowdPulse tests the Wisdom of the Crowd against an AI Jury on the 2027 French Presidential Election.

Each day it will record, for every tracked candidate, the probability of winning according to:

- **The crowd**: implied probability from Polymarket.
- **The AI Jury**: Claude, Gemini and DeepSeek, each forecasting independently from the latest news, without seeing the market odds or each other's answers.

When the jury average and the crowd differ by 3 percentage points or more on any candidate, CrowdPulse sends one consolidated alert email.

## Hypothesis

A jury of independent frontier models, given only the news, can forecast the election at least as accurately as a prediction market. The election result settles it: both sides are scored with a multi-class Brier Score, where lower is better.

## Scoreboard

<!-- scoreboard:start -->

No day is recorded yet.

There is no Brier Score before the election: it needs the result, so scoring happens afterwards. Until then a gap shows only that the jury and the crowd disagree, not who is right.

<!-- scoreboard:end -->

## Status

Step 5 of 6, automation: the daily run and the scoreboard are written and tested offline, but have not run on GitHub or called the real models yet, so there are no forecasts yet. [Automation](SPEC.md#automation) lists the secrets to set first. See [SPEC.md](SPEC.md) for the rules, architecture, data schema and roadmap.

## Tests

Requires Python 3.11 or later and pip 25.1 or later.

```
pip install -e . --group dev
pytest          # offline: no network, no keys
pytest -m live  # optional: calls the real Polymarket and news endpoints
pytest -m paid  # optional: asks the real jurors; needs their API keys (.env.example) and costs money
```
