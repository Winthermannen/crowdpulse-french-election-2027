/**
 * The document that `python -m dashboard` writes. `src/dashboard/document.py` explains each field
 * and works out every number; the pages only lay them out.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

export interface Reasons {
  claude: string;
  deepseek: string;
}

export interface Odds {
  name: string;
  slug: string | null;
  crowd: number;
  claude: number;
  deepseek: number;
  jury: number;
  gap: number;
  diverges: boolean;
  crowd_change: number | null;
  jury_change: number | null;
  reasons: Reasons | null;
}

export interface DayNews {
  text: string;
  headlines: number | null;
  first: string | null;
  last: string | null;
  feeds: { id: string; name: string | null; headlines: number }[];
}

export interface Kept {
  link: string;
  also_read: string[];
  pollster: string;
  sponsor: string;
  poll_published: string;
  poll_age: number;
  prompt_version: string;
  models: { juror: string; model: string; build: string }[];
  headlines: number;
  failed_feeds: { feed: string; error: string }[];
}

export interface Day {
  date: string;
  pilot: boolean;
  starts_series: boolean;
  mean_gap: number;
  diverging: number;
  odds: Odds[];
  news: DayNews;
  record: Kept | null;
}

export interface Candidate {
  slug: string;
  name: string;
  rank: number | null;
  leader: boolean;
  last_recorded: string;
  reading: { summary: string; facts: string[] } | null;
}

export interface Share {
  name: string;
  percent: number;
}

export interface Poll {
  read_on: string;
  pollster: string;
  sponsor: string;
  published: string;
  age: number;
  fieldwork: string;
  sample: string;
  link: string;
  scores: Share[];
  duels: { a: Share; b: Share; pollster: string; published: string; age: number }[];
  source: string;
  source_link: string;
  candidacies_checked: string | null;
  panel: number;
  also_read: string[];
}

export interface Source {
  id: string;
  name: string;
  covers: string;
  category: string;
  language: string;
  lean: string;
  feed: string;
  site: string;
}

export interface Site {
  repository: string;
  alert_line: number;
  series: {
    start: string | null;
    pilot_days: number;
    counted_days: number;
    mean_gap: number | null;
  };
  days: Day[];
  candidates: Candidate[];
  poll: Poll | null;
  sources: Source[];
}

const file = resolve(process.env.SITE_DATA || "data/site.json");

function read(): Site {
  try {
    return JSON.parse(readFileSync(file, "utf8"));
  } catch (error) {
    throw new Error(`Cannot read ${file}. Write it with: python -m dashboard`, { cause: error });
  }
}

export const site = read();

/** The latest recorded day, if there is one. */
export const latest: Day | undefined = site.days[0];

/** A candidate's recorded days, the oldest first. */
export function trackOf(name: string): { date: string; odds: Odds }[] {
  return site.days
    .flatMap((day) =>
      day.odds.filter((odds) => odds.name === name).map((odds) => ({ date: day.date, odds })),
    )
    .reverse();
}

/** A link within the site, wherever it is served. */
export function to(path: string): string {
  return import.meta.env.BASE_URL.replace(/\/$/, "") + path;
}
