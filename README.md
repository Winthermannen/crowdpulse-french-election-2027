# CrowdPulse: 2027 French Presidential Election

CrowdPulse tests the Wisdom of the Crowd against an AI Jury on the 2027 French Presidential Election.

Each day it will record, for every tracked candidate, the probability of winning according to:

- **The crowd**: implied probability from Polymarket.
- **The AI Jury**: Claude and DeepSeek, each forecasting independently from the latest news, the latest poll of each pollster, the basic facts of the election (who is running, the calendar) and whose Wikipedia page people read far more than usual, without seeing the market odds or each other's answers.

**[Dashboard](https://winthermannen.github.io/crowdpulse-french-election-2027/)**: the crowd against the AI jury for the five leaders on Polymarket, a page for each candidate with the jurors' reasons, the poll they read, every recorded day and the news sources, rebuilt by the daily run.

Each day also gets a record in [`data/days`](data/days): the links and dates of the headlines the jurors read, the polls used, who was looked up on Wikipedia, the prompt version, the model versions and each juror's full answer.

When the jury average and the crowd differ by 3 percentage points or more on any candidate, CrowdPulse sends one consolidated alert email.

## Hypothesis

A jury of independent frontier models, given the news, the latest polls and the basic facts of the election, can forecast the election at least as accurately as a prediction market. The jurors never see the market's odds. The election result settles it: both sides are scored with a multi-class Brier Score, where lower is better.

**The series starts with the polls.** On the first recorded day, 2026-12-31, the jurors had only the news, and they gave candidates such as David Lisnard (third in the latest first-round poll, level with Marine Le Pen in a run-off poll) almost no chance. Public facts were missing, so the days recorded with the news alone (2026-12-31 to 2027-01-02) are a pilot and do not count. The series starts on the first day on which the jurors also read the latest poll and the basic facts of the election: the scoreboard below names that day once it has been recorded, and [SPEC.md](SPEC.md) explains the rule.

## Scoreboard

<!-- scoreboard:start -->

The series has not started. 3 days recorded, from 2026-12-31 to 2027-01-02. It is a pilot, when the jurors read only the news. The series starts with the next daily run, which also gives them the latest poll and the basic facts of the election. There is no Brier Score before the election: it needs the result, so scoring happens afterwards. Until then a gap shows only that the jury and the crowd disagree, not who is right.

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

Step 7, better evidence, is built: the jurors read the latest poll and the basic facts of the election with the news, and each day leaves a record. Step 8, weighted evidence, is built too (prompt version 3): the jurors read the latest poll of each pollster, weigh their evidence in a fixed order, and are told whose Wikipedia page people read far more than usual. Neither has yet run with the real jurors, and the switch test that compares the old and the new prompt still needs one run, so the series starts with the first scheduled run after they are merged. A GitHub Actions workflow does the daily run and updates the scoreboard above, once the secrets listed under [Automation](SPEC.md#automation) are set. Scoring (step 6) needs the election result. See [SPEC.md](SPEC.md) for the rules, architecture, data schema and roadmap.

## The website

The dashboard is a static site: plain HTML and CSS, without a server. It is built in two steps. `python -m dashboard` reads the recorded data and writes it to `web/data/site.json`, with every number worked out. [Astro](https://astro.build) then makes the pages in `site/` from that file, with [shadcn/ui](https://ui.shadcn.com) components and Tailwind CSS. Neither output is committed: the daily workflow builds and publishes them.

Requires Python as for the tests below, and Node 24 or later.

```
pip install -e .
python -m dashboard          # writes web/data/site.json
cd web
npm ci
npm run dev                  # the site, at the address it prints, rebuilt as you edit
npm run build                # writes ../site
npm run preview              # serves what was built
```

`DASHBOARD_URL` is the address the site will be served at, such as `https://winthermannen.github.io/crowdpulse-french-election-2027/`. The workflow sets it, because every link within the site starts with its path. Without it the site fits a server at the root, such as the preview.

To add a component: `npx shadcn@latest add <name>` in `web/`. SPEC.md, [Dashboard](SPEC.md#dashboard), says what each page shows.

## Tests

Requires Python 3.11 or later and pip 25.1 or later. The tests of the built website also need Node and `npm ci` in `web/`, and are skipped without them.

```
pip install -e . --group dev
pytest          # offline: no network, no keys
npm test --prefix web  # optional: checks the website's types and its helpers
pytest -m live  # optional: calls the real Polymarket and news endpoints
pytest -m paid  # optional: asks the real jurors; needs their API keys (.env.example) and costs money
```
