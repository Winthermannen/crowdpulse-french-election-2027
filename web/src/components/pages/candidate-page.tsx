import { Arrow, Figures, Note, Opening, Section } from "@/components/layout-parts";
import { period, Trend, type Track } from "@/components/trend";
import { Verdict } from "@/components/verdict";
import { UNCHECKED } from "@/components/words";
import { scaleFor } from "@/lib/chart";
import { change, count, date, exact, signed, whole } from "@/lib/format";
import { latest, site, to, trackOf, type Candidate, type Day } from "@/lib/site";

const RECENT = 5; // earlier verdicts shown without opening the older ones

/** One candidate: the jury's verdict, what the evidence says of the crowd's price, and the days. */
export function CandidatePage({ candidate }: { candidate: Candidate }) {
  const track = trackOf(candidate.name);
  const { date: day, odds } = track[track.length - 1];
  const recorded = site.days.find((found) => found.date === day)!;
  const since = site.days[site.days.indexOf(recorded) + 1]?.date;
  const moved = (by: number | null) => (by === null || !since ? undefined : change(by, since));
  const earlier = track
    .slice(0, -1)
    .filter(({ odds }) => odds.reasons)
    .reverse();
  return (
    <>
      <Opening title={candidate.name} tone="blue" over={standing(candidate)}>
        <Figures
          className="mt-10 md:mt-14"
          items={[
            { label: "The crowd", value: exact(odds.crowd), aside: moved(odds.crowd_change) },
            { label: "The AI jury", value: exact(odds.jury), aside: moved(odds.jury_change) },
            {
              label: "The gap, in points",
              value: signed(odds.gap),
              aside: gapAside(odds.gap, odds.diverges),
            },
          ]}
        />
      </Opening>

      <Section
        id="verdict"
        className="border-t-0"
        title="The AI verdict"
        intro={
          `The odds each juror gave ${candidate.name} on ${date(day)}` +
          `${odds.reasons ? ", and why" : ""}. Neither had seen the crowd’s.`
        }
      >
        <Verdict odds={odds} />
        <Note className="mt-4">{odds.reasons ? UNCHECKED : <Missing day={recorded} />}</Note>
      </Section>

      {candidate.reading && (
        <Section
          id="crowd"
          title="Why the crowd’s price?"
          intro={
            "Polymarket’s prices are taken as they are. This is a reading of the poll, the " +
            "election facts and the headlines recorded for the day, not what any bettor thought."
          }
        >
          <p className="max-w-[58ch] type-lead font-semibold">{candidate.reading.summary}</p>
          {candidate.reading.facts.length > 0 && (
            <ul className="mt-8 max-w-[72ch] text-lg">
              {candidate.reading.facts.map((fact) => (
                <li key={fact} className="border-t py-3">
                  {fact}
                </li>
              ))}
            </ul>
          )}
        </Section>
      )}

      <OverTime track={track} />

      {earlier.length > 0 && (
        <Section id="earlier" title="Earlier verdicts" intro={UNCHECKED}>
          <EarlierVerdicts of={earlier.slice(0, RECENT)} />
          {earlier.length > RECENT && (
            <details className="group mt-10 border-t pt-4">
              <summary className="cursor-pointer py-2 type-lead font-medium text-blue group-open:mb-6">
                {count(earlier.length - RECENT, "older verdict")}
              </summary>
              <EarlierVerdicts of={earlier.slice(RECENT)} />
            </details>
          )}
        </Section>
      )}

      <Next after={candidate} />
    </>
  );
}

function EarlierVerdicts({ of }: { of: Track }) {
  return (
    <ol className="grid gap-10">
      {of.map(({ date: on, odds }) => (
        <li key={on}>
          <h3 className="mb-3 type-lead font-bold">
            <a href={to(`/days/${on}/`)} className="text-link">
              {date(on)}
            </a>
            <span className="ml-3 font-normal text-muted-foreground">
              Crowd {whole(odds.crowd)}, jury {whole(odds.jury)}
            </span>
          </h3>
          <Verdict odds={odds} />
        </li>
      ))}
    </ol>
  );
}

function standing({ rank, last_recorded }: Candidate): string {
  if (rank === null) return `No longer recorded. Last recorded on ${date(last_recorded)}`;
  return `No. ${rank} on Polymarket, ${date(last_recorded)}`;
}

function gapAside(gap: number, diverges: boolean): string {
  if (!diverges) return `Below the alert line of ${site.alert_line * 100} points`;
  return gap < 0 ? "The crowd is higher" : "The jury is higher";
}

function Missing({ day }: { day: Day }) {
  if (day.record) return "The record of this day holds no reasons from the jurors.";
  return (
    "On days without a day record, only the reasons for the jury’s three highest candidates and " +
    "for sharp moves are kept. From the first day of the series on, every candidate’s are."
  );
}

function OverTime({ track }: { track: Track }) {
  const axis = period(site.days);
  const highest = track.flatMap(({ odds }) => [odds.crowd, odds.claude, odds.deepseek]);
  const chart = { track, scale: scaleFor(Math.max(...highest)), ...axis };
  return (
    <Section
      wide
      id="trend"
      title="Over time"
      intro={
        track.length === 1
          ? "This is the first day, so there are only points: the lines start with the second " +
            "recorded day."
          : "The crowd and both jurors on the same axes. Point at or tap a day to read its " +
            "numbers. A pale line bridges days without a record."
      }
    >
      <Trend {...chart} width={1200} height={420} className="hidden md:block" />
      <Trend {...chart} width={400} height={300} className="md:hidden" />
    </Section>
  );
}

/** On to the next candidate by the crowd's odds, and from the last back to the first. */
function Next({ after }: { after: Candidate }) {
  const next = site.candidates[site.candidates.indexOf(after) + 1] ?? site.candidates[0];
  if (next === after) return null;
  const odds = latest?.odds.find(({ name }) => name === next.name);
  return (
    <a
      href={to(`/candidates/${next.slug}/`)}
      className="group gutter flex flex-wrap items-center justify-between gap-x-12 gap-y-4 bg-secondary py-10 text-blue md:py-14"
    >
      <span>
        <span className="block text-lg font-medium">Next candidate</span>
        <span className="mt-1 block type-title font-extrabold">{next.name}</span>
      </span>
      <span className="flex items-center gap-5 type-lead font-medium">
        {odds && `Crowd ${whole(odds.crowd)}, jury ${whole(odds.jury)}`}
        <Arrow className="size-8 group-hover:translate-x-1" />
      </span>
    </a>
  );
}
