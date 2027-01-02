/** The geometry of the charts, without any drawing. */

/** A probability axis from 0 to `top`, with a line at every tick. */
export interface Scale {
  top: number;
  ticks: number[];
}

const STEPS = [
  [0.05, 0.01],
  [0.1, 0.02],
  [0.2, 0.05],
  [0.6, 0.1],
  [1, 0.2],
];

/** The smallest tidy axis that holds `highest`. */
export function scaleFor(highest: number): Scale {
  const [, step] = STEPS.find(([largest]) => highest <= largest) ?? STEPS[STEPS.length - 1];
  const count = Math.max(Math.ceil(highest / step - 1e-9), 2);
  return { top: count * step, ticks: Array.from({ length: count + 1 }, (_, i) => i * step) };
}

const DAY = 86_400_000;

export function daysBetween(first: string, last: string): number {
  return Math.round((Date.parse(last) - Date.parse(first)) / DAY);
}

export function addDays(iso: string, days: number): string {
  return new Date(Date.parse(iso) + days * DAY).toISOString().slice(0, 10);
}

/** The dates to name on an axis that starts at `first`, at most `most` steps apart from its end. */
export function datesOn(first: string, span: number, most: number): string[] {
  const step = [7, 14, 28, 56, 112].find((days) => span / days <= most) ?? 112;
  return Array.from({ length: Math.floor(span / step) + 1 }, (_, i) => addDays(first, i * step));
}

/** Split recorded days into runs without a missing day, so that a gap in the record shows. */
export function runs<T extends { date: string }>(track: T[]): T[][] {
  const found: T[][] = [];
  for (const point of track) {
    const run = found.at(-1);
    if (run && daysBetween(run.at(-1)!.date, point.date) <= 1) run.push(point);
    else found.push([point]);
  }
  return found;
}

/**
 * Move labels apart until none covers another, keeping their order. None goes below `lowest`.
 */
export function spread(wanted: number[], gap: number, lowest: number): number[] {
  const order = wanted.map((_, i) => i).sort((a, b) => wanted[a] - wanted[b]);
  const placed = [...wanted];
  order.forEach((at, i) => {
    if (i > 0) placed[at] = Math.max(placed[at], placed[order[i - 1]] + gap);
  });
  let limit = lowest;
  for (const at of order.reverse()) {
    placed[at] = Math.min(placed[at], limit);
    limit = placed[at] - gap;
  }
  return placed;
}
