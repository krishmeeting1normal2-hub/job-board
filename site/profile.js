/* Candidate profile: roles, skills, fresher / experienced. Saving it queues the candidate's job matching. */
(function () {
  "use strict";
  const P = window.Portal;
  const $ = (id) => document.getElementById(id);
  const MAX_ROLES = 3;
  const SKILLS = ["Java", "Spring Boot", "Microservices", "Hibernate", "SQL", "MySQL", "PostgreSQL", "Oracle", "MongoDB",
    "REST API", "Python", "Django", "Flask", "FastAPI", "Pandas", "NumPy", "Machine Learning", "Deep Learning",
    "JavaScript", "TypeScript", "React", "Angular", "Vue", "Node.js", "Express", "HTML", "CSS", "C#", ".NET",
    "ASP.NET", "C++", "Go", "Kotlin", "Swift", "Android", "Flutter", "AWS", "Azure", "Google Cloud", "Docker",
    "Kubernetes", "Jenkins", "Terraform", "Linux", "Git", "Selenium", "TestNG", "Cypress", "Playwright",
    "Manual Testing", "API Testing", "Postman", "Excel", "Power BI", "Tableau", "Spark", "Kafka", "Airflow"];
  const MAX_BYTES = 2 * 1024 * 1024;
  const POLL_MS = window.__portalPollMs || 5000;
  const TYPES = { pdf: "application/pdf", docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" };
  let skills = [];
  let me = null;
  let pollTimer = null;
  P.setTitle("Your profile");

  function err(id, msg) {
    $(id).textContent = msg || "";
    $(id).hidden = !msg;
  }

  function drawSkills() {
    const box = $("skill-box");
    box.querySelectorAll(".tag").forEach((t) => t.remove());
    const input = $("skill-input");
    skills.forEach((s) => {
      const t = document.createElement("span");
      t.className = "tag";
      t.innerHTML = `${P.esc(s)}<button type="button" aria-label="Remove ${P.esc(s)}">×</button>`;
      t.querySelector("button").addEventListener("click", () => { skills = skills.filter((x) => x !== s); drawSkills(); });
      box.insertBefore(t, input);
    });
  }
  function addSkills(text) {
    text.split(",").map((s) => s.trim()).filter(Boolean).forEach((s) => {
      if (!skills.some((x) => x.toLowerCase() === s.toLowerCase()) && s.length <= 40) skills.push(s);
    });
    $("skill-input").value = "";
    drawSkills();
  }

  function selectedRoles() {
    return [...document.querySelectorAll('#roles input:checked')].map((i) => i.value);
  }
  function showLevel() {
    const lvl = document.querySelector('input[name="level"]:checked')?.value;
    $("exp-fields").hidden = lvl !== "experienced";
    $("fresher-fields").hidden = lvl !== "fresher";
  }

  // ------------------------------------------------------------------ resume
  function list(items) {
    return items && items.length ? `<span class="chips">${items.map((x) => `<span class="chip">${P.esc(x)}</span>`).join("")}</span>` : "-";
  }
  const ACRONYMS = new Set(["aws", "gcp", "sql", "api", "rest api", "html", "css", "php", "etl", "sap", "ui", "ux", "ml", "ai",
    "nlp", "jdbc", "jsp", "mvc", "oop", "ci/cd", "tdd", "bdd", "erp", "crm", "ios", "sdet", "dbms", "rdbms", "ssis", "ssrs"]);
  const SPECIAL = { "node.js": "Node.js", "react.js": "React.js", ".net": ".NET", "asp.net": "ASP.NET", "c#": "C#", "c++": "C++",
    "javascript": "JavaScript", "typescript": "TypeScript", "mysql": "MySQL", "postgresql": "PostgreSQL", "mongodb": "MongoDB",
    "power bi": "Power BI", "github": "GitHub", "gitlab": "GitLab", "testng": "TestNG", "numpy": "NumPy", "fastapi": "FastAPI", "rest assured": "REST Assured" };
  const titleCase = (s) => {
    const k = String(s).toLowerCase();
    if (SPECIAL[k]) return SPECIAL[k];
    if (ACRONYMS.has(k)) return k.toUpperCase();
    return k.replace(/(^|[\s/-])([a-z])/g, (m, a, c) => a + c.toUpperCase());
  };

  function drawResume() {
    const st = $("resume-status");
    const name = me.resume_name || "your resume";
    st.className = "resume-status";
    $("resume-found").hidden = true;
    $("resume-go").hidden = true;
    err("resume-error");
    $("resume-btn-label").textContent = me.resume_path ? "Replace resume" : "Upload resume";
    if (me.resume_status === "pending") {
      st.classList.add("is-pending");
      st.textContent = `Reading ${name}. This usually takes 1 to 3 minutes; you can leave this page.`;
    } else if (me.resume_status === "failed") {
      st.textContent = `${name} could not be read.`;
      err("resume-error", (me.resume_error || "Please try another file.") + " You can also fill in the form below.");
    } else if (me.resume_status === "done" && me.resume_data) {
      const r = me.resume_data;
      st.classList.add("is-done");
      st.textContent = `Read ${name}`;
      const years = r.level === "fresher" ? "Fresher" : `${r.years} ${r.years === 1 ? "year" : "years"}`;
      const edu = (r.degrees || []).join(", ") + (r.grad_year ? ` (${r.grad_year})` : "");
      $("resume-found").innerHTML = `<p class="muted small">Found in your resume:</p><dl>
        <dt>Experience</dt><dd>${P.esc(years)}</dd>
        <dt>Suggested roles</dt><dd>${list(r.target_roles)}</dd>
        <dt>Previous roles</dt><dd>${list(r.previous_roles)}</dd>
        <dt>Skills</dt><dd>${list((r.skills || []).map(titleCase))}</dd>
        <dt>Tools</dt><dd>${list((r.tools || []).map(titleCase))}</dd>
        <dt>Education</dt><dd>${P.esc(edu || "-")}</dd></dl>`;
      $("resume-found").hidden = false;
      $("resume-go").hidden = !me.profile_complete;
    } else {
      st.textContent = "No resume uploaded yet.";
    }
  }

  /** Fill only the fields the candidate left empty; never overwrite their own answers. */
  function prefill(r) {
    let changed = false;
    if (!selectedRoles().length && (r.target_roles || []).length) {
      document.querySelectorAll("#roles input").forEach((i) => { i.checked = r.target_roles.includes(i.value); });
      changed = true;
    }
    const before = skills.length;
    (r.skills || []).forEach((sk) => {
      const label = titleCase(sk);
      if (!skills.some((x) => x.toLowerCase() === sk.toLowerCase())) skills.push(label);
    });
    if (skills.length !== before) { drawSkills(); changed = true; }
    if (!document.querySelector('input[name="level"]:checked') && r.level) {
      document.querySelector(`input[name="level"][value="${r.level}"]`).checked = true;
      showLevel();
      if (r.level === "experienced") $("years").value = r.years;
      changed = true;
    }
    if (!$("grad").value && r.grad_year) $("grad").value = r.grad_year;
    if (!$("degree").value && (r.degrees || []).length) $("degree").value = r.degrees[0];
    return changed;
  }

  async function pollResume() {
    clearInterval(pollTimer);
    let tries = 0;
    pollTimer = setInterval(async () => {
      tries += 1;
      const { data } = await P.client.from("candidates").select("*").maybeSingle();
      if (data) me = data;
      if (me.resume_status !== "pending" || tries > 60) {
        clearInterval(pollTimer);
        drawResume();
        if (me.resume_status === "done" && prefill(me.resume_data || {})) {
          P.toast("Your resume was read. Empty fields below were filled in from it: check them and save.");
        }
      }
    }, POLL_MS);
  }

  async function upload(file, uid) {
    err("resume-error");
    const ext = (file.name.split(".").pop() || "").toLowerCase();
    if (!TYPES[ext]) return err("resume-error", "Please choose a PDF or Word (.docx) file. Older .doc files: save as .docx first.");
    if (file.size > MAX_BYTES) return err("resume-error", "This file is larger than 2 MB. Please upload a smaller file.");
    if (file.size === 0) return err("resume-error", "This file is empty.");
    const st = $("resume-status");
    st.className = "resume-status is-pending";
    st.textContent = `Uploading ${file.name}...`;
    $("resume-file").disabled = true;
    // a new name each time, so a replaced file is always read again
    const path = `${uid}/resume-${Date.now()}.${ext}`;
    const old = me.resume_path;
    try {
      const up = await P.client.storage.from("resumes").upload(path, file, { contentType: TYPES[ext], upsert: false });
      if (up.error) throw up.error;
      const { error } = await P.client.from("candidates").update({ resume_path: path, resume_name: file.name.slice(0, 120) }).eq("id", uid);
      if (error) throw error;
      if (old && old !== path) await P.client.storage.from("resumes").remove([old]).catch(() => null);
      const { data } = await P.client.from("candidates").select("*").maybeSingle();
      if (data) me = data;
      try { await P.client.functions.invoke("refresh-my-jobs", { body: {} }); } catch { /* the hourly run reads it */ }
      drawResume();
      pollResume();
    } catch (e) {
      drawResume();
      err("resume-error", P.friendlyError(e.message || String(e)));
    } finally {
      $("resume-file").disabled = false;
      $("resume-file").value = "";
    }
  }

  async function start() {
    if (!P.configured) return P.showSetupMessage($("setup"));
    const session = await P.requireSession();
    if (!session) return;
    $("logout").addEventListener("click", P.signOut);

    const { data, error } = await P.client.from("candidates").select("*").maybeSingle();
    me = data;
    if (error || !me) {
      $("setup").innerHTML = `<div class="note note-error">${P.esc(P.friendlyError(error?.message || "Your profile could not be loaded."))}</div>`;
      return;
    }
    const welcome = new URLSearchParams(location.search).has("welcome") || !me.profile_complete;
    if (welcome) {
      $("p-title").textContent = "Welcome! Upload your resume to get started";
      $("p-sub").textContent = "Your job list is built from your resume. You can also choose roles and add skills yourself.";
      $("save").textContent = "Save and show my jobs";
    } else {
      $("save").textContent = "Save changes";
    }

    const roles = (P.cfg.roles || []).slice();
    (me.preferred_roles || []).forEach((r) => { if (!roles.includes(r)) roles.push(r); });
    $("roles").innerHTML = roles.map((r, i) =>
      `<label class="role"><input type="checkbox" value="${P.esc(r)}" id="role${i}"${(me.preferred_roles || []).includes(r) ? " checked" : ""}> ${P.esc(r)}</label>`).join("");
    $("roles").addEventListener("change", (e) => {
      if (selectedRoles().length > MAX_ROLES) {
        e.target.checked = false;
        err("roles-error", `Choose at most ${MAX_ROLES} roles.`);
      } else err("roles-error");
    });

    $("skill-list").innerHTML = SKILLS.map((s) => `<option value="${P.esc(s)}">`).join("");
    skills = (me.skills || []).slice();
    drawSkills();
    const input = $("skill-input");
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === ",") { e.preventDefault(); if (input.value.trim()) addSkills(input.value); }
      else if (e.key === "Backspace" && !input.value && skills.length) { skills.pop(); drawSkills(); }
    });
    input.addEventListener("change", () => input.value.trim() && SKILLS.includes(input.value.trim()) && addSkills(input.value));
    input.addEventListener("blur", () => input.value.trim() && addSkills(input.value));

    if (me.level) document.querySelector(`input[name="level"][value="${me.level}"]`).checked = true;
    document.querySelectorAll('input[name="level"]').forEach((r) => r.addEventListener("change", showLevel));
    showLevel();
    $("years").value = me.level === "experienced" ? me.experience_years : "";
    $("grad").value = me.grad_year || "";
    $("degree").value = me.degree || "";
    $("name").value = me.full_name || "";
    $("phone").value = me.phone || "";
    $("email-line").textContent = `Logged in as ${me.email}`;
    $("profile-form").hidden = false;

    drawResume();
    $("resume-file").addEventListener("change", (e) => { const f = e.target.files[0]; if (f) upload(f, session.user.id); });
    $("resume-jobs").addEventListener("click", () => P.go("index.html"));
    if (me.resume_status === "pending") pollResume();

    $("profile-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      ["roles-error", "skills-error", "level-error", "save-error"].forEach((id) => err(id));
      const r = selectedRoles();
      const lvl = document.querySelector('input[name="level"]:checked')?.value;
      if (input.value.trim()) addSkills(input.value);
      let bad = false;
      const cv = me.resume_status === "done" || me.resume_status === "pending";
      const hint = cv ? "" : " Or upload your resume above.";
      if (!r.length && !cv) { err("roles-error", "Choose at least one role." + hint); bad = true; }
      if (skills.length < 2 && !cv) { err("skills-error", "Add at least two skills." + hint); bad = true; }
      if (!lvl && !cv) { err("level-error", "Choose Fresher or Experienced." + hint); bad = true; }
      const years = Number($("years").value);
      if (lvl === "experienced" && (!$("years").value || years < 0 || years > 50)) { err("level-error", "Enter your total experience in years, for example 2.5."); bad = true; }
      const grad = $("grad").value ? Number($("grad").value) : null;
      if (lvl === "fresher" && grad !== null && (grad < 1990 || grad > 2100)) { err("level-error", "Enter a valid graduation year."); bad = true; }
      if (bad) return;
      const btn = $("save");
      const label = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Saving...";
      const { error: saveErr } = await P.client.from("candidates").update({
        preferred_roles: r, skills, level: lvl || null,
        experience_years: lvl === "experienced" ? Math.round(years * 2) / 2 : 0,
        grad_year: lvl === "fresher" ? grad : null, degree: lvl === "fresher" ? ($("degree").value.trim() || null) : null,
        full_name: $("name").value.trim() || null, phone: $("phone").value.trim() || null,
      }).eq("id", session.user.id);
      if (saveErr) {
        btn.disabled = false;
        btn.textContent = label;
        return err("save-error", P.friendlyError(saveErr.message));
      }
      let note = "Saved. Your jobs will update within the hour.";
      try {
        const { data } = await P.client.functions.invoke("refresh-my-jobs", { body: {} });
        if (data?.note) note = data.note;
      } catch { /* the hourly run will pick it up */ }
      try { sessionStorage.setItem("board-note", note); } catch { /* private mode */ }
      P.go("index.html?preparing=1");
    });
  }
  start();
})();
