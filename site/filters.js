/* Pure filtering logic for a candidate's job board (no page access), so it can be tested with Node.
   Used by app.js in the browser as window.JobFilters. */
(function (root) {
  "use strict";

  const DAY_OPTIONS = [1, 3, 7, 30];
  const MODES = ["remote", "hybrid", "onsite"];

  function emptyState() {
    return { locs: [], days: 30, mode: "", sort: "newest" };
  }

  /** Read filters from a page address such as "?loc=chennai,coimbatore&days=1&sort=match". */
  function parseState(search, locationKeys) {
    const s = emptyState();
    const p = new URLSearchParams(search || "");
    const keys = new Set(locationKeys || []);
    if (p.get("loc")) s.locs = p.get("loc").split(",").map((x) => x.trim().toLowerCase()).filter((x) => keys.has(x));
    const d = parseInt(p.get("days") || "", 10);
    if (DAY_OPTIONS.includes(d)) s.days = d;
    if (MODES.includes(p.get("mode"))) s.mode = p.get("mode");
    if (p.get("sort") === "match") s.sort = "match";
    return s;
  }

  function stateToQuery(s) {
    const p = new URLSearchParams();
    if (s.locs.length) p.set("loc", s.locs.join(","));
    if (s.days !== 30) p.set("days", String(s.days));
    if (s.mode) p.set("mode", s.mode);
    if (s.sort !== "newest") p.set("sort", s.sort);
    const q = p.toString();
    return q ? "?" + q : "";
  }

  function addDays(iso, n) {
    const d = new Date(iso + "T00:00:00Z");
    d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
  }

  /** The date a job is listed under: the company's posting date, else the day it was first found. */
  function jobDate(j) {
    return j.posted || j.found;
  }

  function passesOthers(j, s, today) {
    if (jobDate(j) < addDays(today, -(s.days - 1))) return false;
    if (s.mode && j.mode !== s.mode) return false;
    return true;
  }

  function passesLocation(j, s) {
    return !s.locs.length || s.locs.some((l) => (j.tags || []).includes(l));
  }

  function byNewest(a, b) {
    return jobDate(b) > jobDate(a) ? 1 : jobDate(b) < jobDate(a) ? -1 : (b.score || 0) - (a.score || 0);
  }

  function applyFilters(jobs, s, today) {
    const out = jobs.filter((j) => passesLocation(j, s) && passesOthers(j, s, today));
    if (s.sort === "match") out.sort((a, b) => (b.score || 0) - (a.score || 0) || byNewest(a, b));
    else out.sort(byNewest);
    return out;
  }

  function locationCounts(jobs, s, today, keys) {
    const counts = { all: 0 };
    keys.forEach((k) => (counts[k] = 0));
    jobs.forEach((j) => {
      if (!passesOthers(j, s, today)) return;
      counts.all += 1;
      (j.tags || []).forEach((t) => { if (t in counts) counts[t] += 1; });
    });
    return counts;
  }

  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

  function dayLabel(iso, today) {
    if (iso === today) return "Today";
    if (iso === addDays(today, -1)) return "Yesterday";
    const d = new Date(iso + "T00:00:00Z");
    return `${WEEKDAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
  }

  function groupByDay(jobs, today) {
    const groups = [];
    jobs.forEach((j) => {
      const label = dayLabel(jobDate(j), today);
      const last = groups[groups.length - 1];
      if (last && last.label === label) last.jobs.push(j);
      else groups.push({ label, jobs: [j] });
    });
    return groups;
  }

  function expText(min, max) {
    if (min === null || min === undefined) return "";
    const lo = Number(min), hi = max === null || max === undefined ? null : Number(max);
    if (lo === 0 && (hi === 1 || hi === 0)) return "0–1 yrs";
    if (hi !== null && hi !== lo) return `${lo}–${hi} yrs`;
    return `${lo}+ yrs`;
  }

  const BAND_LABEL = { Excellent: "Strong match", Good: "Good match", Potential: "Possible match" };

  function todayIn(tzOffsetMinutes, now) {
    const t = (now || new Date()).getTime() + tzOffsetMinutes * 60000;
    return new Date(t).toISOString().slice(0, 10);
  }

  const api = { DAY_OPTIONS, BAND_LABEL, emptyState, parseState, stateToQuery, applyFilters, locationCounts,
    groupByDay, dayLabel, expText, jobDate, addDays, todayIn };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.JobFilters = api;
})(typeof window !== "undefined" ? window : globalThis);
