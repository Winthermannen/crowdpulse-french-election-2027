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

2 days recorded, from 2026-12-31 to 2027-01-01. There is no Brier Score before the election: it needs the result, so scoring happens afterwards. Until then a gap shows only that the jury and the crowd disagree, not who is right.

### Chance of winning, 2027-01-01

The gap is the AI jury's average minus the crowd, in percentage points.

| Candidate | Crowd | AI jury | Gap | Claude | DeepSeek |
| --- | ---: | ---: | ---: | ---: | ---: |
| Marine Le Pen | 47.71% | 28.50% | -19.21 | 42.00% | 15.00% |
| David Lisnard | 28.76% | 1.75% | -27.01 | 0.50% | 3.00% |
| Jean-Luc Mélenchon | 9.37% | 8.50% | -0.87 | 7.00% | 10.00% |
| François Hollande | 5.97% | 2.00% | -3.97 | 1.00% | 3.00% |
| Raphaël Glucksmann | 2.42% | 7.50% | +5.08 | 5.00% | 10.00% |
| Other | 1.83% | 2.75% | +0.92 | 2.50% | 3.00% |
| Jordan Bardella | 1.38% | 20.00% | +18.62 | 13.00% | 27.00% |
| Édouard Philippe | 1.13% | 16.50% | +15.37 | 20.00% | 13.00% |
| Dominique de Villepin | 1.13% | 1.50% | +0.37 | 1.00% | 2.00% |
| Gabriel Attal | 0.15% | 5.25% | +5.10 | 4.50% | 6.00% |
| Bruno Retailleau | 0.15% | 5.75% | +5.60 | 3.50% | 8.00% |

Diverging by 3 points or more: Gabriel Attal (+5.10), Jordan Bardella (+18.62), Raphaël Glucksmann (+5.08), François Hollande (-3.97), Marine Le Pen (-19.21), David Lisnard (-27.01), Édouard Philippe (+15.37), Bruno Retailleau (+5.60).

### Gap over time

The mean gap is the average over all candidates, ignoring the sign. It is 8.98 points over all recorded days. The table shows the latest 14 at most.

| Date | Mean gap | Candidates diverging |
| --- | ---: | ---: |
| 2027-01-01 | 9.28 | 8 |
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
