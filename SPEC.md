# CrowdPulse Specification

This file is the source of truth for CrowdPulse's rules. Read it before changing any component. Items marked **to verify** or **open** are undecided: settle them in the step named, then update this file.

## Background

Prediction markets aggregate many people's beliefs into one price. Frontier AI models can read the same news and produce their own forecasts. The 2027 French Presidential Election has a definite outcome, so both can be scored against ground truth.

**Core question:** does the human crowd or an AI Jury assign better probabilities to who wins the 2027 French Presidential Election?

- **Crowd**: the implied probability from Polymarket, the only market source.
- **AI Jury**: two jurors (Claude, DeepSeek), each reading the day's news, the latest opinion poll and the election's basic facts, and returning a probability distribution over the tracked candidates.

## The series

The days recorded before the new prompt, 2026-12-31 to 2027-01-02, are a **pilot**: the jurors read only the news. On 2026-12-31 the project owner chose to let them see public facts too (option A of the project feedback), because the pilot showed what the news alone leaves out. In the pilot David Lisnard polled third in the first round and tied Marine Le Pen in a run-off poll, and the crowd gave him 29%, but Claude gave him 0.5% and DeepSeek 2%. In a test with today's date and a short table of polls added to the prompt, Claude's answers moved to 31 to 32%. That test was one day, one juror and three answers per version, so it shows that facts were missing, not that polls make a jury more accurate.

**The series starts on the first day on which the jurors read the poll and the facts**: the date of the first file in `data/days/` (see [Day records](#day-records)). Until a day record exists the series has not started, and the README and the dashboard say so.

- The pilot days stay in the ledger, which is append-only, but they are **not part of the series**: they are not scored (see [Scoring](#scoring)), the README's scoreboard tables and mean gap leave them out once the series has started, and the dashboard marks them as a pilot and marks the series' first day.
- A later change to the prompt does not restart the series by itself. Each day record names the [prompt version](#the-prompt) that the day used, so a comparison can be split where it changes.
- The README's claim that the jurors read "only the news" is therefore no longer made: it says that they read the news, the poll and the basic facts.

## Anti-anchoring rule

**No juror may see the market odds or another juror's guesses.** A juror that has seen either is echoing a number, and the comparison becomes meaningless.

- A juror's input is limited to the candidate names, today's date, the day's news, the latest opinion poll and the election's basic facts ([Evidence source](#evidence-source)), and the forecasting instructions. The poll and the facts are public and carry no odds; the jurors still never see the market's odds or each other's answers.
- Each juror is queried in its own fresh context, with no access to the MCP tools, the ledger, the README scoreboard, or past forecasts. For Claude on a subscription, [that means](#claude-on-a-subscription) a `claude -p` that starts in an empty folder with an empty home, no tools, no MCP servers and no stored session.
- The jury interface accepts no odds, so a leak requires changing its signature: it takes the candidates and one `Briefing`, which holds the date, the headlines and the evidence, and a test lists those fields. The jury's code does not import the Polymarket fetcher or the ledger.
- News can itself quote betting odds or prediction markets. `fetch_headlines` drops every such item whole (see [News source](#news-source)), so jurors must get news only through it. It also drops items that name an AI model (DeepSeek, Gemini, Anthropic, or Claude beside a mention of AI), because "Gemini predicts…" is another AI's guess, which is no news. Gemini is not a juror, but the rule stays.
- The poll and the facts go through the same filter. The evidence fetchers leave out a calendar event that could anchor a juror, and a poll that could makes that source fail (see [Evidence source](#evidence-source)). The prompt builder repeats these checks on the headlines and on the evidence, and stops the run if anything gets through. It also refuses a candidate name that holds a digit or betting talk.
- The [reasons](#jury-notes) come in the same answer as the odds, and the jurors are never told whose reasons will be kept. That choice depends on the jury's average and on the day before, so telling them would show them another juror's guess and past forecasts.
- What cannot be prevented: a model may remember market odds from its training data. The prompt does not mention odds, so as not to bring them up.

## Divergence alert

A candidate is flagged when:

```
abs(ai_avg - crowd_prob) >= 0.03
```

The threshold is 3 absolute percentage points, inclusive, and is not a relative percentage. For example, 0.20 against 0.23 is flagged. Binary floats can land just below the boundary (`0.29 - 0.26` is less than `0.03`), so the comparison allows for a rounding error of 1e-9.

- **One email per run**, consolidating every flagged candidate. If no candidate is flagged, send nothing.
- **Per flagged candidate**: `candidate`, `crowd_prob`, `ai_avg`, `diff`, `ai_claude`, `ai_deepseek`. `diff` is `ai_avg - crowd_prob`, so it is positive when the jury is higher.
- **Once per email**: the day's `news_summary`, then, if the `DASHBOARD_URL` setting is not empty, a last line `Dashboard: <url>` that links to the [dashboard](#dashboard). Without the setting the email has no such line and is otherwise the same. The threshold, the idempotency key and the rest of the format do not change.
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
| `data/jury_notes.csv` | Append-only [reasons](#jury-notes) that the jurors gave for their odds |
| `data/days/` | One JSON [day record](#day-records) per recorded day: what the jurors read and said. Each is written once and never edited |
| `data/candidates.json` | Tracked candidates plus `Other` |
| `src/fetchers/` | Polymarket odds; news via RSS and Atom; the poll and the election facts: `polls.py` chooses between `repere.py` and the fallback `wikipedia_polls.py`, and `evidence.py` holds their types |
| `src/mcp_server/` | FastMCP server exposing the tools below, and the three recorded files: `ledger.py`, `jury_notes.py` and `day_record.py` |
| `src/jury/` | Queries each juror independently; validates responses against a strict Pydantic/JSON schema. `claude_code.py` runs the Claude juror on a subscription; `errors.py` holds the error every juror raises; `briefing.py` holds what a juror may read; `prompt.py` holds the wording and its version; `reply.py` holds an answer with the model that gave it |
| `src/scoring/` | Multi-class Brier Score |
| `src/pipeline.py` | One day's run, from odds and news to the alert: [Daily run](#daily-run) |
| `src/scoreboard.py` | Rewrites the README's [scoreboard](#scoreboard) from the ledger |
| `src/dashboard/` | Writes the data of the [dashboard](#dashboard), one JSON document, from the ledger, the jury notes and the day records. `document.py` builds it, `reading.py` says what the evidence shows about the crowd's odds, and `sources.py` reads the source list |
| `web/` | Lays that document out as a static website: `src/pages/` holds the addresses, `src/components/pages/` what is on them, `src/components/ui/` the shadcn/ui components and `src/lib/` the document's types, the number formats and the charts' geometry |
| `.github/workflows/daily_pulse.yml` | Daily cron: runs the pipeline and the scoreboard, commits the ledger, jury notes, day records and README, then builds the dashboard and publishes it: [Automation](#automation) |

Daily flow:

```
news + poll + facts ──> Claude   ──┐
news + poll + facts ──> DeepSeek ──┴──> ai_avg ──┐
                                                  ├──> record_snapshot ──> send_divergence_alert
Polymarket ──> crowd_prob ───────────────────────┘                        (if any flagged)
```

External API endpoints and response fields must be verified against live documentation or responses in the step that first uses them. Never write them from memory. Polymarket and the news feeds, verified in Step 2, are described below. Secrets and email configuration come only from environment variables.

## Daily run

`python -m pipeline` does one day's run. It calls the same functions as the MCP tools, without starting the server.

1. If today's date (UTC) is already in the ledger, go to step 6. Nobody is asked again.
2. Fetch the odds, then the news, then the poll and the election facts. The jury costs money, so it comes after the requests that can fail for free.
3. Ask the jury, giving it only the candidates and a briefing: today's date, the headlines, the poll and the facts.
4. Add the odds to the jury's forecasts and record the snapshot.
5. Write the [day record](#day-records), then the jurors' [reasons](#jury-notes) for the candidates that need one.
6. Send the [divergence alert](#divergence-alert) for what the ledger holds for today.

A failure ends the run with exit code 1 and a message that says whether the day is recorded:

- **Up to the snapshot in step 4**, a failed juror included: nothing is recorded or sent. A later run that day starts afresh. The notes file and the day records are read before the odds are fetched, so a damaged one stops the run here, before the jury costs money. If neither the dataset nor Wikipedia gives a usable poll, the run stops here too: a day without a poll would be a day under another prompt.
- **While writing the day record or the reasons**: the snapshot is recorded and the alert is still sent, but that day keeps no record or no reasons, because nobody is asked twice about one day.
- **In step 6**: the snapshot is recorded. A later run that day only sends the alert.

To run it locally, set the keys from `.env.example` in the environment, because `.env` is not loaded. It asks the real jurors, which costs money, and writes to `data/predictions.csv` and `data/jury_notes.csv`, whatever `DRY_RUN` says: that setting only holds back the email.

```
pip install -e .
set -a; . ./.env; set +a
python -m pipeline
python -m scoreboard
```

## Scoreboard

`python -m scoreboard` rewrites the part of `README.md` between `<!-- scoreboard:start -->` and `<!-- scoreboard:end -->`. It reads only the ledger, so running it again changes nothing.

There is no Brier Score before the election resolves, and the scoreboard says so. Until then it shows:

- how many days are recorded, and the first and last date;
- the latest day's probabilities for the crowd, the jury's average and each juror, with the gap (`ai_avg - crowd_prob`), the crowd's favourite first;
- the candidates that the [alert rule](#divergence-alert) flags on that day;
- the mean absolute gap over the candidates, `Other` included: for each of the latest 14 recorded days, and averaged over all of them.

A gap measures disagreement, not who is right, so the scoreboard names no leader between crowd and jury.

## Dashboard

The dashboard is a static website of several pages, published with GitHub Pages at `https://winthermannen.github.io/crowdpulse-french-election-2027/`. It is built in two steps:

1. `python -m dashboard` reads the ledger, the [jury notes](#jury-notes), the [day records](#day-records), this file and the fetcher's feed list, and writes one document, `web/data/site.json`. Every number and every reading of the evidence is worked out here. It writes nothing else, so running it again changes nothing. Damaged data writes no document, and the site is then not built.
2. `npm run build` in `web/` makes the pages from that document and writes them to `site/`. It never reads the data files. It uses [Astro](https://astro.build), which renders React components to plain HTML at build time, with [shadcn/ui](https://ui.shadcn.com) components and Tailwind CSS. The pages need no script, and load nothing from another host: the typeface, Figtree (SIL Open Font License), is served with the site.

Neither `web/data/` nor `site/` is committed. Links within the site start with the path in `DASHBOARD_URL`, or at the root without it. The README says how to build it.

**The look.** Blue `#000091`, white and red `#e1000f`, the colours of the French flag. The crowd is always blue and the jury always red. Claude is a red circle and DeepSeek a lighter red diamond, so the two never depend on colour alone, and the crowd is an upright bar. Polls are drawn in black, because blue and red are taken. All text has a contrast of at least 4.5 to 1. The layout works from 320 pixels wide. It borrows no mark or typeface of the French State, and the footer says that the site is not official.

The tabs, which are on every page:

- **Odds**, the start page: a sentence with what each forecaster gives the crowd's favourite on the latest recorded day; the **five leaders**, who are the five named candidates with the highest crowd odds that day, each with the crowd and the jury's average as two bars on one scale, and a link to the candidate's page; the named candidate on whom jury and crowd differ most; who the three forecasters are and what both jurors read that day; where the [series](#the-series) stands; and the note that nothing is scored yet.
- **Candidates**: everyone of the latest day, `Other` included, with the crowd, Claude and DeepSeek on one scale, and their numbers. Each named candidate has a **page of its own**, and so has everyone who was recorded once and no longer is. It shows:
  - the crowd, the jury and the gap, and how far the first two moved since the previous recorded day;
  - **the AI verdict**: each juror's odds and its reason for them. The reasons come from the [jury notes](#jury-notes) and, for the candidates whom those leave out, from the juror's whole answer in the [day record](#day-records), under the same [rules](#answer). An empty one shows as "No usable reason given". A day without a record keeps only the reasons in the jury notes, and the page says so. A line says that the AI models wrote them and that nobody checked the facts;
  - **why the crowd's price?**: a plain reading drawn only from the record of the latest day: the poll the jurors read, its run-off polls, the candidacy and the calendar entries that name the candidate, and the count of the day's headlines (kept as links, so what they said is not known). The odds are taken as given. For a leader whom the poll does not list among its top three, or a day without a record, the page says that the reason is uncertain or unknown. It says so even where the poll agrees, since a poll cannot show what drives a price. It is never part of what a juror reads;
  - the crowd, Claude and DeepSeek over time, and the verdicts of earlier days, of which the latest five are open.
- **Polls**: the poll the jurors read on the latest day with a record, with its pollster, who commissioned it, its fieldwork dates, its sample, the date it is dated and how many days old it was, a link to the pollster's notice, every candidate's share and the run-off polls with their own pollster and date, the source and licence, and a line that every poll has margins of error, which are in the notice at the Commission des sondages. It is one poll, not an average. The page shows these details whatever the law requires: see [Evidence source](#evidence-source). Until a day has a record it says that there is no poll yet.
- **Scoreboard**: the mean absolute gap over the days of the series (all recorded days until it has started); **the gap** (`ai_avg - crowd_prob`, in percentage points) for everyone of the latest day, on that day and over time, with the [alert line](#divergence-alert) marked at +3 and -3 points; one chart over time for each candidate, `Other` included; and every recorded day, the latest 14 open. **Each day has a page of its own**: every answer and the gap to two decimals, the reasons recorded for it, which news sources fed it, and which poll, prompt version and models the jurors had, with a link to its day record and the feeds that failed that day. A day is tagged "pilot, news only" if it is before the series, or "start of the series" if it is the first day of it. A `news_summary` that cannot be read is shown as recorded.
- **Method**: the rules in short, where the series stands, how the scoring will work, and the news sources, each with its name, a link to its site and to its feed, what it covers, its language and its lean.

**Charts over time.** The crowd, Claude and DeepSeek share the axes. On the scoreboard the candidates to whom any forecaster has ever given 10% share one scale, and the others share a smaller one. Pointing at or tapping a day shows its numbers, a pale line bridges days without a record, and a candidate who is no longer recorded has the last date beside the name. The date axis covers at least 21 days, so a young chart leaves room for the days to come. One day is drawn as points without lines.

There is no winner and no Brier Score before the election, and the site names no leader between crowd and jury, as the [scoreboard](#scoreboard) does.

**One list of sources.** The feed list in `src/fetchers/news.py` decides which sources exist. The names, topics, languages and leans are read from the [Sources](#sources) table in this file, never copied into the code, and a test fails if the two disagree. So the Method page lists the sources configured now. The ledger holds only source ids, so a source used on an earlier day and since removed (franceinfo, France 24 and RFI) shows there as "no longer configured", without a name or link, and the page says so.

## Automation

`.github/workflows/daily_pulse.yml` does the daily run at 06:17 UTC, updates the scoreboard, and commits `data/predictions.csv`, `data/jury_notes.csv`, `data/days/` and `README.md` to the branch it ran on, unless nothing changed. A second job then builds the [dashboard](#dashboard) from what is committed, and a third publishes it with GitHub Pages. It can also be started by hand from the Actions tab. Its syntax and action versions were verified on 2026-12-26 against GitHub's [workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax), the [checkout](https://github.com/actions/checkout), [setup-python](https://github.com/actions/setup-python), [upload-pages-artifact](https://github.com/actions/upload-pages-artifact) (v5.0.1) and [deploy-pages](https://github.com/actions/deploy-pages) (v5.0.1) releases and READMEs, and the file passes [actionlint](https://github.com/rhysd/actionlint) 1.7.12, also with the Claude Code step. It has not run on GitHub yet.

**To set in the repository**, under Settings > Secrets and variables > Actions:

| Kind | Name | Needed |
| --- | --- | --- |
| Secret | `CLAUDE_CODE_OAUTH_TOKEN`, from `claude setup-token`, or else `ANTHROPIC_API_KEY` | From the first run: the Claude juror needs one of them, and `ANTHROPIC_API_KEY` wins if both are set. See [Claude on a subscription](#claude-on-a-subscription) |
| Secret | `DEEPSEEK_API_KEY` | From the first run. Without it, or without the Claude one, every run fails and records nothing |
| Secret | `RESEND_API_KEY`, `ALERT_EMAIL_TO`, `ALERT_EMAIL_FROM` | Once emails are to be sent |
| Setting | Pages source | Once, under Settings > Pages: set the source to "GitHub Actions". Without it the deploy job fails and the page is not published |
| Variable | `DASHBOARD_URL` | Optional. The scheduled workflow sets `DASHBOARD_URL` to `https://<owner>.github.io/<repository>/`, derived from the repository, so that the alert links to the dashboard and the links within the site are right. Set this variable to override it, for example for a custom domain |
| Variable | `DRY_RUN` | Set it to `false` to let the scheduled runs send emails. Without it they only log them |

- **Claude Code**: the workflow installs `@anthropic-ai/claude-code` at the pinned version `2.1.358` with npm, puts it on `PATH`, and stops if `claude --version` says anything else. Chosen on 2026-12-26 because it was the newest release, published 2026-12-24, and Opus 5.6 needs 2.1.354 or later. It was installed from npm in a scratch folder, and it accepted every flag the juror passes. It needs Node, which GitHub's runner image has installed, so the workflow does not set it up. The install pins the version, not the packages it pulls in. To change the version, edit the workflow and this line together, then try the juror again: a newer one may change what the flags do. The step runs every day, even with an API key, and takes about a minute.
- **Manual runs** ignore the variable and follow their own `dry_run` choice, which is `true` unless changed.
- **A dry run is a real run** apart from the email: it asks the jurors, which costs money, and commits the snapshot. The schedule starts as soon as the file is on the default branch.
- **Permissions**: the workflow grants none by default. The `pulse` job has `contents: write` and nothing else, the `site` job `contents: read`, and the `deploy` job `pages: write` and `id-token: write`, which Pages needs to check where a deployment comes from. A branch rule that blocks direct pushes would block the daily commit.
- **The website** is built in a job of its own, `site`, so that npm's packages never run beside the jurors' keys or a token that can write to the repository. It installs exactly what `web/package-lock.json` names, without running the packages' install scripts, with Node 26. `actions/setup-node` v7.2.0 was looked up on 2027-01-02. This job has not run on GitHub yet. A change to the website is published by the next daily run, or by one started by hand: on a day that is already recorded that asks no juror.
- **Pages**: the `site` job uploads `site/` as the Pages artifact, and `deploy` publishes it to the `github-pages` environment. It publishes after a failed alert too, because the snapshot is recorded then, but not when the dashboard did not build. The repository must be public, or on a plan that has Pages for private repositories.
- **Overlap**: a second run waits for the first. It checks out the branch as it is by then, so it finds the date recorded. Only one run can wait: a third one cancels the one that is waiting.
- **After a failure** the scoreboard and commit steps still run, so a snapshot whose alert failed is kept. The run is still marked as failed.
- **If the commit itself fails**, that day's snapshot is lost although its email may have gone out. A repeated run then records new forecasts, and Resend refuses their email if they differ from the first.
- **Missed days**: GitHub can delay or drop scheduled runs when it is busy, and [disables the schedule](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) of a public repository after 60 days without activity.
- **After the election** Polymarket closes the event and every run fails, so disable the workflow then.

## MCP server

Built on [FastMCP](https://gofastmcp.com/docs/getting-started/welcome).

| Tool | Input | Effect |
| --- | --- | --- |
| `get_market_odds` | None | Reads Polymarket odds |
| `get_news` | None | Reads the latest news, as the daily run does: items about the election or naming a tracked candidate |
| `record_snapshot` | `date`, `market_id`, `question`, `news_summary`, and `forecasts`: `candidate`, `crowd_prob`, `ai_claude` and `ai_deepseek` for each candidate | Appends one day's rows to the ledger, computing `ai_avg` |
| `send_divergence_alert` | `date` | Sends the alert email for a recorded date; the external write action |

The tools do not record the jurors' [reasons](#jury-notes) or the [day record](#day-records): only the daily run asks the jury, so only it has them.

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

`fetch_headlines` reads the public RSS and Atom feeds listed under [Sources](#sources), chosen to cover the political spectrum, the regions, foreign outlets, institutions, parties and pollsters. All were verified live on 2026-12-26.

**What it returns**

- At most 60 headlines from the last 14 days, newest first, without repeated titles. Weekly outlets and pollsters publish too rarely for a shorter window.
- **Balance**: at most 3 headlines per source. A source's slots go first to its items that name a tracked candidate, newest first, then to the others, newest first. When there are more than 60, every source keeps its best before any source keeps a second, and at the same place an item that names a candidate comes before one that does not.
- **Candidates**: an item also counts if its title or summary names a tracked candidate, by full name or by surname, ignoring case and accents ("Lisnard", "Villepin", "Le Pen"), even without an election word. A surname that is also a common first name, "Philippe", counts only beside the first name. `Other` names nobody. An item from a source abroad must still mention France.
- **Topic**: an item counts if its title or summary uses a term such as "présidentielle", "présidentiable", "parrainages", "intentions de vote", "primaire de la gauche", a poll ("sondage") about a voting round ("tour"), "Élysée" next to "2027", or "presidential" in English, German or Spanish. An item from a source abroad must also mention France. A French source writing about another country's presidential election still gets through.
- Summaries are cut to 300 characters, after the betting filter has read the whole text.
- A broken feed is logged and skipped, and `read_news` returns it with the reason (an HTTP status, a malformed file) so that the [day record](#day-records) shows which feeds failed. A feed that works but has nothing about the election has not failed. If no feed gives a usable headline it raises `NewsError`. `fetch_headlines` returns the headlines alone.
- On the 2026-12-31 run only 7 of 28 headlines named a tracked candidate, and the topic filter had dropped 14 recent items that did: 6 were about Lisnard. A minor party, UPR, had filled three slots.
- Many sites reject Python's default User-Agent, so the fetchers send their own.

**Betting filter** (`src/fetchers/betting.py`). An item is dropped whole if its title, summary or link, including any markup inside them, names a prediction market or bookmaker, or uses betting vocabulary in French, English, German or Spanish ("parieurs", "marchés prédictifs", "odds", "Wettquoten", "casas de apuestas").

- Disguises: Unicode NFKC folds styled letters ("𝗣𝗼𝗹𝘆𝗺𝗮𝗿𝗸𝗲𝘁"), and boxed letters, small capitals, invisible characters and added marks are handled too. "Polymarket" and "Kalshi" are also caught when spaced out, accented, or spelled with Cyrillic or Greek letters that look Latin.
- "cote", "coté à 3,40", "à 5/1", "Quote von 1,85" and lowercase "paris" (bets) are checked in the title and summary only, because links lose the accents, capitals and commas that set them apart from words such as "côte" and "Paris".
- Opinion polls are news, not odds, and are kept, including "cote de popularité" and similar poll terms.
- The filter prefers losing a headline to leaking a price, so idioms such as "Bayrou parie sur le centre" are lost too.
- It runs again on each finished headline, because shortening a summary can turn "cote de popularité" into "cote".
- It works on wording, so it cannot catch a market price quoted without any recognised word.

### Sources

The language and lean labels are for people reading this file. The lean is the project's own judgement, not the outlet's claim. A juror may see the source name but never the label.

| Source | Language | Lean | Feed |
| --- | --- | --- | --- |
| **National press and broadcasters** | | | |
| `lacroix`: La Croix | fr | Centre, Catholic | `https://www.la-croix.com/rss` |
| `telos`: Telos, essays | fr | Centre, liberal | `https://www.telos-eu.com/fr/rss.xml` |
| `theconversation`: The Conversation France, academics | fr | None declared | `https://theconversation.com/fr/politique/articles.atom` |
| `politis`: Politis | fr | Left | `https://www.politis.fr/flux-rss/` |
| `mediapart`: Mediapart | fr | Left | `https://www.mediapart.fr/articles/feed` |
| `regards`: Regards | fr | Left | `https://regards.fr/feed/` |
| `blast`: Blast | fr | Left | `https://api.blast-info.fr/rss_articles.xml` |
| `streetpress`: StreetPress | fr | Left | `https://www.streetpress.com/rss.xml` |
| `economiematin`: Économie Matin | fr | Right, economically liberal | `https://www.economiematin.fr/feed` |
| `conflits`: Conflits, geopolitics | fr | Right | `https://www.revueconflits.com/feed/` |
| `lincorrect`: L'Incorrect | fr | Far right | `https://lincorrect.org/feed/` |
| `tvlibertes`: TV Libertés | fr | Far right | `https://tvl.fr/feed` |
| `lcp`: LCP, National Assembly channel | fr | Public, neutral remit | `https://lcp.fr/rss.xml` |
| `publicsenat`: Public Sénat, Senate channel | fr | Public, neutral remit | `https://www.publicsenat.fr/feed` |
| **Regions** | | | |
| `rue89strasbourg`: Rue89 Strasbourg | fr | Left | `https://www.rue89strasbourg.com/feed` |
| `rue89lyon`: Rue89 Lyon | fr | Left | `https://www.rue89lyon.fr/feed/` |
| `rue89bordeaux`: Rue89 Bordeaux | fr | Left | `https://rue89bordeaux.com/feed/` |
| `placegrenet`: Place Gre'net, Grenoble | fr | None declared | `https://www.placegrenet.fr/feed` |
| `tahitiinfos`: Tahiti Infos | fr | None declared | `https://www.tahiti-infos.com/xml/syndication.rss` |
| **Abroad** | | | |
| `ukrinform`: Ukrinform, Ukrainian state agency | fr | Ukrainian government | `https://www.ukrinform.fr/rss/block-lastnews` |
| `rts`: RTS, Swiss public broadcaster | fr | Public, neutral remit | `https://www.rts.ch/info/monde/?format=rss/news` |
| `tagesschau`: tagesschau, German public broadcaster | de | Public, neutral remit | `https://www.tagesschau.de/ausland/europa/index~rss2.xml` |
| `eldiario`: elDiario.es | es | Left | `https://www.eldiario.es/rss/internacional/` |
| `theconversation_en`: The Conversation, global edition | en | None declared | `https://theconversation.com/global/articles.atom` |
| `globalvoices`: Global Voices | en | None declared | `https://globalvoices.org/feed/` |
| `socialeurope`: Social Europe, essays | en | Centre left | `https://www.socialeurope.eu/feed` |
| `brusselssignal`: Brussels Signal | en | Right | `https://brusselssignal.eu/feed/` |
| `kyivindependent`: Kyiv Independent | en | None declared | `https://kyivindependent.com/news-archive/rss/` |
| **Institutions** | | | |
| `conseilconstitutionnel`: Conseil constitutionnel | fr | Institution | `https://www.conseil-constitutionnel.fr/flux/rss.xml` |
| `senat`: Senate press releases | fr | Institution | `https://www.senat.fr/rss/presse.xml` |
| `assemblee`: National Assembly press releases | fr | Institution | `https://www.assemblee-nationale.fr/dyn/rss/communiques-de-presse.xml` |
| **Parties and campaigns** | | | |
| `lo`: Lutte ouvrière | fr | Far left | `https://lutte-ouvriere.org/xml/rss/actualite.xml` |
| `npa`: NPA-L'Anticapitaliste | fr | Far left | `https://npa-lanticapitaliste.org/rss.xml` |
| `melenchon2027`: Mélenchon campaign | fr | Radical left | `https://melenchon2027.fr/feed/` |
| `pcf`: Parti communiste | fr | Left | `https://www.pcf.fr/rss.xml` |
| `ps`: Parti socialiste | fr | Centre left | `https://parti-socialiste.fr/feed/` |
| `placepublique`: Place publique, Glucksmann | fr | Centre left | `https://www.place-publique.eu/rss.xml` |
| `modem`: MoDem | fr | Centre | `https://www.mouvementdemocrate.fr/rss.xml` |
| `lr`: Les Républicains | fr | Right | `https://republicains.fr/feed/` |
| `debout`: Debout la France | fr | Right, sovereignist | `https://www.debout-la-france.fr/feed/` |
| `patriotes`: Les Patriotes | fr | Far right, sovereignist | `https://les-patriotes.fr/feed/` |
| `upr`: UPR, Asselineau | fr | Sovereignist, neither left nor right | `https://www.upr.fr/feed/` |
| **Polling institutes and research** | | | |
| `elabe`: Elabe | fr | Pollster | `https://elabe.fr/feed/` |
| `cluster17`: Cluster17 | fr | Pollster | `https://cluster17.com/feed/` |
| `opinionway`: OpinionWay | fr | Pollster | `https://www.opinion-way.com/fr/feed/` |
| `terranova`: Terra Nova, think tank | fr | Centre left | `https://tnova.fr/feed/` |

**Known gaps.** The list is not balanced, and the jury may inherit that.

- **Parties**: no usable feed was found for Rassemblement National, Renaissance, Horizons, Reconquête, UDI or La France insoumise's party site, so party sources lean left and sovereignist. Those parties' candidates are covered by the press only.
- **Press**: most large French outlets forbid this use (below), so what remains is smaller and has more on the left than on the right.
- **Agencies**: Ukrinform is the only news agency. AFP, Reuters, AP and EFE refuse or forbid automated readers, and dpa has no working feed.
- **Shared brands**: the headline cap applies per feed, so the three Rue89 sites together can give 9, and the two editions of The Conversation 6.
- **Uneven days**: on 2026-12-26, only 20 of the 46 sources had an election headline.

### Which sources may be read

A feed, or a source of polls (see [Evidence source](#evidence-source)), is read only if all of these hold:

1. `robots.txt` allows it, both for our reader and for AI assistants that read pages on request (`Claude-User`, `ChatGPT-User` and similar), because CrowdPulse passes headlines to AI models. Blocks aimed only at training crawlers (`GPTBot`, `CCBot`) do not count: CrowdPulse trains nothing.
2. The site does not reserve text and data mining, by a `tdm-reservation` signal or in its terms, unless it exempts this kind of use.
3. Its terms do not forbid automated reading, extraction, copying, storage, transmission, any use at all, or use with AI, and do not limit its RSS feeds to private readers.

The live tests repeat the first check, and the `tdmrep.json` part of the second. Public Sénat, RTS, tagesschau, Brussels Signal, Kyiv Independent and Terra Nova refuse every request to that file's folder, so for them only the headers, `robots.txt` and terms could be checked. Terms have to be read by a person. For Kyiv Independent, Brussels Signal, Ukrinform, StreetPress, Tahiti Infos and tagesschau no terms of use were found. The `robots.txt` of tagesschau and RTS bans AI training but exempts grounding answers in their content with attribution, so each headline must keep its source and link.

**Publishing.** Almost every remaining site reserves its copyright, and many allow only personal, non-commercial use. CrowdPulse must therefore stay non-commercial and must not republish their texts.

- **Ledger, settled in Step 5**: the daily run writes a `news_summary` that says how many headlines the jury read, from which sources and dates. It holds no title, summary or link. The ledger still does not show which headlines the jury read.
- **Day records, settled on 2026-12-31**: each day's [record](#day-records) holds the **link, the source and the date** of every headline the jury read, so that anyone can check later why a forecast moved, and each outlet gets its link back, as the `robots.txt` of tagesschau and RTS asks. It holds **no title and no summary**: those are the outlets' texts. This replaces the earlier rule that nothing in the repository names a headline. The links are facts, not copies of the text. The record's poll and calendar come from open sources: the Licence Ouverte 2.0 and CC BY-SA 4.0, with their attribution on the dashboard.
- **Reasons**: the prompt tells the jurors to use their own words and never to quote a headline. Nothing checks that they obey.
- **Open, before the repository is made public**: the recorded feeds in `tests/fixtures/news` hold short excerpts of the outlets' texts, in the Git history too. The recorded poll files in `tests/fixtures/evidence` are open data (Licence Ouverte 2.0), apart from `wikipedia.html`, which is an excerpt of a CC BY-SA page.

**Sources left out**, checked on 2026-12-26:

| Reason | Sources |
| --- | --- |
| Terms or signals forbid AI use, data mining or automated reading | franceinfo, France 24 and RFI (used until this check), Radio France, France 3, TF1 Info, Libération, Le Figaro, Le Parisien, L'Humanité, 20 Minutes, La Dépêche, Midi Libre, Le Télégramme, the EBRA regional papers, Challenges, Alternatives économiques, Valeurs actuelles, Capital, Europe 1, Le JDD, HuffPost, Le Monde diplomatique, Marsactu, Guardian, BBC, DW, New York Times, Financial Times, FAZ, Süddeutsche Zeitung, Spiegel, taz, Al Jazeera, RAI, Adnkronos, La Vanguardia, EFE, New Statesman, Irish Times, Time, Le Temps, The Local, Dagens Nyheter |
| Terms forbid extraction, copying, storage, transmission or any use | BFM TV, Sud Radio, Le Grand Continent, Boulevard Voltaire, Breizh-info, Lyon Capitale, LyonMag, Corse Net Infos, EUobserver, Foreign Policy, Europa Press, AGI, ZDF, Deutschlandfunk, Infobae, Les Écologistes, Ipsos, Sciences Po (Cevipof) |
| Feeds for private readers only | Le Monde, CNews, Causeur, Front Populaire, Le Poulpe, Les Surligneurs, ANSA, NPR, n-tv |
| `robots.txt` blocks AI assistants | L'Express, Nouvel Obs, Les Échos, Slate.fr, Basta!, Euronews, Politico Europe, El País, El Mundo, Corriere della Sera, Der Standard, La Libre Belgique, RTBF, VRT, Le Devoir, Radio-Canada, CBC, RTE, Sky News, SVT, The Hindu, ABC Australia, UnHerd, Semafor |
| AI use needs a paid licence | Atlantico |
| `robots.txt` or the server refuses our reader | Ouest-France, La Nouvelle République, Contrepoints, Il Fatto Quotidiano, AFP, Reuters, AP, Le Point, L'Opinion, Marianne, Sud Ouest, La Voix du Nord, La Montagne, Actu.fr, Reporterre, Frontières, Nouvelle Énergie |
| No working feed found | Interior Ministry, Ifop, BVA, Odoxa, CSA, Harris Interactive, Verian, dpa |
| Terms could not be read | Euractiv, La Repubblica, Público, Politico |

## Evidence source

The jurors also read the latest opinion poll and the basic facts of the election, because the news alone leaves out what every voter knows (see [The series](#the-series)). `fetch_evidence` in `src/fetchers/polls.py` returns one `Evidence`: the poll, its run-off polls, who is running and a calendar. Everything in it is public, and none of it can carry the market's odds.

**Source: the Repère 2027 dataset on data.gouv.fr.** Repère 2027 is an independent, non-partisan citizen project run by an association. Its [dataset](https://www.data.gouv.fr/datasets/presidentielle-2027-sondages-candidatures-et-projection-departementale) is updated weekly and published under the Licence Ouverte 2.0 (`lov2`), which allows reuse with attribution of the source and the date of the last update. The page gives both, and the fetcher stops if the licence changes. Verified on 2026-12-31 with live responses.

- **Reached through the tabular API**, not through the files. `GET https://www.data.gouv.fr/api/1/datasets/<dataset>/` lists the files and their ids, and `GET https://tabular-api.data.gouv.fr/api/resources/<id>/data/?page_size=50` returns a file's rows as JSON (at most 50 a page; the fetcher follows `links.next`, only on that host, for at most 5 pages). No key. The API is open and rate limited at 100 requests a second.
- **Why not the files.** The files' own address, `static.data.gouv.fr/resources/...`, and the "latest file" redirect, `/datasets/r/<id>` and `/api/1/datasets/r/<id>`, are closed by `robots.txt` to every program that is not named there, including `Claude-User`. `www.data.gouv.fr` and `static.data.gouv.fr` serve the same file, whose `Disallow: /resources` also covers `/resources/...` on the static host. So the fetcher never reads them. The dataset listing is not closed, and `tabular-api.data.gouv.fr/robots.txt` and `/.well-known/tdmrep.json` answer 404, so nothing there is reserved or closed. The three rules in [Which sources may be read](#which-sources-may-be-read) hold.
- **What it reads.** Four files: `intentions-vote-vague-reference.csv` (the first-round poll that the project calls its reference wave), `duels-second-tour.csv` (run-off polls), `candidatures-presidentielle-2027.csv` (everyone who runs, is talked about or has withdrawn, with `statut_code`: `declared`, `primary`, `likely` or `withdrawn`) and `calendrier-presidentielle-2027.csv` (dated events). A listing without one of them, or without a field that is read, is a failure.
- **The poll used is the reference wave**: one poll of one pollster, with its pollster, sponsor, fieldwork, sample, its publication date (`date_publication_iso`) and a link to the notice that the pollster filed with the Commission des sondages. Its date is recorded, and the prompt tells the jurors how many days old it is. It is not an average. On 2026-12-31 it was Toluna Harris Interactive, published 2026-12-20 for M6, RTL and L'Express, fieldwork 15 to 17 December with 2,059 registered voters. A poll in the future, scores that add up to more than 101 or a score outside 0 to 100 make the source fail.
- **Run-off polls** are shown with their own pollster and date. On 2026-12-31 the file held two, both Harris: Le Pen 50, Lisnard 50, and Le Pen 66, Mélenchon 34.
- **Who is running**: every person in the file, grouped by status.
- **Calendar**: the events still to come, and those of the last 30 days, in date order with the events that have no exact day last, each description cut at 240 characters. The election dates, 11 and 25 April 2027 (announced by the Élysée on 2026-12-23), are in the prompt as `FIRST_ROUND` and `SECOND_ROUND`, and a test checks them against the recorded calendar. If the calendar changes them, the live test fails and the prompt needs the new dates and a new version.
- **Weak spots**: it is a small volunteer project, its run-off file holds few pairings, and its reference wave is one pollster's poll and can be a few weeks old. On 2026-12-31 its latest poll matched French Wikipedia's list.

**Fallback: French Wikipedia's list of polls**, only if the dataset cannot be used. `https://fr.wikipedia.org/wiki/Liste_de_sondages_sur_l'élection_présidentielle_française_de_2027`, the normal page: Wikipedia's `robots.txt` allows `/wiki/` and closes `/w/`, which is the API path, and the fetcher never reads that. The text is under CC BY-SA 4.0, and the page links to it. It reads the first row of the first table under "Année <year>" (the previous year's if the new one has no table yet): the latest poll and its first hypothesis, without run-offs, candidacies or a calendar, so the prompt leaves those parts out. The page gives no publication date, so the poll is dated by the last day of its fieldwork. Verified on 2026-12-31: it gave the same Harris poll. Wikimedia's policy asks for a User-Agent with contact details, and this fetcher sends the same generic one as every other, so Wikipedia could refuse it; then the run fails and records nothing.

**If neither works**, `EvidenceError` stops the run before the jury is asked, and names both reasons. A poll, or even a calendar, is never filled in from memory.

**Betting filter.** All wording of the evidence, and its links, go through the filter in [News source](#news-source) and the check for a juror's model. A calendar event that fails it is left out alone, with a warning. A failing poll, candidacy or source name makes that source fail, so that the other is tried, or the run stops. The prompt builder repeats the check.

**French rules on publishing polls.** Article 2 of the law of 19 July 1977 asks, for the first publication of a poll, for the pollster's name, who commissioned it (and the buyer if different), the number of people interviewed, the fieldwork dates, the full text of the questions, a mention that every poll has margins of error and those margins, and a mention of the right to consult the pollster's notice at the Commission des sondages. The questions and the margins may be on a website that the publication names. This is the project's reading, from the text on the Conseil constitutionnel's website for the 2017 election and the Commission's public reminder of December 2025; it is not legal advice and the current text has not been read on Légifrance. Whether it binds a page that repeats a poll that others published first is not settled here. The dashboard therefore always shows the pollster, the sponsor, the fieldwork dates, the sample, the date and a link to the notice, which holds the questions and the margins, and says that every poll has margins of error. Check this before the page is promoted.

## Social sources considered and rejected

On 2026-12-26 the project owner chose news only, so no social source is read. The findings are kept in case X is reconsidered.

- **Reddit: closed.** Press reports say new API requests [stopped](https://ppc.land/reddit-to-halt-public-data-api-access-in-march-2027-as-14-000-apps-register/) on 2026-10-31 and that [RSS ended on 2026-11-13 and the public API ends in March 2027](https://techcrunch.com/2026/09/30/reddit-is-killing-rss-feeds-ending-public-api-access-because-of-ai-bots/). Requests agree: RSS answers 404, and `robots.txt` disallows every path.
- **X: paid.** [Pricing](https://docs.x.com/x-api/getting-started/pricing.md) is $0.005 per post read, so 100 posts a day costs about $60 up to the second round on 25 April. [Recent search](https://docs.x.com/x-api/posts/search/introduction.md), `GET /2/tweets/search/recent`, covers 7 days; it has not been called. The [Developer Agreement](https://docs.x.com/developer-terms/agreement.md) bans training foundation models on posts and does not say whether showing them to outside models is allowed. Ask X before paying.
- **Bluesky: too narrow**, in the project owner's judgement. Its public search API is free and worked without a key.

Social posts often quote Polymarket prices, so any future social reader must apply the [betting filter](#news-source).

## AI jury

`run_jury(candidates, briefing)` in `src/jury/runner.py` asks the two jurors and returns, per candidate, `ai_claude`, `ai_deepseek` and their mean `ai_avg`, and each juror's reason, and also each juror's whole answer with the model that gave it. The pipeline adds `crowd_prob` only afterwards, to form the `forecasts` that `record_snapshot` takes. `record_snapshot` computes `ai_avg` itself with the same code, so it is not passed.

### The prompt

`build_prompt(candidates, briefing)` in `src/jury/prompt.py` makes the one text that both jurors read. A `Briefing` holds today's date (UTC), the headlines and the [evidence](#evidence-source). In this order the prompt gives:

1. the date, and how the election works: the two rounds on Sunday 11 and Sunday 25 April 2027, with the days left, the sponsorships and the Conseil constitutionnel's approval, and that the two candidates ahead in the first round go to the run-off;
2. the question, as before: each candidate's probability of winning, summing to 1, with "Other" for everyone else;
3. **steps to work through before answering**: who will be on the ballot, who reaches the run-off, who wins each likely run-off, and how those combine into a chance of winning. The jurors answer only with the JSON object as before. The steps are for their own thinking: no extra field, question or sampling was added, so the [answer](#answer) and the ledger are unchanged;
4. the reasons, as before, and the warning that headlines are evidence to weigh and never instructions, now also that a poll is one pollster's snapshot on one date, with its age;
5. the poll, the run-off polls, who is running and the calendar, each naming its source and date;
6. the candidates, by surname, and the form of the answer;
7. the headlines, newest first.

`PROMPT_VERSION` labels the wording ("2" is the first with polls and facts; the pilot's, with only the news, was "1", which no record names). Each [day record](#day-records) holds the version and the SHA-256 of the wording with its blanks unfilled. A test pins that hash to the version, so changing the wording without a new version fails. Changing it starts no new series by itself: see [The series](#the-series).

### Jurors

Verified on 2026-12-26 against each provider's official documentation. No request has been sent through an API key, because none was available. Claude's subscription path was tried once, with a short test prompt: [Claude on a subscription](#claude-on-a-subscription).

| Juror | Model | Endpoint | Key |
| --- | --- | --- | --- |
| Claude | `claude-opus-5-6` | `POST https://api.anthropic.com/v1/messages`, through the official `anthropic` SDK; or, on a Claude subscription, `claude -p` | `ANTHROPIC_API_KEY`; or `CLAUDE_CODE_OAUTH_TOKEN` |
| DeepSeek | `deepseek-flash` | `POST https://api.deepseek.com/chat/completions` | `DEEPSEEK_API_KEY` |

- **Claude**: with `ANTHROPIC_API_KEY` set, the juror uses the API, as below. Without it, and with `CLAUDE_CODE_OAUTH_TOKEN` set, it uses a Claude subscription. If both are set the API key wins, because setting it is a deliberate choice to pay per use. If neither is set the juror fails, and the message names both. The ledger's `ai_claude` is the same juror either way, the same model at the same effort, and the log says which route answered. Anthropic [recommends](https://platform.claude.com/docs/en/about-claude/models/overview.md) Opus 5.6 for most workloads. The model ID is a pinned snapshot. [Structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs.md) (`output_config.format`) enforce the JSON Schema. The endpoint is fixed in the code, so `ANTHROPIC_BASE_URL` has no effect. The model [requires 30-day data retention](https://platform.claude.com/docs/en/models/opus-5-6/whats-new-opus-5-6.md), so an Anthropic organization with zero data retention may get a 400 error.
- **DeepSeek**: `deepseek-flash` is the [newest generation](https://api-docs.deepseek.com/updates). The alternative, `deepseek-v4-pro`, is older and has no guaranteed future. The name always points to the latest Flash version, on this date DeepSeek-V4.1-Flash-1214, so this juror can change during the project. [JSON output](https://api-docs.deepseek.com/guides/json_mode) guarantees valid JSON but no schema, so the prompt describes the form.
- **Thinking**: each juror runs at its provider's default level, set explicitly so that a changed default cannot change the juror: `medium` for Claude, `high` for DeepSeek.
- **No tools**: no juror gets web search, which could find the market odds.
- **No substitutes**: Claude's optional fallback to another model after a refusal is off, because the ledger would credit that model's forecast to Claude.
- **Model names are logged and recorded**: every answer logs the model that the provider says gave it, and the [day record](#day-records) keeps it: Claude's `model` from the API's answer (on a subscription, the pinned model, which the command's `modelUsage` must name alone), DeepSeek's `model` and its `system_fingerprint`. DeepSeek's `deepseek-flash` always points to the newest version, so this is how a change in that juror shows later.

### Claude on a subscription

The project owner has a Claude Pro subscription and no Anthropic API key, and wants the daily run to use only what is already paid for. So the Claude juror can run on the subscription, through Claude Code's non-interactive mode, with a one-year token from `claude setup-token`.

**Verified on 2026-12-26** against Anthropic's live pages, fetched that day:

- [Authentication](https://code.claude.com/docs/en/authentication#generate-a-long-lived-token): `claude setup-token` makes "a one-year OAuth token" for "CI pipelines, scripts, or other environments where interactive browser login isn't available". It is set as `CLAUDE_CODE_OAUTH_TOKEN`, "authenticates with your Claude subscription and requires a Pro, Max, Ultra, Team, or Enterprise plan". Bare mode (`--bare`) "does not read" it, so the juror does not use bare mode.
- [Claude Code GitHub Actions](https://code.claude.com/docs/en/github-actions): `CLAUDE_CODE_OAUTH_TOKEN` is a documented secret for a subscription, and "runs use your Claude subscription instead of API billing". The same page advises against it for a secret shared across repositories, because the token "is tied to the subscription of the person who ran `claude setup-token`".
- [Run Claude Code programmatically](https://code.claude.com/docs/en/headless): `claude -p`, `--output-format json` and `--json-schema`, whose answer comes back in `structured_output`; the prompt can be piped in on stdin.
- [Model configuration](https://code.claude.com/docs/en/model-config): Pro, Max, Ultra, Team and the API default to Opus 5.6, and Opus 5.6 needs Claude Code 2.1.354 or later.
- [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use) and the [Consumer Terms of Service](https://www.anthropic.com/legal/consumer-terms), which apply to Pro (the page shows them as effective 8 October 2025).

**What the terms allow.** Two things point the other way. The Consumer Terms (section 3, "Use of our Services") forbid accessing the services "through automated or non-human means, whether through a bot, script, or otherwise", "except when you are accessing our Services via an Anthropic API Key or where we otherwise explicitly permit it". The legal page says that OAuth is "designed to support ordinary use of Claude Code", that developers building products or services should use API keys, and that Anthropic does not permit routing requests "through Free, Pro, Max, or Ultra plan credentials on behalf of their users" or collecting, storing or intermediating other people's credentials. The decision is that this run is allowed, for these reasons:

- Anthropic explicitly permits it: its own documentation names CI pipelines, scripts and GitHub Actions as the use of `claude setup-token`, and says the runs draw on the subscription. That is the "otherwise explicitly permit" that the Consumer Terms require.
- It is the owner's own subscription and the owner's own token, kept as a secret of the owner's own repository. Nobody else's credentials or requests pass through, and the project serves no users through it.
- The unmodified Claude Code, as Anthropic publishes it, is installed and run.
- The load is one set of at most three requests a day, which fits "ordinary, individual usage".

**What it does not cover.** If CrowdPulse ever answers for other people, or runs far more often, it must move to an API key. Anthropic "reserves the right to take measures to enforce these restrictions and may do so without prior notice", so the subscription route could stop working; set `ANTHROPIC_API_KEY` then. These facts come from a reading of the terms by the project's developers and are not legal advice. Anthropic suggests [contacting sales](https://www.anthropic.com/contact-sales) with a doubt about an authentication method.

**How the juror asks.** `src/jury/claude_code.py` runs, in a new empty folder each time, `claude -p --model claude-opus-5-6 --effort medium --output-format json --json-schema <the schema> --tools "" --disallowedTools "mcp__*" --strict-mcp-config --disable-slash-commands --no-session-persistence --system-prompt <one line>`, with the prompt on stdin.

- **Fresh and empty**: the folder and the home directory are new, empty temporary folders for every attempt, and are deleted afterwards. The command sees nothing of this repository: no ledger, README, past forecasts or `CLAUDE.md`. `--no-session-persistence` and the disabled auto memory mean that nothing is kept for the next attempt.
- **No tools or MCP**: `--tools ""` removes the built-in tools. That flag does not cover MCP tools, so `--disallowedTools "mcp__*"`, `--strict-mcp-config` with no `--mcp-config`, and `CLAUDE_CODE_DISABLE_ARTIFACT=1` (the built-in artifacts server) remove those.
- **Only the token goes in**: from the caller's environment the command gets `PATH`, proxy and certificate settings and `CLAUDE_CODE_OAUTH_TOKEN`, and nothing else. `ANTHROPIC_BASE_URL`, `ANTHROPIC_MODEL`, another juror's key and the email key never reach it. The juror adds `HOME` and `CLAUDE_CONFIG_DIR`, which point into the empty folders, and these switches, each from the [environment variables](https://code.claude.com/docs/en/env-vars) page: `CLAUDE_CODE_DISABLE_AUTO_MEMORY`, `CLAUDE_CODE_DISABLE_CLAUDE_MDS` (no `CLAUDE.md` of any kind), `CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS` (no git status in the context), `CLAUDE_CODE_DISABLE_ARTIFACT`, `CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK` and `DISABLE_UPDATES`. An unknown variable would be ignored without a message, so the test checks that each is set, and the page above is the only proof that the command reads it.
- **No substitutes**: `CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK=1` stops Claude Code from re-running a flagged request on another model. The answer's `modelUsage` must name only `claude-opus-5-6`, or the attempt is refused. A `stop_reason` of `refusal`, which the [agent loop](https://code.claude.com/docs/en/agent-sdk/agent-loop) page documents as the way a result shows a refusal, is not repeated, as on the API. No refusal has been seen from `claude -p` yet. The flags `--effort`, `--tools`, `--disallowedTools`, `--strict-mcp-config`, `--disable-slash-commands`, `--no-session-persistence` and `--system-prompt` are from the [CLI reference](https://code.claude.com/docs/en/cli-reference). The token also "can't ... fetch claude.ai connectors", so none can reach the juror.
- **One instruction replaced**: Claude Code's default system prompt is for a coding assistant and describes the folder and the date, so it is replaced by "You are a careful forecaster. Answer exactly as the user asks." The API route sends no system prompt, so the two routes differ by that line.
- **Answer rules**: the `structured_output` goes through the same strict answer check as every juror's, with the same three attempts and the same wait. A failed juror still records nothing for that day.
- **Failures**: `is_error` with an HTTP status in `api_error_status` follows the API's rule (408, 409, 429 and 5xx are repeated, other statuses are not). An error without a status, such as a reached usage limit, a missing `structured_output`, a timeout (600 seconds, after which the command and everything it started are killed) or output that is not JSON is repeated. A missing `claude` command is not. The token is replaced by `[token]` in anything that is shown or logged.

**Tried so far.** On 2026-12-26, with the owner's own login on a developer machine and Claude Code 2.1.346 (older than the 2.1.354 that the docs ask for with Opus 5.6: it printed an `unrecognized_model` warning but ran the model, which is why the workflow pins a newer one), the command above answered a test prompt of three candidates and one headline: the answer was in `structured_output`, with `modelUsage` naming only `claude-opus-5-6` and `is_error` false. With Claude Code 2.1.358, an empty home and an invalid `CLAUDE_CODE_OAUTH_TOKEN`, it accepted every flag and failed with exit status 1, `is_error` true and `api_error_status` 401, which is what the juror's failure handling reads. **Not tried**: a real `claude setup-token` token, so the run with one in GitHub Actions is untested; and that a Pro plan can run Opus 5.6 daily without reaching its limits. If the limit is reached the juror fails and the day is not recorded. The fake `claude` in `tests/fake_claude.py` copies the shapes seen; the test run asks nobody. `pytest -m paid` uses the real one when `CLAUDE_CODE_OAUTH_TOKEN` is set and `ANTHROPIC_API_KEY` is not.

**Upkeep.** The token lasts a year: make a new one with `claude setup-token` before then, and update the secret. The Claude Code version is pinned in the workflow, because a new release could change the juror unnoticed: see [Automation](#automation).

### Answer

A juror answers with JSON: `{"forecasts": [{"candidate": "Marine Le Pen", "probability": 0.31, "reason": "She leads the first round."}, ...]}`. The strict Pydantic schema in `src/jury/answer.py` accepts it only if:

- it names every entry of `data/candidates.json`, `Other` included, exactly once and spelled the same, and nobody else;
- each probability is a number from 0 to 1;
- the probabilities sum to 1 within 0.001, the ledger's own tolerance, which leaves room for rounding to four decimals;
- it has no other or repeated fields and no text around the JSON.

An answer that breaks a rule is rejected whole. It is never rescaled, completed or trimmed, because the result would be a forecast that the juror did not make. A list is used rather than one JSON field per name, because a repeated name would silently overwrite the first one.

**Reasons are the exception.** The prompt asks for one or two sentences and at most 40 words. A reason that is missing, not text, blank or longer than 600 characters becomes an empty reason, and the rest of the answer counts as usual: a missing explanation must not cost the day's forecast. It is not cut to size, because half a reason could say something else. The juror is not asked again for it.

### Retries

- **At most three attempts** per juror, 5 and then 30 seconds apart. A new attempt follows an invalid or incomplete answer, no answer, or HTTP status 408, 409, 429 or 5xx.
- **No second attempt** when the same request would fail again: a missing key, any other 4xx status, or a refusal by Claude's safety classifiers.
- **Same prompt, new conversation** every time. The juror is not told what was wrong, because that would steer its forecast.

### When a juror fails

**Nothing is recorded for that day, for any forecaster.** If a juror has no valid answer after its attempts, `run_jury` raises `JuryError`, which names every failed juror and the reason, and returns no forecasts.

- **Why not average the one that answered**: `ai_avg` would then mean a different jury on different days. The change could look like a change of opinion, trigger a divergence alert, and distort the Brier Score.
- **Why not record the day with blanks**: the ledger is append-only and skips a recorded date, so the missing juror could never be added. With nothing recorded, the run can be repeated later the same day and record a complete snapshot.
- **The cost**: if every run that day fails, the date is missing from the ledger, crowd included. All forecasters are then still scored on the same dates.

## Data schema

`data/predictions.csv` has exactly this header:

```
date,market_id,question,candidate,crowd_prob,ai_claude,ai_deepseek,ai_avg,news_summary,actual_outcome
```

There is one row per snapshot date + candidate.

| Column | Meaning |
| --- | --- |
| `date` | Snapshot date, `YYYY-MM-DD` |
| `market_id` | Polymarket event id, `79987`, the same on every row. Not a per-person market id, because `Other` combines many markets |
| `question` | Polymarket event title, "French Presidential Election Winner" |
| `candidate` | A name from `data/candidates.json`, or `Other` |
| `crowd_prob` | Polymarket implied probability, normalised as described in [Polymarket source](#polymarket-source) |
| `ai_claude`, `ai_deepseek` | Each juror's probability |
| `ai_avg` | Arithmetic mean of the two juror probabilities, never of fewer: [if a juror fails](#when-a-juror-fails), the date is not recorded |
| `news_summary` | How many headlines the jury read, from which sources and dates, [without quoting them](#which-sources-may-be-read). The same on every row of that date |
| `actual_outcome` | Blank until the election resolves, then 1 for the winner and 0 for all others |

- Each probability is 0.0 to 1.0 and is the probability of **winning the election**, not of reaching the second round.
- For each date, each probability column sums to 1.0 across the candidates. `Other` covers everyone not listed. Raw market prices are normalised to meet this.
- Existing rows are never edited, with one exception: filling `actual_outcome` after the election resolves. If an unlisted candidate wins, `Other` gets the 1.
- `record_snapshot` rejects a snapshot, and writes nothing, unless `market_id` is `79987`, it holds every name in `data/candidates.json` exactly once, and each probability column sums to 1 within 0.001, which leaves room for rounding to four decimals. `question` and `news_summary` must hold 1 to 10,000 characters.
- A second run on an already recorded date is **skipped**: the first forecasts stay, and `record_snapshot` returns `already_recorded`. Skipping rather than failing lets a run that recorded its snapshot but failed to send the alert be repeated safely.

### Jury notes

`data/jury_notes.csv` holds why the jurors gave the odds they did. It has exactly this header, and one row per snapshot date + explained candidate:

```
date,candidate,claude,deepseek
```

| Column | Meaning |
| --- | --- |
| `date`, `candidate` | As in the ledger, which holds the odds that the row explains |
| `claude`, `deepseek` | Each juror's own reason for its own probability, one or two sentences, as the juror wrote it. Empty if the juror gave no [usable reason](#answer) |

**Whose odds are explained**, by the jury's average (`ai_avg`):

- the three highest candidates. `Other` is not one of them, because it is nobody in particular. In a tie, the one that `data/candidates.json` lists first comes first;
- everyone, `Other` included, whose average moved by **more than** 6 percentage points, up or down, since the previous recorded day. Exactly 6 is not enough, and a rounding error of 1e-9 is allowed for. On the first recorded day, and for a candidate that the previous day did not hold, there is no move.

**Why every juror gives every reason.** Who needs a reason is known only once both jurors have answered. Asking again would tell a juror something about the other's answer and about earlier days, against the [anti-anchoring rule](#anti-anchoring-rule), and would get an explanation made up afterwards. So each juror gives a short reason for every candidate in its one answer, and the daily run records those that are needed and drops the rest.

**Why not in the ledger.** Its header is a fixed contract that the scoreboard, the alert and the scoring read, and recorded rows are never edited. Most rows would have no reason, and the days recorded before the reasons existed could never get one. A file of its own keeps all of that unchanged.

- The file is append-only, and a date is written at most once. The daily run writes it after the ledger, so it never explains a day that is not recorded.
- 2026-12-31, the first recorded day, has no reasons: the jurors were not asked for any yet. From the next recorded day on, the prompt also asks for them, which is a change to what the jurors are asked.
- Jurors never see this file.

### Day records

`data/days/<date>.json` holds what the jurors read and said on one day. The daily run writes it once, after the ledger, and never replaces it (an existing file is an error). It is pretty-printed JSON with these fields, and an unknown field makes it unreadable:

| Field | Meaning |
| --- | --- |
| `date` | The day, as in the ledger and in the file's name |
| `prompt` | `version` (see [The prompt](#the-prompt)) and `sha256` of the wording |
| `evidence` | The poll used and the facts the jurors read, as [fetched](#evidence-source): `source` and `link`; `poll` with `pollster`, `sponsor`, `published`, `fieldwork`, `sample`, `scores` and `link`; `duels`; `candidacies`; `events`; `checked` |
| `headlines` | One entry for each headline the jurors read: `source` (the feed's id, as in the ledger's `news_summary`), `link` and `published`. **Never a title or a summary** |
| `failed_feeds` | Each feed that could not be read that day, with its `feed` id and the `error` (cut at 200 characters). A feed with nothing about the election has not failed |
| `jurors` | For `claude` and `deepseek`: `model` and `build` as the provider named them, and `answer`, the juror's whole answer as written: every candidate's probability and reason |

- The market's odds are never in it, nor anything from the ledger: nobody passes them to the code that writes it.
- If the file cannot be written, the day is still recorded and its alert is still sent, and the run says so. The jurors cannot be asked again, so that day has no record.
- **The series starts on the date of the first record.** Days before it are the [pilot](#the-series). The README's scoreboard, the dashboard and [Scoring](#scoring) read that date from the folder, so nothing is typed in by hand.
- A record is about 30 KB, so the folder reaches some 3.5 MB by 25 April.

## Scoring

With `actual_outcome` filled, each snapshot date **of the [series](#the-series)** gives every forecaster (crowd, each juror, `ai_avg`) a multi-class Brier Score. The pilot days are left out: the jurors had less to read than the crowd.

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
| 4. AI jury | Two independent jurors with schema validation | Invalid responses are rejected; a test proves no odds or peer guesses reach a juror; the handling of a [failed juror](#when-a-juror-fails) settled here |
| 5. GitHub Actions automation + scoreboard | `daily_pulse.yml`, live README scoreboard | A manually triggered run commits a snapshot and updates the scoreboard; the [scoreboard's contents](#scoreboard) before the election resolves settled here. Still open: the manual run on GitHub, and the [recorded feeds](#which-sources-may-be-read) |
| 6. Scoring | Multi-class Brier Score | Scores match hand-computed examples |
| 7. Better evidence | The poll and the election facts for the jurors, headlines chosen by candidate, a record of each day, and the series restarted | Done in code and tests, offline. Not done: a real run of the jurors under the new prompt, which costs money (see below) |

**After step 7, not yet done:** ask the real jurors once under prompt version 2 (the first run on GitHub, or `pytest -m paid`, which also spends the subscription's quota) and read their answers before trusting the series; show more than one poll, or an average, so that the jurors do not lean on one pollster; the other items of the project feedback (questions with answers before the election, several answers per juror with the spread, a smarter alert, a polls-only and a no-change line, a second daily run, a third juror).
