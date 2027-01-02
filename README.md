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

3 days recorded, from 2026-12-31 to 2027-01-02. There is no Brier Score before the election: it needs the result, so scoring happens afterwards. Until then a gap shows only that the jury and the crowd disagree, not who is right.

### Chance of winning, 2027-01-02

The gap is the AI jury's average minus the crowd, in percentage points.

| Candidate | Crowd | AI jury | Gap | Claude | DeepSeek |
| --- | ---: | ---: | ---: | ---: | ---: |
| Marine Le Pen | 48.58% | 41.00% | -7.58 | 50.00% | 32.00% |
| David Lisnard | 28.56% | 1.00% | -27.56 | 0.50% | 1.50% |
| Jean-Luc Mélenchon | 8.59% | 9.00% | +0.41 | 9.00% | 9.00% |
| François Hollande | 6.02% | 2.25% | -3.77 | 1.50% | 3.00% |
| Raphaël Glucksmann | 2.48% | 5.50% | +3.02 | 5.00% | 6.00% |
| Other | 1.77% | 4.75% | +2.98 | 3.00% | 6.50% |
| Jordan Bardella | 1.37% | 6.50% | +5.13 | 2.00% | 11.00% |
| Édouard Philippe | 1.16% | 18.50% | +17.34 | 20.00% | 17.00% |
| Dominique de Villepin | 1.16% | 1.00% | -0.16 | 1.00% | 1.00% |
| Gabriel Attal | 0.15% | 5.50% | +5.35 | 4.00% | 7.00% |
| Bruno Retailleau | 0.15% | 5.00% | +4.85 | 4.00% | 6.00% |

Diverging by 3 points or more: Gabriel Attal (+5.35), Jordan Bardella (+5.13), Raphaël Glucksmann (+3.02), François Hollande (-3.77), Marine Le Pen (-7.58), David Lisnard (-27.56), Édouard Philippe (+17.34), Bruno Retailleau (+4.85).

### Gap over time

The mean gap is the average over all candidates, ignoring the sign. It is 8.36 points over all recorded days. The table shows the latest 14 at most.

| Date | Mean gap | Candidates diverging |
| --- | ---: | ---: |
| 2027-01-02 | 7.11 | 8 |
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
