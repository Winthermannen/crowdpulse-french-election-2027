import { daysBetween } from "@/lib/chart";
import { cn } from "@/lib/utils";

import type { Track } from "@/components/trend";

/** The jury minus the crowd: to the left the crowd is higher, to the right the jury. */
export function GapBar({ gap, reach, alert }: { gap: number; reach: number; alert: number }) {
  const size = (Math.abs(gap) / reach) * 50;
  const lines = [-alert, alert].map((line) => 50 + (line / reach) * 50);
  return (
    <div aria-hidden="true" className="relative h-6 min-w-24">
      {lines.map((left) => (
        <span
          key={left}
          data-alert-line
          className="absolute inset-y-0 border-l border-dashed border-input"
          style={{ left: `${left.toFixed(2)}%` }}
        />
      ))}
      <span
        className={cn("absolute inset-y-1", gap < 0 ? "bg-crowd" : "bg-jury")}
        style={{ left: `${(gap < 0 ? 50 - size : 50).toFixed(2)}%`, width: `${size.toFixed(2)}%` }}
      />
      <span className="absolute inset-y-0 left-1/2 border-l border-foreground" />
    </div>
  );
}

const WIDTH = 220;
const HEIGHT = 44;

/**
 * The same gap over the period, with the jury higher at the top. Each candidate has its own
 * scale: the band between the alert lines shows how large it is.
 */
export function GapTrend({
  track,
  first,
  last,
  alert,
}: {
  track: Track;
  first: string;
  last: string;
  alert: number;
}) {
  const reach = Math.max(alert * 2, ...track.map(({ odds }) => Math.abs(odds.gap)));
  const span = Math.max(daysBetween(first, last), 21);
  const x = (iso: string) => 5 + (daysBetween(first, iso) / span) * (WIDTH - 10);
  const y = (gap: number) => HEIGHT / 2 - (gap / reach) * (HEIGHT / 2 - 5);
  const points = track.map(({ date, odds }) => [x(date), y(odds.gap)]);
  const [endX, endY] = points[points.length - 1];
  return (
    <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} aria-hidden="true" className="h-11 w-55">
      <rect
        data-alert-band
        x={0}
        y={y(alert)}
        width={WIDTH}
        height={y(-alert) - y(alert)}
        className="fill-secondary"
      />
      <line x1={0} x2={WIDTH} y1={HEIGHT / 2} y2={HEIGHT / 2} className="stroke-input" />
      {points.length > 1 && (
        <polyline
          points={points.map(([a, b]) => `${a.toFixed(1)},${b.toFixed(1)}`).join(" ")}
          fill="none"
          strokeWidth={2}
          strokeLinejoin="round"
          className="stroke-foreground"
        />
      )}
      <circle cx={endX} cy={endY} r={3.5} className="fill-foreground" />
    </svg>
  );
}
