import { ChartBarIcon } from "lucide-react";

import { Note, Onward, Opening, Section } from "@/components/layout-parts";
import { seriesNote } from "@/components/words";
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty";
import { count, date, listed } from "@/lib/format";
import { site, to, type Poll } from "@/lib/site";

const NOTICE = "https://www.commission-des-sondages.fr/";

/** The poll that the jurors read on the latest day with a record. */
export function PollsPage() {
  const { poll } = site;
  if (!poll) {
    return (
      <>
        <Opening title="The poll the jurors read" />
        <section className="gutter pb-16 md:pb-24">
          <Empty className="items-start border border-dashed p-8 text-left md:p-12">
            <EmptyHeader className="max-w-[62ch] items-start">
              <EmptyMedia variant="icon">
                <ChartBarIcon aria-hidden="true" />
              </EmptyMedia>
              <EmptyTitle>
                <span className="block type-name font-bold">No poll is recorded yet</span>
              </EmptyTitle>
              <EmptyDescription className="text-lg text-pretty">{seriesNote()}</EmptyDescription>
            </EmptyHeader>
            <EmptyContent className="max-w-none items-start">
              <Onward href={to("/")} className="text-blue">
                See the odds
              </Onward>
            </EmptyContent>
          </Empty>
        </section>
      </>
    );
  }
  return (
    <>
      <Opening title="The poll the jurors read">
        <p className="mt-6 max-w-[62ch] type-lead text-foreground">
          On {date(poll.read_on)} both jurors read this poll together with the news. It is one
          poll, not an average, and{" "}
          {poll.age === 0 ? "it is dated that day" : `it was ${count(poll.age, "day")} old`}.
          {poll.panel > 0 &&
            ` They also read the latest poll of ${count(poll.panel, "pollster")}, which this ` +
              "page does not list."}
        </p>
      </Opening>
      <Section title="First round" intro={<Who poll={poll} />}>
        <Scores poll={poll} />
      </Section>
      {poll.duels.length > 0 && (
        <Section title="Run-off polls">
          <ul className="grid gap-8">
            {poll.duels.map((duel) => (
              <li key={`${duel.a.name} ${duel.b.name} ${duel.published}`}>
                <div className="flex justify-between gap-6 type-lead font-medium">
                  <span>
                    {duel.a.name} <strong className="tabular-nums">{duel.a.percent}%</strong>
                  </span>
                  <span className="text-right">
                    {duel.b.name} <strong className="tabular-nums">{duel.b.percent}%</strong>
                  </span>
                </div>
                <div aria-hidden="true" className="mt-2 flex h-5 gap-0.5">
                  <span className="bg-foreground" style={{ flexGrow: duel.a.percent }} />
                  <span className="bg-input" style={{ flexGrow: duel.b.percent }} />
                </div>
                <p className="mt-2 text-muted-foreground">
                  {duel.pollster}, dated {date(duel.published)}, {count(duel.age, "day")} earlier
                </p>
              </li>
            ))}
          </ul>
        </Section>
      )}
      <Section title="Where it comes from">
        <div className="max-w-[72ch] space-y-4 text-lg">
          <p>
            Source:{" "}
            <a href={poll.source_link} className="text-link text-blue">
              {poll.source}
            </a>
            .
            {poll.candidacies_checked &&
              ` Candidacies checked on ${date(poll.candidacies_checked)}.`}
          </p>
          <p>
            The jurors read {listed(["the poll", ...poll.also_read])}; nothing else is added to the
            news.
          </p>
        </div>
        <Note className="mt-8">
          Every poll has margins of error. The questions asked and the margins are in the
          pollster’s notice, filed with the Commission des sondages (
          <a href={NOTICE}>commission-des-sondages.fr</a>). A poll is a snapshot, not a forecast.
        </Note>
      </Section>
    </>
  );
}

function Who({ poll }: { poll: Poll }) {
  const parts = [
    poll.pollster + (poll.sponsor && ` for ${poll.sponsor}`),
    poll.fieldwork && `fieldwork ${poll.fieldwork}`,
    poll.sample,
    `dated ${date(poll.published)}`,
  ].filter(Boolean);
  return (
    <>
      {parts.join(", ")}
      {poll.link && (
        <>
          {" ("}
          <a href={poll.link} className="text-link text-blue">
            notice
          </a>
          )
        </>
      )}
      .
    </>
  );
}

/** The poll in ink, because blue and red stand for the crowd and the jury. */
function Scores({ poll }: { poll: Poll }) {
  const highest = Math.max(...poll.scores.map(({ percent }) => percent));
  return (
    <ol>
      {poll.scores.map(({ name, percent }) => (
        <li
          key={name}
          className="grid grid-cols-[minmax(0,1fr)_4.5rem] items-center gap-x-4 gap-y-1 border-t py-2.5 sm:grid-cols-[minmax(0,16rem)_minmax(0,1fr)_4.5rem]"
        >
          <span className="text-lg font-medium">{name}</span>
          <span aria-hidden="true" className="order-last col-span-2 h-4 sm:order-none sm:col-span-1">
            <span
              className="block h-full bg-foreground"
              style={{ width: `${(percent / highest) * 100}%` }}
            />
          </span>
          <span className="text-right text-xl font-bold tabular-nums">{percent}%</span>
        </li>
      ))}
    </ol>
  );
}
