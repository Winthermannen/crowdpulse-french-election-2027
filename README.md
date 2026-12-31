# CrowdPulse: 2027 French Presidential Election

CrowdPulse tests the Wisdom of the Crowd against an AI Jury on the 2027 French Presidential Election.

Each day it will record, for every tracked candidate, the probability of winning according to:

- **The crowd**: implied probability from Polymarket.
- **The AI Jury**: Claude and DeepSeek, each forecasting independently from the latest news, without seeing the market odds or each other's answers.

**[Dashboard](https://winthermannen.github.io/crowdpulse-french-election-2027/)**: the crowd, Claude and DeepSeek in the same charts, the jurors' reasons for their odds, every recorded day and the news sources, rebuilt by the daily run.

When the jury average and the crowd differ by 3 percentage points or more on any candidate, CrowdPulse sends one consolidated alert email.

## Hypothesis

A jury of independent frontier models, given only the news, can forecast the election at least as accurately as a prediction market. The election result settles it: both sides are scored with a multi-class Brier Score, where lower is better.

## Scoreboard

<!-- scoreboard:start -->

1 day recorded, on 2026-12-31. There is no Brier Score before the election: it needs the result, so scoring happens afterwards. Until then a gap shows only that the jury and the crowd disagree, not who is right.

### Chance of winning, 2026-12-31

The gap is the AI jury's average minus the crowd, in percentage points.

| Candidate | Crowd | AI jury | Gap | Claude | DeepSeek |
| --- | ---: | ---: | ---: | ---: | ---: |
| Marine Le Pen | 47.66% | 33.00% | -14.66 | 47.00% | 19.00% |
| David Lisnard | 29.23% | 1.25% | -27.98 | 0.50% | 2.00% |
| Jean-Luc Mélenchon | 9.36% | 12.00% | +2.64 | 7.00% | 17.00% |
| François Hollande | 6.11% | 1.00% | -5.11 | 0.50% | 1.50% |
| Raphaël Glucksmann | 2.41% | 7.00% | +4.59 | 6.00% | 8.00% |
| Other | 1.43% | 4.00% | +2.57 | 3.00% | 5.00% |
| Jordan Bardella | 1.38% | 14.50% | +13.12 | 13.00% | 16.00% |
| Édouard Philippe | 1.13% | 15.00% | +13.87 | 16.00% | 14.00% |
| Dominique de Villepin | 1.13% | 1.25% | +0.12 | 1.00% | 1.50% |
| Gabriel Attal | 0.15% | 6.00% | +5.85 | 3.00% | 9.00% |
| Bruno Retailleau | 0.00% | 5.00% | +5.00 | 3.00% | 7.00% |

Diverging by 3 points or more: Gabriel Attal (+5.85), Jordan Bardella (+13.12), Raphaël Glucksmann (+4.59), François Hollande (-5.11), Marine Le Pen (-14.66), David Lisnard (-27.98), Édouard Philippe (+13.87), Bruno Retailleau (+5.00).

### Gap over time

The mean gap is the average over all candidates, ignoring the sign. It is 8.68 points over all recorded days. The table shows the latest 14 at most.

| Date | Mean gap | Candidates diverging |
| --- | ---: | ---: |
| 2026-12-31 | 8.68 | 8 |

<!-- scoreboard:end -->

## Status

Step 5 of 6, automation: a GitHub Actions workflow does the daily run and updates the scoreboard above, once the secrets listed under [Automation](SPEC.md#automation) are set. Scoring, the last step, needs the election result. See [SPEC.md](SPEC.md) for the rules, architecture, data schema and roadmap.

## Tests

Requires Python 3.11 or later and pip 25.1 or later.

```
pip install -e . --group dev
pytest          # offline: no network, no keys
pytest -m live  # optional: calls the real Polymarket and news endpoints
pytest -m paid  # optional: asks the real jurors; needs their API keys (.env.example) and costs money
```
