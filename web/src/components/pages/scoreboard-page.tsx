import { GapBar, GapTrend } from "@/components/gap";
import { Figures, Opening, Section } from "@/components/layout-parts";
import { period, Trend } from "@/components/trend";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { seriesNote, UNSCORED } from "@/components/words";
import { scaleFor } from "@/lib/chart";
import { count, date, signed } from "@/lib/format";
import { latest, site, to, trackOf, type Day } from "@/lib/site";

const RECENT = 14; // recorded days that are listed without opening the earlier ones
const LEADING = 0.1; // whoever has reached this with any forecaster is on the larger scale

/** The disagreement: today, over time, and every recorded day. */
export function ScoreboardPage() {
  if (!latest) {
    return (
      <Opening title="Scoreboard">
        <p className="mt-6 max-w-[62ch] type-lead text-foreground">
          No day is recorded yet. {UNSCORED}
        </p>
      </Opening>
    );
  }
  const { series } = site;
  return (
    <>
      <Opening title="Scoreboard">
        <Figures
          className="mt-10 text-foreground"
          items={[
            {
              label: series.start ? "Days in the series" : "Days recorded",
              value: String(series.counted_days),
              aside:
                site.days.length === 1
                  ? date(latest.date)
                  : `${count(site.days.length, "day")} recorded since ` +
                    date(site.days[site.days.length - 1].date),
            },
            {
              label: "Mean gap, in points",
              value: (series.mean_gap ?? 0).toFixed(2),
              aside: `Over ${counted()} and all candidates, ignoring the sign`,
            },
            {
              label: "At or past the alert line",
              value: `${latest.diverging} of ${latest.odds.length}`,
              aside: `${site.alert_line * 100} points or more, on ${date(latest.date)}`,
            },
          ]}
        />
        <div className="mt-10 grid gap-x-12 gap-y-4 text-foreground md:grid-cols-2">
          <p className="max-w-[62ch]">{seriesNote()}</p>
          <p className="max-w-[62ch]">{UNSCORED}</p>
        </div>
      </Opening>
      <Gaps day={latest} />
      <OverTime />
      <Days />
    </>
  );
}

function counted(): string {
  const { series, days } = site;
  if (series.counted_days === days.length) return "all recorded days";
  return `the ${count(series.counted_days, "day")} of the series, without the pilot,`;
}

function Gaps({ day }: { day: Day }) {
  const axis = period(site.days);
  const largest = Math.max(...site.days.flatMap(({ odds }) => odds.map(({ gap }) => Math.abs(gap))));
  const reach = Math.max(largest, site.alert_line * 2) * 1.05;
  const rows = [...day.odds].sort((a, b) => Math.abs(b.gap) - Math.abs(a.gap));
  return (
    <Section
      wide
      id="gap"
      title="The gap"
      intro={
        `The jury’s average minus the crowd, on ${date(day.date)}. The alert line of ` +
        `${site.alert_line * 100} points is dashed for the day and shaded over time, where each ` +
        "candidate has a scale of its own."
      }
    >
      <Table className="text-base">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead scope="col" className="pl-0">
              Candidate
            </TableHead>
            <TableHead scope="col" className="w-1/2">
              <span className="flex justify-between gap-4">
                <span className="text-crowd">
                  Crowd<span className="max-sm:hidden"> higher</span>
                </span>
                <span className="text-jury">
                  Jury<span className="max-sm:hidden"> higher</span>
                </span>
              </span>
            </TableHead>
            <TableHead scope="col" className="text-right">
              Points
            </TableHead>
            <TableHead scope="col" className="hidden pr-0 pl-8 md:table-cell">
              Over time
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((odds) => (
            <TableRow key={odds.name} className="hover:bg-muted">
              <TableHead scope="row" className="h-14 pl-0 whitespace-normal sm:text-lg">
                <Name name={odds.name} slug={odds.slug} />
              </TableHead>
              <TableCell>
                <GapBar gap={odds.gap} reach={reach} alert={site.alert_line} />
              </TableCell>
              <TableCell className="text-right text-lg font-bold tabular-nums max-md:pr-0">
                {signed(odds.gap)}
              </TableCell>
              <TableCell className="hidden pr-0 pl-8 md:table-cell">
                <GapTrend track={trackOf(odds.name)} {...axis} alert={site.alert_line} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Section>
  );
}

function OverTime() {
  const names = [...new Set(site.days.flatMap(({ odds }) => odds.map(({ name }) => name)))];
  const found = names
    .map((name) => {
      const track = trackOf(name);
      const peak = Math.max(
        ...track.flatMap(({ odds }) => [odds.crowd, odds.claude, odds.deepseek]),
      );
      return { name, track, peak };
    })
    .sort((a, b) => b.peak - a.peak);
  const leading = found.filter(({ peak }) => peak >= LEADING);
  const others = found.filter(({ peak }) => peak < LEADING);
  return (
    <Section
      wide
      id="trend"
      title="Over time"
      intro={
        site.days.length === 1
          ? "This is the first day, so there are only points: the lines start with the second " +
            "recorded day."
          : "The crowd and both jurors on the same axes, one chart for each candidate. Point at " +
            "or tap a day to read its numbers. A pale line bridges days without a record."
      }
    >
      {leading.length > 0 && <Panels of={leading} />}
      {others.length > 0 && (
        <>
          {leading.length > 0 && (
            <div className="mt-14 mb-6">
              <h3 className="type-name font-bold">Below 10% so far</h3>
              <p className="mt-1 max-w-[62ch] text-muted-foreground">
                No forecaster has given them 10%. Their charts share a smaller scale, so small
                moves show.
              </p>
            </div>
          )}
          <Panels of={others} />
        </>
      )}
    </Section>
  );
}

type Found = { name: string; track: ReturnType<typeof trackOf>; peak: number };

/** A grid of charts on one scale. */
function Panels({ of }: { of: Found[] }) {
  const axis = period(site.days);
  const scale = scaleFor(Math.max(...of.map(({ peak }) => peak)));
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,21rem),1fr))] gap-x-10 gap-y-10">
      {of.map(({ name, track }) => {
        const last = track[track.length - 1];
        return (
          <figure key={name} className="min-w-0">
            <figcaption className="mb-2 text-xl font-semibold">
              <Name name={name} slug={last.odds.slug} />
              {last.date < axis.last && (
                <span className="block text-base font-normal text-muted-foreground">
                  last recorded on {date(last.date)}
                </span>
              )}
            </figcaption>
            <Trend track={track} scale={scale} {...axis} />
          </figure>
        );
      })}
    </div>
  );
}

function Days() {
  const older = site.days.slice(RECENT);
  return (
    <Section
      id="days"
      title="Every recorded day"
      intro="Each day has its own page, with each juror’s own answer, its reasons and what it read."
    >
      <DaysTable days={site.days.slice(0, RECENT)} />
      {older.length > 0 && (
        <details className="group mt-8 border-t pt-4">
          <summary className="cursor-pointer py-2 type-lead font-medium text-blue group-open:mb-4">
            {count(older.length, "earlier day")}
          </summary>
          <DaysTable days={older} />
        </details>
      )}
    </Section>
  );
}

function DaysTable({ days }: { days: Day[] }) {
  return (
    <Table className="text-base">
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead scope="col" className="pl-0">
            Day
          </TableHead>
          <TableHead scope="col" className="text-right">
            Mean gap
          </TableHead>
          <TableHead scope="col" className="pr-0 text-right whitespace-normal">
            Past the alert line
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {days.map((day) => (
          <TableRow key={day.date} className="hover:bg-muted">
            <TableHead scope="row" className="h-14 pl-0 text-lg whitespace-normal">
              <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <a href={to(`/days/${day.date}/`)} className="text-link text-blue">
                  {date(day.date)}
                </a>
                <DayBadge day={day} />
              </span>
            </TableHead>
            <TableCell className="text-right tabular-nums">{day.mean_gap.toFixed(2)}</TableCell>
            <TableCell className="pr-0 text-right tabular-nums">
              {day.diverging} of {day.odds.length}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

/** Says whether a day is before the series, or the first day of it. */
export function DayBadge({ day, className }: { day: Day; className?: string }) {
  if (day.pilot) {
    return (
      <Badge variant="secondary" className={className}>
        pilot, news only
      </Badge>
    );
  }
  return day.starts_series ? <Badge className={className}>start of the series</Badge> : null;
}

function Name({ name, slug }: { name: string; slug: string | null }) {
  if (!slug) return name;
  return (
    <a href={to(`/candidates/${slug}/`)} className="hover:underline hover:underline-offset-4">
      {name}
    </a>
  );
}
