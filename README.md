# CrowdPulse: 2027 French Presidential Election

CrowdPulse tests the Wisdom of the Crowd against an AI Jury on the 2027 French Presidential Election.

Each day it will record, for every tracked candidate, the probability of winning according to:

- **The crowd**: implied probability from Polymarket.
- **The AI Jury**: Claude, Gemini and DeepSeek, each forecasting independently from the latest news, without seeing the market odds or each other's answers.

**[Dashboard](https://winthermannen.github.io/crowdpulse-french-election-2027/)**: every recorded day, the crowd and the jury over time, and the news sources, rebuilt by the daily run.

When the jury average and the crowd differ by 3 percentage points or more on any candidate, CrowdPulse sends one consolidated alert email.

## Hypothesis

A jury of independent frontier models, given only the news, can forecast the election at least as accurately as a prediction market. The election result settles it: both sides are scored with a multi-class Brier Score, where lower is better.

## Scoreboard

<!-- scoreboard:start -->

No day is recorded yet.

There is no Brier Score before the election: it needs the result, so scoring happens afterwards. Until then a gap shows only that the jury and the crowd disagree, not who is right.

<!-- scoreboard:end -->

## Status

Step 5 of 6, automation: a GitHub Actions workflow does the daily run, updates the scoreboard above and publishes the dashboard, once the secrets listed under [Automation](SPEC.md#automation) are set. Scoring, the last step, needs the election result. See [SPEC.md](SPEC.md) for the rules, architecture, data schema and roadmap.

## Tests

Requires Python 3.11 or later and pip 25.1 or later.

```
pip install -e . --group dev
pytest          # offline: no network, no keys
pytest -m live  # optional: calls the real Polymarket and news endpoints
pytest -m paid  # optional: asks the real jurors; needs their API keys (.env.example) and costs money
```
