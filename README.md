# CrowdPulse: 2027 French Presidential Election

CrowdPulse tests the Wisdom of the Crowd against an AI Jury on the 2027 French Presidential Election.

Each day it will record, for every tracked candidate, the probability of winning according to:

- **The crowd**: implied probability from Polymarket.
- **The AI Jury**: Claude and DeepSeek, each forecasting independently from the latest news, the latest opinion poll and the basic facts of the election (who is running, the calendar), without seeing the market odds or each other's answers.

**[Dashboard](https://winthermannen.github.io/crowdpulse-french-election-2027/)**: the crowd, Claude and DeepSeek in the same charts, the jurors' reasons for their odds, the poll they read, every recorded day and the news sources, rebuilt by the daily run.

Each day also gets a record in [`data/days`](data/days): the links and dates of the headlines the jurors read, the poll used, the prompt version, the model versions and each juror's full answer.

When the jury average and the crowd differ by 3 percentage points or more on any candidate, CrowdPulse sends one consolidated alert email.

## Hypothesis

A jury of independent frontier models, given the news, the latest opinion poll and the basic facts of the election, can forecast the election at least as accurately as a prediction market. The jurors never see the market's odds. The election result settles it: both sides are scored with a multi-class Brier Score, where lower is better.

**The series starts with the polls.** On the first recorded day, 2026-12-31, the jurors had only the news, and they gave candidates such as David Lisnard (third in the latest first-round poll, level with Marine Le Pen in a run-off poll) almost no chance. Public facts were missing, so that day is a pilot and does not count. The series starts on the first day on which the jurors also read the latest poll and the basic facts of the election: the scoreboard below names that day once it has been recorded, and [SPEC.md](SPEC.md) explains the rule.

## Scoreboard

<!-- scoreboard:start -->

The series has not started. 1 day recorded, on 2026-12-31. It is a pilot, when the jurors read only the news. The series starts with the next daily run, which also gives them the latest poll and the basic facts of the election. There is no Brier Score before the election: it needs the result, so scoring happens afterwards. Until then a gap shows only that the jury and the crowd disagree, not who is right.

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

Step 7, better evidence, is built: the jurors read the latest poll and the basic facts of the election with the news, and each day leaves a record. It has not yet run with the real jurors, so the series starts with the first scheduled run after it is merged. A GitHub Actions workflow does the daily run and updates the scoreboard above, once the secrets listed under [Automation](SPEC.md#automation) are set. Scoring (step 6) needs the election result. See [SPEC.md](SPEC.md) for the rules, architecture, data schema and roadmap.

## Tests

Requires Python 3.11 or later and pip 25.1 or later.

```
pip install -e . --group dev
pytest          # offline: no network, no keys
pytest -m live  # optional: calls the real Polymarket and news endpoints
pytest -m paid  # optional: asks the real jurors; needs their API keys (.env.example) and costs money
```
