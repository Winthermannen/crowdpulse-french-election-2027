import { FORECASTERS, Mark } from "@/components/mark";
import type { Scale } from "@/lib/chart";
import type { Odds } from "@/lib/site";

/** One candidate's three probabilities on one line. The longer the line, the less they agree. */
export function Strip({ odds, scale }: { odds: Odds; scale: Scale }) {
  const places = FORECASTERS.map(({ id, read }) => ({ id, at: (odds[read] / scale.top) * 100 }));
  const low = Math.min(...places.map(({ at }) => at));
  const high = Math.max(...places.map(({ at }) => at));
  return (
    <div aria-hidden="true" className="relative mx-3 h-8">
      {scale.ticks.map((tick) => (
        <span
          key={tick}
          className="absolute -inset-y-2 border-l"
          style={{ left: `${(tick / scale.top) * 100}%` }}
        />
      ))}
      <span
        className="absolute top-1/2 h-0.5 -translate-y-1/2 bg-input"
        style={{ left: `${low.toFixed(2)}%`, width: `${(high - low).toFixed(2)}%` }}
      />
      {places.map(({ id, at }) => (
        <span
          key={id}
          data-spot={id}
          className="absolute top-1/2 flex -translate-1/2"
          style={{ left: `${at.toFixed(2)}%` }}
        >
          <Mark of={id} className="size-5" />
        </span>
      ))}
    </div>
  );
}

export function StripAxis({ scale }: { scale: Scale }) {
  return (
    <div aria-hidden="true" className="relative mx-3 h-5 font-normal text-muted-foreground">
      {scale.ticks.map((tick) => (
        <span
          key={tick}
          className="absolute -translate-x-1/2 tabular-nums"
          style={{ left: `${(tick / scale.top) * 100}%` }}
        >
          {Math.round(tick * 100)}%
        </span>
      ))}
    </div>
  );
}
