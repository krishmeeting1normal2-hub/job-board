/* A candidate's job board: only the jobs matched to their profile, with location / date / work mode filters. */
(function () {
  "use strict";
  const P = window.Portal;
  const F = window.JobFilters;
  const PAGE = 40;
  const IST_MINUTES = 330;
  const POLL_MS = window.__portalPollMs || 20000;
  const $ = (id) => document.getElementById(id);
  const MODE = { remote: "Remote", hybrid: "Hybrid", onsite: "On-site" };
  const DAY_LABEL = { 1: "Today", 3: "3 days", 7: "7 days", 30: "30 days" };

  let me = null;
  let jobs = [];
  let keys = [];
  let names = {};
  let state = F.emptyState();
  let shown = PAGE;
  let today = F.todayIn(IST_MINUTES);
  let pollTimer = null;
  P.setTitle("My jobs");

  const num = (n) => Number(n).toLocaleString("en-IN");
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "#");

  function renderLocations() {
    const counts = F.locationCounts(jobs, state, today, keys);
    const buttons = [["all", "All India", counts.all]].concat(keys.map((k) => [k, names[k], counts[k]]));
    $("locations").innerHTML = buttons.map(([k, label, n]) => {
      const pressed = k === "all" ? state.locs.length === 0 : state.locs.includes(k);
      return `<button type="button" class="loc" data-loc="${k}" aria-pressed="${pressed}" data-empty="${n === 0}">
        <span class="loc-name">${P.esc(label)}</span><span class="loc-count">${num(n)}</span></button>`;
    }).join("");
  }

  function renderDays() {
    $("days").innerHTML = F.DAY_OPTIONS.map((d) =>
      `<button type="button" data-days="${d}" aria-pressed="${state.days === d}">${DAY_LABEL[d]}</button>`).join("");
  }

  function jobHtml(j) {
    const exp = F.expText(j.exp_min, j.exp_max);
    const chips = [`<span class="chip chip-band chip-${P.esc(j.band).toLowerCase()}">${P.esc(F.BAND_LABEL[j.band] || j.band)}</span>`];
    if (j.found === today) chips.push('<span class="chip chip-new">New</span>');
    if (j.level === "fresher") chips.push('<span class="chip chip-fresher">Freshers</span>');
    else if (exp) chips.push(`<span class="chip">${P.esc(exp)}</span>`);
    if (j.mode) chips.push(`<span class="chip">${MODE[j.mode] || ""}</span>`);
    const have = new Set((j.matched_skills || []).map((s) => s.toLowerCase()));
    (j.skills || []).slice(0, 6).forEach((s) =>
      chips.push(`<span class="chip${have.has(s.toLowerCase()) ? " chip-have" : ""}" title="${have.has(s.toLowerCase()) ? "In your profile" : "Asked for in this job"}">${P.esc(s)}</span>`));
    return `<li class="job">
      <div>
        <div class="job-title">${P.esc(j.title)}</div>
        <div class="job-meta"><span class="company">${P.esc(j.company)}</span>, ${P.esc(j.location || "India")}</div>
        <div class="job-extra">${chips.join("")}</div>
      </div>
      <a class="apply" href="${P.esc(safeUrl(j.url))}" target="_blank" rel="noopener noreferrer"
         aria-label="Apply for ${P.esc(j.title)} at ${P.esc(j.company)} (opens company site)">Apply</a>
    </li>`;
  }

  function renderResults() {
    const list = F.applyFilters(jobs, state, today);
    const page = list.slice(0, shown);
    const where = state.locs.length ? state.locs.map((k) => names[k]).join(" and ") : "India";
    const when = state.days === 1 ? "posted today" : `from the last ${state.days} days`;
    $("count").textContent = list.length ? `${num(list.length)} ${list.length === 1 ? "job" : "jobs"} in ${where}, ${when}` : "";
    $("clear").hidden = !(state.locs.length || state.days !== 30 || state.mode);
    if (!list.length) {
      $("results").innerHTML = `<div class="empty"><h2>No jobs match these filters</h2>
        <p>${state.days < 30 ? "Try a longer date range or " : "Try "}another city.</p></div>`;
      $("more").hidden = true;
      return;
    }
    $("results").innerHTML = state.sort === "newest"
      ? F.groupByDay(page, today).map((g) => `<section class="day"><h2>${P.esc(g.label)}</h2><ul class="jobs">${g.jobs.map(jobHtml).join("")}</ul></section>`).join("")
      : `<section class="day"><ul class="jobs">${page.map(jobHtml).join("")}</ul></section>`;
    $("more").hidden = list.length <= shown;
    $("more").textContent = `Show more jobs (${num(list.length - shown)} left)`;
  }

  function render() {
    renderLocations();
    renderDays();
    renderResults();
  }

  function change(patch) {
    Object.assign(state, patch);
    shown = PAGE;
    try { history.replaceState(null, "", location.pathname + F.stateToQuery(state)); } catch { /* embedded viewer */ }
    render();
  }

  function bind() {
    $("locations").addEventListener("click", (e) => {
      const b = e.target.closest(".loc");
      if (!b) return;
      const k = b.dataset.loc;
      if (k === "all") return change({ locs: [] });
      const locs = state.locs.includes(k) ? state.locs.filter((x) => x !== k) : state.locs.concat(k);
      change({ locs: locs.length === keys.length ? [] : locs });
    });
    $("days").addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (b) change({ days: Number(b.dataset.days) });
    });
    ["mode", "sort"].forEach((id) => $(id).addEventListener("change", (e) => change({ [id]: e.target.value })));
    $("more").addEventListener("click", () => { shown += PAGE; renderResults(); });
    $("clear").addEventListener("click", () => {
      $("mode").value = "";
      $("sort").value = state.sort;
      change({ locs: [], days: 30, mode: "" });
    });
  }

  function describeProfile() {
    if (me.resume_status === "pending" && !me.profile_complete) return "Reading your resume. ";
    const v = P.profileView(me);
    const roles = v.roles.join(", ") || "roles from your skills";
    const exp = v.level === "fresher" ? "fresher" + (v.gradYear ? `, ${v.gradYear} graduate` : "")
      : `${v.years} ${v.years === 1 ? "year" : "years"} of experience`;
    return `Matched to ${v.source}: ${roles}; ${exp}. `;
  }
  const busy = () => me.needs_match || me.resume_status === "pending";

  async function loadJobs() {
    const { data, error } = await P.client.from("my_jobs").select("*").order("score", { ascending: false }).limit(2000);
    if (error) throw error;
    return data || [];
  }

  async function refreshMe() {
    const { data } = await P.client.from("candidates").select("*").maybeSingle();
    if (data) me = data;
  }

  function showWaiting() {
    $("headline").textContent = "Finding jobs for your profile";
    $("subline").innerHTML = `${P.esc(describeProfile())}<a href="profile.html">Edit profile</a>`;
    $("board").hidden = true;
    $("notice").hidden = false;
    let note = "This usually takes a few minutes. This page checks again by itself.";
    try { note = sessionStorage.getItem("board-note") || note; } catch { /* private mode */ }
    $("notice").textContent = note;
  }

  function showBoard() {
    clearInterval(pollTimer);
    $("notice").hidden = true;
    const first = (me.full_name || "").split(" ")[0];
    const newToday = jobs.filter((j) => j.found === today).length;
    $("headline").textContent = newToday ? `${num(newToday)} new ${newToday === 1 ? "job" : "jobs"} for you today`
      : `${first ? first + ", here are" : "Here are"} your jobs`;
    $("subline").innerHTML = `${P.esc(describeProfile())}${num(jobs.length)} open ${jobs.length === 1 ? "job" : "jobs"}. <a href="profile.html">Edit profile</a>`;
    $("board").hidden = false;
    if (!jobs.length) {
      $("locations").innerHTML = "";
      $("results").innerHTML = `<div class="empty"><h2>No matching jobs right now</h2>
        <p>New jobs are collected every morning. To see more, add related roles or more of your skills to your profile.</p></div>`;
      $("count").textContent = "";
      document.querySelector(".controls").hidden = true;
      return;
    }
    document.querySelector(".controls").hidden = false;
    render();
  }

  async function start() {
    if (!P.configured) return P.showSetupMessage($("setup"));
    const session = await P.requireSession();
    if (!session) return;
    $("logout").addEventListener("click", P.signOut);
    await refreshMe();
    if (!me) {
      $("setup").innerHTML = '<div class="note note-error">Your account could not be loaded. Log out and log in again.</div>';
      return;
    }
    if (!me.profile_complete && me.resume_status !== "pending") return P.go("profile.html?welcome=1");

    const labels = P.cfg.locations || ["Bangalore", "Chennai", "Coimbatore", "Hyderabad"];
    keys = labels.map((l) => l.toLowerCase()).concat("other");
    names = Object.fromEntries(labels.map((l) => [l.toLowerCase(), l]).concat([["other", "Other India"]]));
    state = F.parseState(location.search, keys);
    $("mode").value = state.mode;
    $("sort").value = state.sort;
    bind();

    try {
      jobs = await loadJobs();
    } catch (err) {
      $("setup").innerHTML = `<div class="note note-error">${P.esc(P.friendlyError(err.message))}</div>`;
      return;
    }
    if (busy() && !jobs.length) {
      showWaiting();
      let tries = 0;
      pollTimer = setInterval(async () => {
        tries += 1;
        await refreshMe();
        if (!busy() || tries > 45) {
          if (!me.profile_complete) return P.go("profile.html");   // the resume could not be read
          jobs = await loadJobs().catch(() => []);
          showBoard();
        }
      }, POLL_MS);
      return;
    }
    showBoard();
    if (busy()) {
      $("notice").hidden = false;
      $("notice").textContent = me.resume_status === "pending"
        ? "Your new resume is being read. Your list will update in a few minutes; refresh the page to see it."
        : "You changed your profile. Your list will update in a few minutes; refresh the page to see it.";
    }
  }

  window.addEventListener("pageshow", () => {
    const now = F.todayIn(IST_MINUTES);
    if (jobs.length && now !== today) { today = now; render(); }
  });
  start();
})();
