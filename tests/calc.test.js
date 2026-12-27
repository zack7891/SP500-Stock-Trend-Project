// Expected values are worked out by hand in the comments. Prices are synthetic.
const test = require("node:test");
const assert = require("node:assert/strict");
const C = require("../calc.js");

const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-9, `${actual} is not ${expected}`);

/** Month-end dates from a year-month, n rows. */
function monthEnds(year, month, n) {
  return Array.from({ length: n }, (_, i) => new Date(Date.UTC(year, month + i, 0)).toISOString().slice(0, 10));
}

test("excess return is the ratio of growth, not the difference", () => {
  near(C.excessReturn(0.5, 0.2), 0.25); // 1.5 / 1.2 - 1
  near(C.excessReturn(-0.1, -0.2), 0.125); // 0.9 / 0.8 - 1
  near(C.excessReturn(0.07, 0.07), 0);
});

test("CAGR", () => {
  near(C.cagr(0.21, 2), 0.1); // 1.1^2 = 1.21
  near(C.cagr(-0.75, 2), -0.5); // 0.5^2 = 0.25
  assert.equal(C.cagr(0.1, 0.5), null); // half a year is not annualized
});

test("hit rate counts strict wins only", () => {
  assert.equal(C.hitRate([0.1, -0.1, 0.2, 0]), 0.5);
  assert.equal(C.hitRate([]), null);
});

test("max drawdown", () => {
  near(C.maxDrawdown([100, 120, 90, 130, 117]), -0.25); // 90/120 - 1 beats 117/130 - 1
  near(C.maxDrawdown([1, 2, 3]), 0);
});

test("annualized volatility uses the sample deviation", () => {
  // mean 0.01, squares sum 0.0002, / 1 = 0.0002, * 12 = 0.0024
  near(C.annualizedVolatility([0, 0.02]), Math.sqrt(0.0024));
  near(C.annualizedVolatility([0.01, 0.01, 0.01]), 0);
  assert.equal(C.annualizedVolatility([0.01]), null);
});

test("beta", () => {
  const index = [0.01, -0.02, 0.03];
  near(C.beta(index.map((x) => 2 * x + 0.005), index), 2);
  near(C.beta(index.map((x) => -x), index), -1);
  // x = 1,2,3 and y = 1,3,2: cov = (1+0+0)/2 = 0.5, var = 1
  near(C.beta([1, 3, 2], [1, 2, 3]), 0.5);
  assert.equal(C.beta([0.1, 0.2], [0.1, 0.1]), null);
});

test("month completeness looks at remaining weekdays", () => {
  assert.equal(C.isMonthComplete("2024-12-31"), true);
  assert.equal(C.isMonthComplete("2024-08-30"), true); // Friday, 31st is a Saturday
  assert.equal(C.isMonthComplete("2024-12-24"), false);
});

test("calendar periods mark cut-off years as incomplete", () => {
  const dates = monthEnds(2020, 6, 31); // Jun 2020 to Dec 2022
  const p = C.calendarPeriods(dates, 0, 30);
  assert.deepEqual(p.map((x) => [x.label, x.complete]), [["2020", false], ["2021", true], ["2022", true]]);
  assert.equal(C.calendarPeriods(dates, 0, 29).at(-1).complete, false); // ends Nov 2022
});

test("rolling periods: 12 months apart, last part-month skipped", () => {
  const dates = monthEnds(2021, 12, 15); // Dec 2021 to Feb 2023
  assert.equal(C.rollingPeriods(dates, 0, 14).length, 3);
  dates[14] = "2023-02-10";
  assert.equal(C.rollingPeriods(dates, 0, 14).length, 2);
  assert.equal(C.rollingPeriods(dates, 0, 11).length, 0);
});

test("preset and date lookups", () => {
  const dates = monthEnds(2020, 12, 30); // Dec 2020 to May 2023
  assert.equal(dates[C.presetStart(dates, 29, "YTD")], "2022-12-31");
  assert.equal(dates[C.presetStart(dates, 29, "1")], "2022-05-31");
  assert.equal(C.presetStart(dates, 29, "10"), 0);
  assert.equal(C.rowOnOrBefore(dates, "2021-01-01"), 0);
  assert.equal(C.rowOnOrBefore(dates, "2020-01-01"), -1);
});

test("analyze: two years, one win, one loss", () => {
  const dates = monthEnds(2020, 12, 25); // Dec 2020 to Dec 2022
  // Index flat at 100 then 110 then 121; stock 100, 130, 117. Steps land on December.
  const step = (a, b, c) => dates.map((_, i) => (i < 12 ? a : i < 24 ? b : c));
  const r = C.analyze(step(100, 130, 117), step(100, 110, 121), dates, 0, 24, "calendar");
  assert.equal(r.periods, 2);
  assert.equal(r.hits, 1);
  assert.equal(r.hitRate, 0.5);
  near(r.totalReturn, 0.17);
  near(r.excess, 1.17 / 1.21 - 1);
  near(r.calendar[0].excess, 1.3 / 1.1 - 1);
  near(r.calendar[1].excess, 0.9 / 1.1 - 1);
  near(r.risk.drawdown, -0.1);
  assert.equal(r.beat, false);
  assert.equal(r.moreRisk, false); // it did not beat, so the flag stays off
});

test("analyze: a late starter is compared with the index over its own dates only", () => {
  const dates = monthEnds(2020, 12, 37);
  const index = dates.map((_, i) => 100 + i);
  const stock = dates.map((_, i) => (i < 12 ? null : i < 36 ? 50 : 100));
  const r = C.analyze(stock, index, dates, 0, 36, "calendar");
  assert.equal(r.first, 12);
  assert.equal(r.fullWindow, false);
  assert.equal(r.periods, 2); // 2022 and 2023, never 2021
  near(r.indexReturn, 136 / 112 - 1);
  assert.equal(r.moreRisk, true); // doubled in one jump: beats with more volatility
});

test("analyze: no price at the end of the window means no result", () => {
  const dates = monthEnds(2020, 12, 3);
  assert.equal(C.analyze([1, 2, null], [1, 1, 1], dates, 0, 2, "calendar"), null);
});

test("CSV round trip keeps quotes and commas", () => {
  const rows = [["a", 'He said "hi"'], ["Tyson, Inc.", "1"]];
  assert.deepEqual(C.parseCsv(C.toCsv(rows)), rows);
});
