import { Arrow, Onward, Opening, Section } from "@/components/layout-parts";
import { Mark } from "@/components/mark";
import { OddsBars } from "@/components/odds-bars";
import { seriesNote, UNSCORED } from "@/components/words";
import { scaleFor } from "@/lib/chart";
import { count, date, whole } from "@/lib/format";
import { latest, site, to, type Candidate, type Day, type Odds } from "@/lib/site";

const QUESTION = "Who will win the French presidency in 2027?";

/** The start page: the crowd against the jury, for the crowd's leaders. */
export function OddsPage() {
  if (!latest) {
    return (
      <Opening title={QUESTION} tone="blue">
        <p className="mt-8 max-w-[52ch] type-lead">No day is recorded yet. {UNSCORED}</p>
      </Opening>
    );
  }
  const favourite = latest.odds.find((odds) => odds.slug)!;
  return (
    <>
      <Opening title={QUESTION} tone="blue">
        <p className="mt-8 max-w-[58ch] type-lead">
          On {date(latest.date)} the crowd gives {favourite.name} a {whole(favourite.crowd)}{" "}
          chance. Claude says {whole(favourite.claude)}, DeepSeek {whole(favourite.deepseek)}.
        </p>
      </Opening>
      <Leaders day={latest} leaders={site.candidates.filter((candidate) => candidate.leader)} />
      <Split day={latest} />
      <HowItWorks day={latest} />
    </>
  );
}

function Leaders({ day, leaders }: { day: Day; leaders: Candidate[] }) {
  const rows = leaders.map(({ name }) => day.odds.find((odds) => odds.name === name)!);
  const scale = scaleFor(Math.max(...rows.flatMap(({ crowd, jury }) => [crowd, jury])));
  const named = site.candidates.filter(({ rank }) => rank !== null).length;
  return (
    <section id="leaders" className="gutter pt-12 pb-12 md:pt-16 md:pb-20">
      <div className="grid items-end gap-x-12 gap-y-3 lg:grid-cols-2">
        <h2 className="type-title font-extrabold">
          {rows.length === 5 ? "The five leaders on Polymarket" : "The leaders on Polymarket"}
        </h2>
        <p className="max-w-[56ch] text-lg text-muted-foreground">
          The crowd is what people bet at Polymarket. The AI jury is the average of Claude and
          DeepSeek, who never see those bets. Open a candidate for the AI verdict.
        </p>
      </div>
      <ol className="mt-8 md:mt-10">
        {rows.map((odds) => (
          <li key={odds.name} className="border-t last:border-b">
            <Leader odds={odds} scale={scale} />
          </li>
        ))}
      </ol>
      <Onward href={to("/candidates/")} className="mt-8 text-blue">
        {named > rows.length ? `All ${named} candidates` : "All candidates"}
      </Onward>
    </section>
  );
}

function Leader({ odds, scale }: { odds: Odds; scale: ReturnType<typeof scaleFor> }) {
  return (
    <a
      href={to(`/candidates/${odds.slug}/`)}
      className="group grid items-center gap-x-12 gap-y-4 py-6 md:grid-cols-2 md:py-7"
    >
      <span className="relative block min-w-0">
        <span
          aria-hidden="true"
          className="absolute top-[0.55em] left-0 size-[0.62em] -translate-y-1/2 scale-50 rounded-full bg-red type-name opacity-0 group-hover:scale-100 group-hover:opacity-100 group-focus-visible:scale-100 group-focus-visible:opacity-100 motion-safe:transition motion-safe:duration-150"
        />
        <span className="block group-hover:translate-x-[1.9rem] group-focus-visible:translate-x-[1.9rem] group-hover:text-blue motion-safe:transition motion-safe:duration-150 md:group-hover:translate-x-[2.4rem] md:group-focus-visible:translate-x-[2.4rem]">
          <span className="block type-name font-medium">{odds.name}</span>
          <span className="mt-1.5 inline-flex items-center gap-1.5 text-base font-medium text-blue">
            {odds.reasons ? "Read the AI verdict" : "See the odds in detail"}
            <Arrow />
          </span>
        </span>
      </span>
      <OddsBars odds={odds} scale={scale} />
    </a>
  );
}

/** The candidate on whom the crowd and the jury differ most, without saying who is right. */
function Split({ day }: { day: Day }) {
  const split = day.odds
    .filter((odds) => odds.slug)
    .reduce((a, b) => (Math.abs(b.gap) > Math.abs(a.gap) ? b : a));
  return (
    <section id="split" className="bg-red text-white">
      <div className="gutter grid items-end gap-x-12 gap-y-8 py-12 md:grid-cols-2 md:py-20">
        <div>
          <h2 className="type-lead font-bold">Where they disagree most</h2>
          <p className="mt-3 type-display font-black tabular-nums">
            {(Math.abs(split.gap) * 100).toFixed(0)}{" "}
            <span className="type-title font-extrabold">points</span>
          </p>
        </div>
        <div>
          <p className="max-w-[24ch] type-name font-medium">
            {split.name}: {whole(split.crowd)} from the crowd, {whole(split.jury)} from the jury.
          </p>
          <Onward href={to(`/candidates/${split.slug}/`)} className="mt-5">
            {split.reasons ? "Read the AI verdict" : "See the odds in detail"}
          </Onward>
        </div>
      </div>
    </section>
  );
}

function HowItWorks({ day }: { day: Day }) {
  const headlines = day.news.headlines;
  const read = [
    headlines ? `the same ${count(headlines, "election headline")}` : "the same election headlines",
    ...(day.record ? [", the latest poll and the basic facts of the election"] : []),
  ].join("");
  return (
    <Section
      wide
      title="Three forecasters"
      intro={`Both jurors read ${read}. Neither sees the crowd’s odds or the other’s answer.`}
    >
      <dl className="grid gap-y-8 md:grid-cols-3 md:[&>div+div]:border-l md:[&>div+div]:pl-8">
        <Forecaster of="crowd" name="The crowd">
          People who bet money on the result at Polymarket. Their prices give the chances.
        </Forecaster>
        <Forecaster of="claude" name="Claude">
          An AI model by Anthropic in the US. The first juror.
        </Forecaster>
        <Forecaster of="deepseek" name="DeepSeek">
          An AI model by DeepSeek in China. The second juror.
        </Forecaster>
      </dl>
      <div className="mt-12 grid gap-x-12 gap-y-4 border-t pt-8 md:grid-cols-2">
        <p className="max-w-[62ch]">{seriesNote()}</p>
        <p className="max-w-[62ch]">{UNSCORED}</p>
      </div>
      <Onward href={to("/method/")} className="mt-8 text-blue">
        How it works
      </Onward>
    </Section>
  );
}

function Forecaster({
  of,
  name,
  children,
}: {
  of: "crowd" | "claude" | "deepseek";
  name: string;
  children: string;
}) {
  return (
    <div className="pr-8">
      <dt className="flex items-center gap-2.5 type-name font-medium">
        <Mark of={of} className="size-[0.7em]" />
        {name}
      </dt>
      <dd className="mt-3 max-w-[40ch] text-lg">{children}</dd>
    </div>
  );
}
