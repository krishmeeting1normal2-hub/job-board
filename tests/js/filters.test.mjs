// Run with: node --test tests/js
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const F = require("../../site/filters.js");  // run from tests/js
const TODAY = "2026-11-27";
const KEYS = ["bangalore", "chennai", "coimbatore", "hyderabad", "other"];

const jobs = [
  { id: "1", title: "Java Developer", company: "Acme", location: "Bengaluru", tags: ["bangalore"], posted: "2026-11-27", found: "2026-11-27", level: "experienced", mode: "hybrid", skills: ["Java", "SQL"], score: 80 },
  { id: "2", title: "QA Engineer", company: "Beta", location: "Chennai", tags: ["chennai"], posted: null, found: "2026-11-26", level: "experienced", mode: "onsite", skills: ["Selenium"], score: 56 },
  { id: "3", title: "Graduate Trainee", company: "Gamma", location: "Coimbatore", tags: ["coimbatore"], posted: "2026-11-20", found: "2026-11-25", level: "fresher", mode: null, skills: ["Java"], score: 92 },
  { id: "4", title: "Data Analyst", company: "Delta", location: "Bangalore / Pune", tags: ["bangalore", "other"], posted: "2026-11-01", found: "2026-11-02", level: "experienced", mode: "remote", skills: ["SQL", "Power BI"], score: 60 },
  { id: "5", title: "DevOps Engineer", company: "Acme", location: "Hyderabad", tags: ["hyderabad"], posted: "2026-11-24", found: "2026-11-24", level: "experienced", mode: "remote", skills: ["AWS"], score: 70 },
];

test("default view: newest first, last 30 days", () => {
  const out = F.applyFilters(jobs, F.emptyState(), TODAY);
  assert.deepEqual(out.map((j) => j.id), ["1", "2", "5", "3", "4"]);
});

test("location filter, one or several cities", () => {
  const s = F.emptyState();
  s.locs = ["chennai", "coimbatore"];
  assert.deepEqual(F.applyFilters(jobs, s, TODAY).map((j) => j.id), ["2", "3"]);
  s.locs = ["other"];
  assert.deepEqual(F.applyFilters(jobs, s, TODAY).map((j) => j.id), ["4"]);
});

test("posting date: today and last 3 days", () => {
  const s = F.emptyState();
  s.days = 1;
  assert.deepEqual(F.applyFilters(jobs, s, TODAY).map((j) => j.id), ["1"]);
  s.days = 3;
  assert.deepEqual(F.applyFilters(jobs, s, TODAY).map((j) => j.id), ["1", "2"]);
  s.days = 7;
  assert.deepEqual(F.applyFilters(jobs, s, TODAY).map((j) => j.id), ["1", "2", "5"]);   // job 3 (20 Nov) is outside 21–27 Nov
});

test("work mode filter and best-match sorting", () => {
  const t = F.emptyState();
  t.mode = "remote";
  assert.deepEqual(F.applyFilters(jobs, t, TODAY).map((j) => j.id), ["5", "4"]);
  const s = F.emptyState();
  s.sort = "match";
  assert.deepEqual(F.applyFilters(jobs, s, TODAY).map((j) => j.id), ["3", "1", "5", "4", "2"]);
});

test("location button counts follow the other filters", () => {
  const s = F.emptyState();
  assert.deepEqual(F.locationCounts(jobs, s, TODAY, KEYS), { all: 5, bangalore: 2, chennai: 1, coimbatore: 1, hyderabad: 1, other: 1 });
  s.days = 3;
  assert.deepEqual(F.locationCounts(jobs, s, TODAY, KEYS), { all: 2, bangalore: 1, chennai: 1, coimbatore: 0, hyderabad: 0, other: 0 });
});

test("filters survive in the page address (shareable links)", () => {
  const s = F.parseState("?loc=chennai,COIMBATORE,mars&days=1&mode=remote&sort=match", KEYS);
  assert.deepEqual(s, { locs: ["chennai", "coimbatore"], days: 1, mode: "remote", sort: "match" });
  assert.equal(F.stateToQuery(s), "?loc=chennai%2Ccoimbatore&days=1&mode=remote&sort=match");
  assert.equal(F.stateToQuery(F.emptyState()), "");
  assert.equal(F.parseState("?days=99", KEYS).days, 30);
});

test("day groups and labels", () => {
  const groups = F.groupByDay(F.applyFilters(jobs, F.emptyState(), TODAY), TODAY);
  assert.deepEqual(groups.map((g) => [g.label, g.jobs.length]), [["Today", 1], ["Yesterday", 1], ["Tue 24 Nov", 1], ["Fri 20 Nov", 1], ["Sun 1 Nov", 1]]);
});

test("experience text and today's date in India", () => {
  assert.equal(F.expText(3, null), "3+ yrs");
  assert.equal(F.expText("2.0", "4.0"), "2–4 yrs");
  assert.equal(F.expText(0, 1), "0–1 yrs");
  assert.equal(F.expText(null, null), "");
  // 20:00 UTC on 26 Nov is 01:30 on 27 Nov in India
  assert.equal(F.todayIn(330, new Date("2026-11-26T20:00:00Z")), "2026-11-27");
});
