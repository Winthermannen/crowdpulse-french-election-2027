import { FILL, FORECASTERS, MarkShape, STROKE } from "@/components/mark";
import { datesOn, daysBetween, runs, spread, type Scale } from "@/lib/chart";
import { short, whole } from "@/lib/format";
import type { Odds } from "@/lib/site";
import { cn } from "@/lib/utils";

export type Track = { date: string; odds: Odds }[];

const SHORTEST = 21; // days on the axis: a young chart leaves room for the days to come
const TOP = 26;
const BOTTOM = 28;
const LEFT = 40;
const LABELS = 124; // for the names beside the last day

/** One candidate's chance according to the crowd and to each juror, from `first` to `last`. */
export function Trend({
  track,
  scale,
  first,
  last,
  width = 400,
  height = 230,
  className,
}: {
  track: Track;
  scale: Scale;
  first: string;
  last: string;
  width?: number;
  height?: number;
  className?: string;
}) {
  const span = Math.max(daysBetween(first, last), SHORTEST);
  const latest = track[track.length - 1];
  const floor = height - BOTTOM;
  // A young chart has room for the names inside the plot. Later they need a margin of their own.
  const widest = width - 18;
  const elapsed = daysBetween(first, latest.date) / span;
  const right = LEFT + 8 + elapsed * (widest - LEFT - 8) > width - LABELS ? width - LABELS : widest;
  const x = (iso: string) => LEFT + 8 + (daysBetween(first, iso) / span) * (right - LEFT - 8);
  const y = (value: number) => TOP + (1 - value / scale.top) * (floor - TOP);

  const ends = FORECASTERS.map(({ read }) => latest.odds[read]);
  const labels = spread(ends.map(y), 18, floor - 2);
  const end = x(latest.date);
  const dates = datesOn(first, span, width > 600 ? 6 : 3).filter((iso) => x(iso) <= right + 1);

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={`${latest.odds.name}, ${reading(latest)}`}
      className={cn("trend h-auto w-full text-[13px]", className)}
    >
      {scale.ticks.map((tick) => (
        <g key={tick}>
          <line x1={LEFT} x2={right} y1={y(tick)} y2={y(tick)} className="stroke-border" />
          <text
            x={LEFT - 8}
            y={y(tick) + 4}
            textAnchor="end"
            className="fill-muted-foreground tabular-nums"
          >
            {Math.round(tick * 100)}%
          </text>
        </g>
      ))}
      {dates.map((iso) => (
        <text
          key={iso}
          x={x(iso)}
          y={height - 6}
          textAnchor="middle"
          className="fill-muted-foreground"
        >
          {short(iso)}
        </text>
      ))}
      {FORECASTERS.map(({ id, read }) => (
        <Line
          key={id}
          of={id}
          points={track.map(({ date, odds }) => ({ date, x: x(date), y: y(odds[read]) }))}
        />
      ))}
      {FORECASTERS.map(({ id, label }, i) => (
        <g key={id}>
          <line
            x1={end + 9}
            y1={y(ends[i])}
            x2={end + 20}
            y2={labels[i]}
            className={cn(STROKE[id], "opacity-50")}
          />
          <text x={end + 24} y={labels[i] + 4.5} className="fill-foreground">
            {label}{" "}
            <tspan className="font-bold">{whole(ends[i])}</tspan>
          </text>
        </g>
      ))}
      {FORECASTERS.map(({ id }, i) => (
        <MarkShape key={id} of={id} x={end} y={y(ends[i])} />
      ))}
      {track.length > 1 && <Readouts track={track} x={x} floor={floor} height={height} />}
    </svg>
  );
}

function reading({ date, odds }: Track[number]): string {
  return [
    short(date),
    ...FORECASTERS.map(({ label, read }) => `${label} ${whole(odds[read])}`),
  ].join(" · ");
}

/** Join the recorded days. Where days are missing, a paler line only bridges them. */
function Line({
  of,
  points,
}: {
  of: (typeof FORECASTERS)[number]["id"];
  points: { date: string; x: number; y: number }[];
}) {
  const parts = runs(points);
  return (
    <g fill="none" strokeLinejoin="round" strokeLinecap="round">
      {parts.slice(1).map((run, i) => {
        const before = parts[i].at(-1)!;
        return (
          <line
            key={run[0].date}
            data-bridge={of}
            x1={before.x}
            y1={before.y}
            x2={run[0].x}
            y2={run[0].y}
            className={cn(STROKE[of], "opacity-30")}
          />
        );
      })}
      {parts.map((run, i) =>
        run.length > 1 ? (
          <polyline
            key={run[0].date}
            data-line={of}
            points={run.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ")}
            className={STROKE[of]}
            strokeWidth={of === "crowd" ? 3 : 2}
          />
        ) : (
          i < parts.length - 1 && (
            <circle key={run[0].date} cx={run[0].x} cy={run[0].y} r={3} className={FILL[of]} />
          )
        ),
      )}
    </g>
  );
}

/** For each day, an area that shows its date and numbers above the chart while pointed at. */
function Readouts({
  track,
  x,
  floor,
  height,
}: {
  track: Track;
  x: (iso: string) => number;
  floor: number;
  height: number;
}) {
  const places = track.map(({ date }) => x(date));
  const middles = places.slice(1).map((place, i) => (place + places[i]) / 2);
  const starts = [LEFT, ...middles];
  const stops = [...middles, places[places.length - 1] + 10];
  return track.map((day, i) => (
    <g key={day.date} className="opacity-0 [&:hover]:opacity-100">
      <rect x={starts[i]} y={0} width={stops[i] - starts[i]} height={height} fill="transparent" />
      <line
        x1={places[i]}
        x2={places[i]}
        y1={TOP - 6}
        y2={floor}
        className="stroke-foreground"
        strokeDasharray="2 3"
      />
      <text x={LEFT} y={13} className="fill-foreground font-semibold">
        {reading(day)}
      </text>
    </g>
  ));
}

/** The whole period on the axis, from the first recorded day. */
export function period(days: { date: string }[]): { first: string; last: string } {
  return { first: days[days.length - 1].date, last: days[0].date };
}

