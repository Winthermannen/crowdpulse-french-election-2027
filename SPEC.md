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
- News can itself quote betting odds or prediction markets. `fetch_headlines` drops every such item whole (see [News source](#news-source)), so jurors must get news only through it.

## Divergence alert

A candidate is flagged when:

```
abs(ai_avg - crowd_prob) >= 0.03
```

The threshold is 3 absolute percentage points, inclusive, and is not a relative percentage. For example, 0.20 against 0.23 is flagged. Binary floats can land just below the boundary (`0.29 - 0.26` is less than `0.03`), so the comparison allows for a rounding error of 1e-9.

- **One email per run**, consolidating every flagged candidate. If no candidate is flagged, send nothing.
- **Per flagged candidate**: `candidate`, `crowd_prob`, `ai_avg`, `diff`, `ai_claude`, `ai_gemini`, `ai_deepseek`. `diff` is `ai_avg - crowd_prob`, so it is positive when the jury is higher.
- **Once per email**: the day's `news_summary`.
- **Content comes from the ledger**: the alert covers the forecasts recorded for a date, so the email always matches the record.
- **`DRY_RUN=true`** logs the full payload instead of sending. It is required for local runs, and for any test that does not replace the network with a fake. Only an explicit `DRY_RUN=false` sends; a missing or misspelt value counts as true.

### Delivery

The email goes through Resend rather than SMTP: it needs one API key and no mail server, and its idempotency keys stop a rerun from sending the same alert twice. Verified on 2026-12-26 against the [send API](https://resend.com/docs/api-reference/emails/send-email), [introduction](https://resend.com/docs/api-reference/introduction) and [idempotency](https://resend.com/docs/dashboard/emails/idempotency-keys) documentation. No email has been sent through it yet.

- **Request**: `POST https://api.resend.com/emails` with `from`, `to`, `subject` and `text`. Resend rejects requests that have no `User-Agent`.
- **Settings**: `RESEND_API_KEY`, `ALERT_EMAIL_TO` (one address) and `ALERT_EMAIL_FROM` (on a domain verified in Resend). If one is missing when an email is due, the tool fails and names it.
- **Reruns**: the idempotency key is `divergence-alert/<date>`. Resend remembers a key for 24 hours, so an alert repeated later than that is sent again. Within the 24 hours, the same key with a different email is an error: the ledger, or an address, changed after the first one went out.
- **Failures**: a rejected or failed request is an error, never a silent skip.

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

Daily flow:

```
news ──> Claude   ──┐
news ──> Gemini   ──┼──> ai_avg ──┐
news ──> DeepSeek ──┘             ├──> record_snapshot ──> send_divergence_alert
Polymarket ──> crowd_prob ────────┘                        (if any flagged)
```

External API endpoints and response fields must be verified against live documentation or responses in the step that first uses them. Never write them from memory. Polymarket and the news feeds, verified in Step 2, are described below. Secrets and email configuration come only from environment variables.

## MCP server

Built on [FastMCP](https://gofastmcp.com/docs/getting-started/welcome).

| Tool | Input | Effect |
| --- | --- | --- |
| `get_market_odds` | None | Reads Polymarket odds |
| `get_news` | None | Reads the latest news |
| `record_snapshot` | `date`, `market_id`, `question`, `news_summary`, and `forecasts`: `candidate`, `crowd_prob`, `ai_claude`, `ai_gemini` and `ai_deepseek` for each candidate | Appends one day's rows to the ledger, computing `ai_avg` |
| `send_divergence_alert` | `date` | Sends the alert email for a recorded date; the external write action |

To run it over stdio, from the repository root:

```
pip install -e .
python -m mcp_server
```

An MCP client starts that command itself. The server reads its settings from environment variables and does not load `.env`, so set them in the client's configuration for this server. With none set it runs as `DRY_RUN=true` and logs alerts to stderr.

## Polymarket source

Verified on 2026-12-26 against the [official documentation](https://docs.polymarket.com/market-data/market-details.md) and live responses.

- **Event**: "French Presidential Election Winner", id `79987`, slug `next-french-presidential-election`.
- **Endpoint**: `GET https://gamma-api.polymarket.com/events/79987`, public, no key.
- **Shape**: the event holds one Yes/No market per person. `groupItemTitle` is the person's name. `outcomes` and `outcomePrices` are JSON arrays encoded as strings, in matching order; the `Yes` price is the implied probability. In the verified response every price is the midpoint of `bestBid` and `bestAsk`. Polymarket [documents](https://docs.polymarket.com/concepts/prices-orderbook.md) its displayed price as that midpoint, or the last trade when the spread is wider than $0.10.
- **Placeholders**: the event also holds unnamed slots ("Person AB") and an explicit "Other" market. They have `active: false` and no `outcomePrices`, and Polymarket's [documentation](https://docs.polymarket.com/concepts/negative-risk.md) says to ignore them until they are named. The fetcher skips them. Once a slot is named and priced it counts towards `Other`, unless the name is tracked.

**Normalisation.** Each Yes price comes from its own order book, so the prices do not sum to exactly 1.

1. An outcome with no `bestBid` counts as 0. Nobody is bidding, so its price is only half of an empty spread. On the verification date 46 such outcomes at 0.0005 added 0.023 of noise, enough to move the leader by a percentage point.
2. Each remaining price is divided by the sum of all remaining prices (1.013 on the verification date).
3. `Other` is the sum over every outcome not in `data/candidates.json`.

**Errors.** The fetcher raises `PolymarketError`, and returns nothing, when the event is closed, a tracked candidate has no priced outcome, the response shape is unexpected, or the prices left after rule 1 sum to less than 0.9 or more than 1.1.

## Tracked candidates

`data/candidates.json` lists names exactly as Polymarket spells them, plus `Other`. It holds the seven names from Step 1, all real outcomes, and every other outcome priced at 1% or more on 2026-12-26: David Lisnard, François Hollande and Dominique de Villepin. Without them `Other` would have held 35%.

The list is ordered by surname because jurors see it; ordering by price would leak the market's ranking.

## News source

`fetch_headlines` reads four public RSS feeds, verified live on 2026-12-26:

| Feed | URL | Items used |
| --- | --- | --- |
| franceinfo, election section | `https://www.franceinfo.fr/elections/presidentielle.rss` | All |
| France 24, France section | `https://www.france24.com/fr/france/rss` | Those mentioning "présidentielle" |
| RFI, France section | `https://www.rfi.fr/fr/france/rss` | Those mentioning "présidentielle" |
| Public Sénat | `https://www.publicsenat.fr/feed` | Those mentioning "présidentielle" |

- It returns at most 30 headlines from the last 7 days, newest first, without repeated titles. The topic check does not tell a foreign presidential election from the French one.
- A broken feed is logged and skipped. If no feed gives a usable headline it raises `NewsError`.
- France 24 and RFI reject Python's default User-Agent, so the fetchers send their own.
- Le Monde's feed is left out because its licence allows strictly personal use only.

**Betting filter.** An item is dropped whole if its title, summary or link names a prediction market or bookmaker, or uses betting vocabulary in French or English ("parieurs", "marchés prédictifs", "odds").

- "cote", "coté à 3,40", "à 5/1" and lowercase "paris" (bets) are checked in the title and summary only, because links lose the accents and capitals that set them apart from "côte" and "Paris".
- Opinion polls are news, not odds, and are kept, including "cote de popularité" and similar poll terms.
- The filter prefers losing a headline to leaking a price, so idioms such as "Bayrou parie sur le centre" are lost too.
- It works on wording, so it cannot catch a market price quoted without any recognised word.

## Social sources

**Open: nothing is built.** The jury is meant to receive public social posts alongside the news, from Reddit and X. Checked on 2026-12-26, Reddit cannot be read legally for free and X costs money, so the source has to be chosen before a fetcher is written.

**Reddit: no access available.**

- Reddit [announced](https://techcrunch.com/2026/09/30/reddit-is-killing-rss-feeds-ending-public-api-access-because-of-ai-bots/) on 2026-09-30 that RSS ends on 2026-11-13 and the public Data API in March 2027, before the election on 11 and 25 April. New access requests [stopped](https://ppc.land/reddit-to-halt-public-data-api-access-in-march-2027-as-14-000-apps-register/) on 2026-10-31, and apps not registered by 2027-01-12 start losing access. These dates come from press reports; Reddit's own posts were not read.
- Requests agree: `https://www.reddit.com/r/france/new.rss` answers 404, and `/r/france/about.json` and `oauth.reddit.com` without a token answer 403. `robots.txt` disallows every path.
- The [Data API Terms](https://redditinc.com/policies/data-api-terms) allow access only with Reddit's own credentials and only for the approved use case. Commercial use, and anything the terms do not expressly permit, needs a separate agreement. Training AI models on posts is banned; showing posts to a model is not mentioned.
- Devvit, Reddit's replacement platform, runs apps inside Reddit. Its [rules](https://developers.reddit.com/docs/devvit_rules) require approval for outside requests and for LLM use, and approve only Gemini and ChatGPT, so Claude and DeepSeek could not read the posts.

**X: available, paid.**

- [Pricing](https://docs.x.com/x-api/getting-started/pricing.md) is prepaid credits with no subscription: $0.005 per post read and $0.010 per user read. 100 posts a day is $0.50 a day, or $60 from 27 December to 25 April. A spending limit can be set. A first card purchase can earn [$20 of credits](https://docs.x.com/x-api/getting-started/free-credits.md), which expire after 3 months.
- [Recent search](https://docs.x.com/x-api/posts/search/introduction.md), `GET /2/tweets/search/recent`, covers the last 7 days with up to 100 posts per request. It needs a developer account and an app token. It has not been called.
- The [Developer Agreement](https://docs.x.com/developer-terms/agreement.md) bans training foundation models on posts, profiling individuals by political belief, and passing content to third parties unless expressly permitted. It does not say whether sending posts to outside model APIs counts, so X should confirm that before any purchase. Full posts must [not be published](https://docs.x.com/developer-terms/restricted-use-cases.md), for example in a public repository.

**Bluesky: a free alternative, not requested.** `GET https://api.bsky.app/xrpc/app.bsky.feed.searchPosts` answered without a key and returned French election posts minutes old. `robots.txt` allows crawling the public API, and the [documentation](https://bsky.network/docs/rate-limits) calls its limits generous. `public.api.bsky.app`, the host it recommends for public web use, answered 403 to the same search.

**Filter.** Social posts do quote the market: a Bluesky search for "Polymarket présidentielle" found 34, some giving a candidate's price. Some use styled Unicode letters ("𝗣𝗿𝗲́𝘀𝗶𝗱𝗲𝗻𝘁𝗶𝗲𝗹𝗹𝗲"), which the news filter's NFC normalisation does not fold to plain ones. Any social fetcher must fold them before applying the [betting filter](#news-source).

## Data schema

`data/predictions.csv` has exactly this header:

```
date,market_id,question,candidate,crowd_prob,ai_claude,ai_gemini,ai_deepseek,ai_avg,news_summary,actual_outcome
```

There is one row per snapshot date + candidate.

| Column | Meaning |
| --- | --- |
| `date` | Snapshot date, `YYYY-MM-DD` |
| `market_id` | Polymarket event id, `79987`, the same on every row. Not a per-person market id, because `Other` combines many markets |
| `question` | Polymarket event title, "French Presidential Election Winner" |
| `candidate` | A name from `data/candidates.json`, or `Other` |
| `crowd_prob` | Polymarket implied probability, normalised as described in [Polymarket source](#polymarket-source) |
| `ai_claude`, `ai_gemini`, `ai_deepseek` | Each juror's probability |
| `ai_avg` | Arithmetic mean of the three juror probabilities; handling of a failed juror is **open** for Step 4 |
| `news_summary` | The day's news summary, the same on every row of that date |
| `actual_outcome` | Blank until the election resolves, then 1 for the winner and 0 for all others |

- Each probability is 0.0 to 1.0 and is the probability of **winning the election**, not of reaching the second round.
- For each date, each probability column sums to 1.0 across the candidates. `Other` covers everyone not listed. Raw market prices are normalised to meet this.
- Existing rows are never edited, with one exception: filling `actual_outcome` after the election resolves. If an unlisted candidate wins, `Other` gets the 1.
- `record_snapshot` rejects a snapshot, and writes nothing, unless `market_id` is `79987`, it holds every name in `data/candidates.json` exactly once, and each probability column sums to 1 within 0.001, which leaves room for rounding to four decimals. `question` and `news_summary` must hold 1 to 10,000 characters.
- A second run on an already recorded date is **skipped**: the first forecasts stay, and `record_snapshot` returns `already_recorded`. Skipping rather than failing lets a run that recorded its snapshot but failed to send the alert be repeated safely.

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
| 2. Fetchers | Polymarket odds, news/RSS, real candidate names | Fetchers pass tests on recorded real responses; every listed name in `candidates.json` matches a Polymarket outcome, with the rest mapped to `Other` |
| 3. MCP server + divergence email | The four MCP tools | Tools pass tests with `DRY_RUN=true`, covering no flags, several flags, and exactly 0.03; Step 3 open items settled here |
| 4. AI jury | Three independent jurors with schema validation | Invalid responses are rejected; a test proves no odds or peer guesses reach a juror; Step 4 open item settled here |
| 5. GitHub Actions automation + scoreboard | `daily_pulse.yml`, live README scoreboard | A manually triggered run commits a snapshot and updates the scoreboard; its contents before the election resolves are **open** and settled here |
| 6. Scoring | Multi-class Brier Score | Scores match hand-computed examples |
