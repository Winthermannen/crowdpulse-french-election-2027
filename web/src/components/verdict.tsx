import { Mark } from "@/components/mark";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { whole } from "@/lib/format";
import type { Odds } from "@/lib/site";

const JURORS = [
  { id: "claude", label: "Claude" },
  { id: "deepseek", label: "DeepSeek" },
] as const;

/** Both jurors side by side: each one's number, and its own reason for it. */
export function Verdict({ odds }: { odds: Odds }) {
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {JURORS.map(({ id, label }) => (
        <Card key={id} className="bg-muted ring-0 [--card-spacing:--spacing(6)]">
          <CardHeader className="flex flex-wrap items-baseline justify-between gap-x-4">
            <CardTitle>
              <span className="flex items-center gap-2.5 type-lead font-bold">
                <Mark of={id} />
                {label}
              </span>
            </CardTitle>
            <span className="type-title font-extrabold tabular-nums">{whole(odds[id])}</span>
          </CardHeader>
          <CardContent className="text-base">
            <Reason of={odds.reasons && odds.reasons[id]} />
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

/** One juror's reason: `null` if none was kept, and empty if the juror gave none it could use. */
function Reason({ of }: { of: string | null }) {
  if (of === null) return <p className="text-muted-foreground">No reason is kept for this day.</p>;
  if (of === "") return <p className="text-muted-foreground">No usable reason given.</p>;
  return <blockquote className="type-lead">{of}</blockquote>;
}
