/** How the site writes numbers and dates. Every probability goes in as a share from 0 to 1. */

/** A probability as a reader says it: 48%, or <1% for one that is small but not nothing. */
export function whole(value: number): string {
  return value > 0 && value < 0.01 ? "<1%" : `${Math.round(value * 100)}%`;
}

export function exact(value: number, digits = 1): string {
  return `${(value * 100).toFixed(digits)}%`;
}

/** A difference in percentage points, always with its sign: +3.0, −3.0 or 0.0. */
export function signed(difference: number, digits = 1): string {
  const size = Math.abs(difference * 100).toFixed(digits);
  if (Number(size) === 0) return size;
  return `${difference < 0 ? "−" : "+"}${size}`;
}

/** What happened to a number since an earlier day, in words. */
export function change(difference: number, since: string): string {
  const size = Math.abs(difference * 100).toFixed(1);
  if (Number(size) === 0) return `No change since ${short(since)}`;
  const points = size === "1.0" ? "point" : "points";
  return `${difference > 0 ? "Up" : "Down"} ${size} ${points} since ${short(since)}`;
}

const long = new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeZone: "UTC" });
const brief = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

/** An ISO date as 2 January 2027. */
export function date(iso: string): string {
  return long.format(new Date(iso));
}

/** An ISO date as 2 Jan. */
export function short(iso: string): string {
  return brief.format(new Date(iso));
}

export function count(number: number, one: string, many = `${one}s`): string {
  return `${number} ${number === 1 ? one : many}`;
}

/** ["a", "b", "c"] as "a, b and c". */
export function listed(parts: string[]): string {
  return parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : parts.join();
}
