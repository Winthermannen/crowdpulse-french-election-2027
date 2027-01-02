import { Onward, Opening } from "@/components/layout-parts";
import { FORECASTERS, Mark } from "@/components/mark";
import { Strip, StripAxis } from "@/components/strip";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { scaleFor } from "@/lib/chart";
import { date, exact, signed } from "@/lib/format";
import { latest, site, to } from "@/lib/site";
import { cn } from "@/lib/utils";

/** Everyone on the latest day, `Other` included, on one scale. */
export function CandidatesPage() {
  if (!latest) {
    return (
      <Opening title="Candidates">
        <p className="mt-6 type-lead text-foreground">No day is recorded yet.</p>
      </Opening>
    );
  }
  const scale = scaleFor(
    Math.max(...latest.odds.flatMap(({ crowd, claude, deepseek }) => [crowd, claude, deepseek])),
  );
  const gone = site.candidates.filter(({ rank }) => rank === null);
  return (
    <>
      <Opening title="Candidates">
        <p className="mt-6 max-w-[62ch] type-lead text-foreground">
          Each candidate’s chance of becoming president on {date(latest.date)}.{" "}
          <span className="max-lg:hidden">
            The longer the grey line, the more the three disagree.
          </span>
        </p>
      </Opening>
      <section className="gutter pb-16 md:pb-24">
        <Table className="text-base">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead scope="col" className="pl-0">
                Candidate
              </TableHead>
              <TableHead className="hidden w-[36%] min-w-64 align-bottom lg:table-cell">
                <StripAxis scale={scale} />
              </TableHead>
              {FORECASTERS.map(({ id, label }) => (
                <TableHead
                  key={id}
                  scope="col"
                  className={cn("text-right", id !== "crowd" && "max-md:hidden")}
                >
                  <span className="inline-flex items-center gap-1.5">
                    <Mark of={id} />
                    {label}
                  </span>
                </TableHead>
              ))}
              <TableHead scope="col" className="text-right max-sm:pr-0">
                AI jury
              </TableHead>
              <TableHead scope="col" className="pr-0 text-right max-sm:hidden">
                Gap
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {latest.odds.map((odds) => (
              <TableRow key={odds.name} className="tabular-nums hover:bg-muted">
                <TableHead scope="row" className="h-16 pl-0 text-lg font-semibold whitespace-normal sm:text-xl">
                  {odds.slug ? (
                    <a
                      href={to(`/candidates/${odds.slug}/`)}
                      className="inline-block py-2 text-blue hover:underline hover:underline-offset-4"
                    >
                      {odds.name}
                    </a>
                  ) : (
                    odds.name
                  )}
                </TableHead>
                <TableCell className="hidden lg:table-cell">
                  <Strip odds={odds} scale={scale} />
                </TableCell>
                <TableCell className="text-right">{exact(odds.crowd)}</TableCell>
                <TableCell className="text-right max-md:hidden">{exact(odds.claude)}</TableCell>
                <TableCell className="text-right max-md:hidden">
                  {exact(odds.deepseek)}
                </TableCell>
                <TableCell className="text-right font-bold max-sm:pr-0">
                  {exact(odds.jury)}
                </TableCell>
                <TableCell className="pr-0 text-right max-sm:hidden">
                  {signed(odds.gap)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <p className="mt-6 max-w-[72ch] text-muted-foreground">
          The AI jury is the average of Claude and DeepSeek. The gap is the jury minus the crowd,
          in percentage points. “Other” is everyone who is not tracked.
        </p>
        {gone.length > 0 && (
          <div className="mt-12">
            <h2 className="type-name font-bold">No longer recorded</h2>
            <ul className="mt-3 text-lg">
              {gone.map(({ slug, name, last_recorded }) => (
                <li key={slug} className="py-1">
                  <a href={to(`/candidates/${slug}/`)} className="text-link text-blue">
                    {name}
                  </a>
                  , last recorded on {date(last_recorded)}
                </li>
              ))}
            </ul>
          </div>
        )}
        <Onward href={to("/scoreboard/")} className="mt-10 text-blue">
          The gaps over time
        </Onward>
      </section>
    </>
  );
}
