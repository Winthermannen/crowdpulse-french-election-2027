import { Figures, Note, Onward, Opening, Section } from "@/components/layout-parts";
import { DayBadge } from "@/components/pages/scoreboard-page";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Verdict } from "@/components/verdict";
import { UNCHECKED } from "@/components/words";
import { count, date, exact, listed, signed } from "@/lib/format";
import { site, to, type Day } from "@/lib/site";

/** One recorded day: each answer, the reasons kept and what the jurors read. */
export function DayPage({ day }: { day: Day }) {
  const at = site.days.indexOf(day);
  const [next, previous] = [site.days[at - 1], site.days[at + 1]];
  const explained = day.odds.filter(({ reasons }) => reasons);
  return (
    <>
      <Opening title={date(day.date)}>
        <DayBadge day={day} className="mt-6 h-7 text-base" />
        <Figures
          className="mt-8 text-foreground"
          items={[
            { label: "Mean gap, in points", value: day.mean_gap.toFixed(2) },
            {
              label: "At or past the alert line",
              value: `${day.diverging} of ${day.odds.length}`,
            },
          ]}
        />
      </Opening>

      <Section
        wide
        id="answers"
        title="The answers"
        intro="Each juror’s own answer, the jury’s average and the gap in percentage points."
      >
        <Table className="text-base">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              {["Candidate", "Crowd", "Claude", "DeepSeek", "AI jury", "Gap"].map((label, i) => (
                <TableHead
                  key={label}
                  scope="col"
                  className={i === 0 ? "pl-0" : "text-right last:pr-0"}
                >
                  {label}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {day.odds.map((odds) => (
              <TableRow key={odds.name} className="tabular-nums hover:bg-muted">
                <TableHead scope="row" className="h-12 pl-0 whitespace-normal sm:text-lg">
                  {odds.slug ? (
                    <a
                      href={to(`/candidates/${odds.slug}/`)}
                      className="hover:underline hover:underline-offset-4"
                    >
                      {odds.name}
                    </a>
                  ) : (
                    odds.name
                  )}
                </TableHead>
                {[odds.crowd, odds.claude, odds.deepseek, odds.jury].map((value, i) => (
                  <TableCell key={i} className="text-right">
                    {exact(value, 2)}
                  </TableCell>
                ))}
                <TableCell className="pr-0 text-right font-bold">{signed(odds.gap, 2)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>

      <Section
        id="reasons"
        title="The reasons"
        intro={
          explained.length > 0
            ? UNCHECKED
            : `No reasons are recorded for ${date(day.date)}.`
        }
      >
        {explained.length > 0 && (
          <ol className="grid gap-10">
            {explained.map((odds) => (
              <li key={odds.name}>
                <h3 className="mb-3 type-name font-bold">{odds.name}</h3>
                <Verdict odds={odds} />
              </li>
            ))}
          </ol>
        )}
      </Section>

      <Section id="read" title="What the jurors read">
        <div className="max-w-[72ch] space-y-4 text-lg">
          <News day={day} />
          <Record day={day} />
        </div>
      </Section>

      <nav aria-label="Days" className="gutter flex flex-wrap justify-between gap-6 border-t py-10">
        {previous ? (
          <Onward back href={to(`/days/${previous.date}/`)} className="text-blue">
            The day before: {date(previous.date)}
          </Onward>
        ) : (
          <span>The first recorded day</span>
        )}
        {next ? (
          <Onward href={to(`/days/${next.date}/`)} className="text-blue">
            The day after: {date(next.date)}
          </Onward>
        ) : (
          <Onward href={to("/")} className="text-blue">
            The latest odds
          </Onward>
        )}
      </nav>
    </>
  );
}

/** Which sources fed the day. A summary in another form is shown as it was recorded. */
function News({ day: { news } }: { day: Day }) {
  if (news.headlines === null || !news.first || !news.last) return <p>News: {news.text}</p>;
  return (
    <>
      <p>
        {count(news.headlines, "election headline")} from {count(news.feeds.length, "source")},
        published {date(news.first)} to {date(news.last)}.
      </p>
      <ul className="flex flex-wrap gap-x-5 gap-y-1">
        {news.feeds.map(({ id, name, headlines }) => (
          <li key={id}>
            {name ? (
              <a href={`${to("/method/")}#source-${id}`} className="text-link text-blue">
                {name}
              </a>
            ) : (
              `${id} (no longer configured)`
            )}{" "}
            {headlines}
          </li>
        ))}
      </ul>
    </>
  );
}

function Record({ day: { record, pilot } }: { day: Day }) {
  if (!record) {
    return (
      <Note>
        {pilot
          ? "Pilot day: the jurors read only the news, so no poll and no day record."
          : "No day record was kept for this day."}
      </Note>
    );
  }
  return (
    <>
      <p>With the news, both jurors read {listed(record.also_read)}.</p>
      <p>
        Poll: {record.pollster}
        {record.sponsor && ` for ${record.sponsor}`}, dated {date(record.poll_published)} (
        {count(record.poll_age, "day")} before).
      </p>
      <p>
        Prompt version {record.prompt_version}. Models:{" "}
        {record.models
          .map(({ juror, model, build }) => `${juror} ${model}${build && ` (${build})`}`)
          .join(", ")}
        .
      </p>
      <p>
        <a href={record.link} className="text-link text-blue">
          The whole day record
        </a>{" "}
        lists the {count(record.headlines, "headline link")} and each juror’s full answer.
      </p>
      {record.failed_feeds.length > 0 && (
        <div>
          <p>Feeds that failed that day:</p>
          <ul className="list-disc pl-5 wrap-anywhere">
            {record.failed_feeds.map(({ feed, error }) => (
              <li key={feed}>
                {feed}: {error}
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}
