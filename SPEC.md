# CrowdPulse Specification

This file is the source of truth for CrowdPulse's rules. Read it before changing any component. Items marked **to verify** or **open** are undecided: settle them in the step named, then update this file.

## Background

Prediction markets aggregate many people's beliefs into one price. Frontier AI models can read the same news and produce their own forecasts. The 2027 French Presidential Election has a definite outcome, so both can be scored against ground truth.

**Core question:** does the human crowd or an AI Jury assign better probabilities to who wins the 2027 French Presidential Election?

- **Crowd**: the implied probability from Polymarket, the only market source.
- **AI Jury**: three jurors (Claude, Gemini, DeepSeek), each returning a probability distribution over the tracked candidates.

## Anti-anchoring rule

**No juror may see the market odds or another juror's guesses.** A juror that has seen either is echoing a number, and the comparison becomes meaningless.

- A juror's input is limited to the candidate names, the day's news, and the forecasting instructions.
- Each juror is queried in its own fresh context, with no access to the MCP tools, the ledger, the README scoreboard, or past forecasts.
- The jury interface accepts no odds, so a leak requires changing its signature.
- News can itself quote betting odds or prediction markets. How to keep those passages from jurors is **open** for Step 2.

## Divergence alert

A candidate is flagged when:

```
abs(ai_avg - crowd_prob) >= 0.03
```

The threshold is 3 absolute percentage points, inclusive, and is not a relative percentage. For example, 0.20 against 0.23 is flagged. Binary floats can land just below the boundary, so the implementation must treat an exact 0.03 difference as flagged and test that case.

- **One email per run**, consolidating every flagged candidate. If no candidate is flagged, send nothing.
- **Per flagged candidate**: `candidate`, `crowd_prob`, `ai_avg`, `diff`, `ai_claude`, `ai_gemini`, `ai_deepseek`.
- **Once per email**: the day's `news_summary`.
- **Delivery**: Resend API (or SMTP). `.env.example` lists the Resend variables; the final choice is **open** for Step 3.
- **`DRY_RUN=true`** logs the full payload instead of sending. It is required for tests and local runs.

## Architecture

| Path | Responsibility |
| --- | --- |
| `data/predictions.csv` | Append-only ledger of daily snapshots |
| `data/candidates.json` | Tracked candidates plus `Other` |
| `src/fetchers/` | Polymarket odds; news via RSS |
| `src/mcp_server/` | FastMCP server exposing the tools below |
| `src/jury/` | Queries each juror independently; validates responses against a strict Pydantic/JSON schema |
| `src/scoring/` | Multi-class Brier Score |
| `.github/workflows/daily_pulse.yml` | Daily cron: runs the pipeline, commits data back, triggers alerts, updates the README scoreboard |

MCP tools:

| Tool | Effect |
| --- | --- |
| `get_market_odds` | Reads Polymarket odds |
| `get_news` | Reads the latest news |
| `record_snapshot` | Appends one day's rows to the ledger |
| `send_divergence_alert` | Sends the alert email; the external write action |

Daily flow:

```
news ──> Claude   ──┐
news ──> Gemini   ──┼──> ai_avg ──┐
news ──> DeepSeek ──┘             ├──> record_snapshot ──> send_divergence_alert
Polymarket ──> crowd_prob ────────┘                        (if any flagged)
```

External API endpoints and response fields are **to verify** against live documentation or responses in the step that first uses them (Polymarket and news in Step 2). Never write them from memory. Secrets and email configuration come only from environment variables.

## Data schema

`data/predictions.csv` has exactly this header:

```
date,market_id,question,candidate,crowd_prob,ai_claude,ai_gemini,ai_deepseek,ai_avg,news_summary,actual_outcome
```

There is one row per snapshot date + candidate.

| Column | Meaning |
| --- | --- |
| `date` | Snapshot date, `YYYY-MM-DD` |
| `market_id` | Polymarket identifier; exact form **to verify** in Step 2 |
| `question` | Market question text |
| `candidate` | A name from `data/candidates.json`, or `Other` |
| `crowd_prob` | Polymarket implied probability |
| `ai_claude`, `ai_gemini`, `ai_deepseek` | Each juror's probability |
| `ai_avg` | Arithmetic mean of the three juror probabilities; handling of a failed juror is **open** for Step 4 |
| `news_summary` | The day's news summary, the same on every row of that date |
| `actual_outcome` | Blank until the election resolves, then 1 for the winner and 0 for all others |

- Each probability is 0.0 to 1.0 and is the probability of **winning the election**, not of reaching the second round.
- For each date, each probability column sums to 1.0 across the candidates. `Other` covers everyone not listed. Raw market prices may not sum to 1.0; the normalisation method is **open** for Step 2.
- Existing rows are never edited, with one exception: filling `actual_outcome` after the election resolves. If an unlisted candidate wins, `Other` gets the 1.
- A second run on an already recorded date must not add duplicate rows; whether it skips or fails is **open** for Step 3.

## Scoring

With `actual_outcome` filled, each snapshot date gives every forecaster (crowd, each juror, `ai_avg`) a multi-class Brier Score:

```
BS = sum over candidates of (probability - actual_outcome)^2
```

It ranges from 0 (perfect) to 2 (certain and wrong).

## Roadmap

Each step must be independently testable, and its tests must pass, before the next begins.

| Step | Scope | Done when |
| --- | --- | --- |
| 1. Foundation & Spec | Spec, skeleton, ledger header, placeholder candidates | CSV header matches this file verbatim |
| 2. Fetchers | Polymarket odds, news/RSS, real candidate names | Fetchers pass tests on recorded real responses; every listed name in `candidates.json` matches a Polymarket outcome, with the rest mapped to `Other`; Step 2 open items settled here |
| 3. MCP server + divergence email | The four MCP tools | Tools pass tests with `DRY_RUN=true`, covering no flags, several flags, and exactly 0.03; Step 3 open items settled here |
| 4. AI jury | Three independent jurors with schema validation | Invalid responses are rejected; a test proves no odds or peer guesses reach a juror; Step 4 open item settled here |
| 5. GitHub Actions automation + scoreboard | `daily_pulse.yml`, live README scoreboard | A manually triggered run commits a snapshot and updates the scoreboard; its contents before the election resolves are **open** and settled here |
| 6. Scoring | Multi-class Brier Score | Scores match hand-computed examples |
