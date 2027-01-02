import { Opening, Section } from "@/components/layout-parts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { seriesNote, UNSCORED } from "@/components/words";
import { site, type Source } from "@/lib/site";

/** What the project tests, its rules, and the sources that the jurors read. */
export function MethodPage() {
  return (
    <>
      <Opening title="Can an AI jury match the crowd?">
        <p className="mt-6 max-w-[62ch] type-lead text-foreground">
          CrowdPulse records two forecasts of the 2027 French presidential election every day: what
          people bet, and what two AI models expect. The result will settle which was closer.
        </p>
      </Opening>
      <Section title="The rules">
        <ol className="max-w-[72ch] text-lg">
          {[
            [
              "The crowd",
              "Polymarket’s prices for each candidate, scaled so that together they make 100%.",
            ],
            [
              "The jury",
              "Claude and DeepSeek each give every candidate a chance of winning. The jury is " +
                "their average.",
            ],
            [
              "What the jurors read",
              "The day’s election headlines, the latest poll of each pollster, the basic facts of " +
                "the election (who is running, and the calendar) and whose Wikipedia page people " +
                "read far more than usual.",
            ],
            [
              "How they weigh it",
              "In a fixed order: the facts, the polls, the headlines, and last the Wikipedia " +
                "readers, who are a hint and never a count. Curiosity is not support.",
            ],
            [
              "What they never see",
              "The betting odds, news about the odds, or each other’s answers. Otherwise the " +
                "jury could copy the crowd.",
            ],
            [
              "The alert line",
              `A candidate on whom the two differ by ${site.alert_line * 100} points or more is ` +
                "past the line.",
            ],
          ].map(([name, text]) => (
            <li key={name} className="grid gap-x-8 border-t py-4 sm:grid-cols-[13rem_minmax(0,1fr)]">
              <h3 className="font-bold">{name}</h3>
              <p>{text}</p>
            </li>
          ))}
        </ol>
      </Section>
      <Section title="The series">
        <p className="max-w-[62ch] text-lg">{seriesNote()}</p>
      </Section>
      <Section title="The score">
        <div className="max-w-[62ch] space-y-4 text-lg">
          <p>{UNSCORED}</p>
          <p>
            Once the result is known, both sides get a Brier Score for every day of the series. It
            measures how far the odds were from what happened, and lower is better.
          </p>
          <p>
            <a href={`${site.repository}/blob/main/SPEC.md`} className="text-link text-blue">
              The full specification
            </a>{" "}
            has every rule in detail.
          </p>
        </div>
      </Section>
      <Sources />
    </>
  );
}

function Sources() {
  const categories = [...new Set(site.sources.map(({ category }) => category))];
  return (
    <Section
      wide
      id="sources"
      title="What the jury reads"
      intro={
        `${site.sources.length} news sources feed the jury. The lean is the project’s own ` +
        "judgement, not the outlet’s claim."
      }
    >
      <Table className="text-base">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            {["Source", "Covers", "Language", "Lean", "Feed"].map((label) => (
              <TableHead key={label} scope="col" className="first:pl-0 last:pr-0">
                {label}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        {categories.map((category) => (
          <TableBody key={category}>
            <TableRow className="hover:bg-transparent">
              <TableHead colSpan={5} scope="colgroup" className="h-16 pl-0 align-bottom text-xl font-bold">
                {category}
              </TableHead>
            </TableRow>
            {site.sources
              .filter((source) => source.category === category)
              .map((source) => (
                <Row key={source.id} source={source} />
              ))}
          </TableBody>
        ))}
      </Table>
      <p className="mt-6 max-w-[72ch] text-muted-foreground">
        The list is the sources currently configured in the news fetcher. The ledger records only
        which sources fed a day, so a day that used a source since removed shows it as no longer
        configured, without a name or a link.
      </p>
    </Section>
  );
}

function Row({ source }: { source: Source }) {
  return (
    <TableRow id={`source-${source.id}`} className="scroll-mt-4 target:bg-secondary hover:bg-muted">
      <TableCell className="pl-0 font-medium">
        <a href={source.site} className="text-link text-blue">
          {source.name}
        </a>
      </TableCell>
      <TableCell className="min-w-48 whitespace-normal">{source.covers}</TableCell>
      <TableCell>{source.language}</TableCell>
      <TableCell className="whitespace-normal">{source.lean}</TableCell>
      <TableCell className="pr-0">
        <a href={source.feed} className="text-link">
          feed
        </a>
      </TableCell>
    </TableRow>
  );
}
