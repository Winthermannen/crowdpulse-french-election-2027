import type { Odds } from "@/lib/site";
import type { Scale } from "@/lib/chart";
import { whole } from "@/lib/format";
import { cn } from "@/lib/utils";

/** The crowd against the jury: one bar each, on a scale that the whole list shares. */
export function OddsBars({ odds, scale }: { odds: Odds; scale: Scale }) {
  return (
    <div className="grid gap-2">
      <Bar label="Crowd" value={odds.crowd} scale={scale} className="bg-crowd" />
      <Bar label="AI jury" value={odds.jury} scale={scale} className="bg-jury" />
    </div>
  );
}

function Bar({
  label,
  value,
  scale,
  className,
}: {
  label: string;
  value: number;
  scale: Scale;
  className: string;
}) {
  return (
    <div className="grid grid-cols-[4rem_minmax(0,1fr)_4.5rem] items-center gap-3">
      <span className="text-base text-muted-foreground">{label}</span>
      <span aria-hidden="true" className="h-5 bg-muted">
        <span
          className={cn("block h-full min-w-0.5", className)}
          style={{ width: `${((value / scale.top) * 100).toFixed(2)}%` }}
        />
      </span>
      <span className="text-right text-[1.75rem] leading-none font-bold tracking-tight tabular-nums">
        {whole(value)}
      </span>
    </div>
  );
}
