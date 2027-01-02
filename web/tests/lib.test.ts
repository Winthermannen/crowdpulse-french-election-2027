import assert from "node:assert/strict";
import { test } from "node:test";

import { datesOn, runs, scaleFor, spread } from "../src/lib/chart.ts";
import { change, count, date, exact, listed, signed, whole } from "../src/lib/format.ts";

test("an axis ends on one of its evenly spaced lines, at or above the highest value", () => {
  for (const highest of [0, 0.015, 0.04, 0.2, 0.47, 0.6, 0.65, 0.85, 0.95, 1]) {
    const { top, ticks } = scaleFor(highest);
    assert.equal(ticks[0], 0);
    assert.ok(Math.abs(ticks[ticks.length - 1] - top) < 1e-9);
    assert.ok(top >= highest - 1e-9, `${top} holds ${highest}`);
    assert.ok(ticks.length >= 3);
  }
});

test("a missing day splits the recorded days", () => {
  const track = ["2026-12-27", "2026-12-29", "2026-12-30"].map((date) => ({ date }));
  assert.deepEqual(
    runs(track).map((run) => run.map(({ date }) => date)),
    [["2026-12-27"], ["2026-12-29", "2026-12-30"]],
  );
});

test("the dates on the axis start at the first day and stay within the span", () => {
  assert.deepEqual(datesOn("2026-12-31", 21, 3), [
    "2026-12-31",
    "2027-01-07",
    "2027-01-14",
    "2027-01-21",
  ]);
  assert.equal(datesOn("2026-12-31", 115, 6).length, 5);
});

test("labels move apart, keep their order and stay above the floor", () => {
  assert.deepEqual(spread([50, 50, 10], 18, 200), [50, 68, 10]);
  assert.deepEqual(spread([199, 200, 198], 18, 200), [182, 200, 164]);
});

test("numbers read as a reader says them", () => {
  assert.equal(whole(0.4858), "49%");
  assert.equal(whole(0.005), "<1%");
  assert.equal(whole(0), "0%");
  assert.equal(exact(0.02476, 2), "2.48%");
  assert.equal(signed(-0.0758), "−7.6");
  assert.equal(signed(0.05), "+5.0");
  assert.equal(signed(-0.0001), "0.0");
});

test("a change says its direction, its size and since when", () => {
  assert.equal(change(0.16, "2026-12-27"), "Up 16.0 points since 27 Dec");
  assert.equal(change(-0.01, "2026-12-27"), "Down 1.0 point since 27 Dec");
  assert.equal(change(0.0001, "2026-12-27"), "No change since 27 Dec");
});

test("dates, counts and lists are written out", () => {
  assert.equal(date("2027-01-02"), "2 January 2027");
  assert.equal(count(1, "day"), "1 day");
  assert.equal(count(3, "day"), "3 days");
  assert.equal(listed(["the poll"]), "the poll");
  assert.equal(listed(["a", "b", "c"]), "a, b and c");
});
