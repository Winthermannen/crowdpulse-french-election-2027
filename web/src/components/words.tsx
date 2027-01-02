/** Sentences that more than one page needs, so that they say the same everywhere. */
import { site, type Site } from "@/lib/site";
import { date } from "@/lib/format";

export const UNSCORED =
  "There is no winner and no Brier Score before the election: scoring needs the result, so it " +
  "happens afterwards. A gap shows only that the jury and the crowd disagree, not who is right, " +
  "so this site names no leader between them.";

export const UNCHECKED = "Written by the AI models and not fact-checked.";

/** Where the series stands: whether it has started, and what came before it. */
export function seriesNote({ start, pilot_days }: Site["series"] = site.series): string {
  if (start === null) {
    return (
      "The series has not started. The days recorded so far are a pilot, when the jurors read " +
      "only the news. The series starts with the next daily run, which also gives them the " +
      "latest poll of each pollster, the basic facts of the election and whose Wikipedia page " +
      "people read far more than usual."
    );
  }
  return (
    `The series started on ${date(start)}, the first day on which the jurors also read ` +
    "polls and the basic facts of the election." +
    (pilot_days > 0 ? " Earlier days are a pilot with the news alone, and do not count." : "")
  );
}
