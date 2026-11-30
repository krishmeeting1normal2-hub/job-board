// Loads the portal pages in a simulated browser (jsdom) with a fake Supabase, and clicks through them.
// Run from tests/js with: npm test
import { after, test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";

const SITE = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "site");
const today = new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);
const daysAgo = (n) => { const d = new Date(today + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() - n); return d.toISOString().slice(0, 10); };
const tick = (ms = 40) => new Promise((r) => setTimeout(r, ms));
const windows = [];
const plain = (x) => JSON.parse(JSON.stringify(x));   // objects made inside the page come from another "realm"
after(() => windows.forEach((w) => w.close()));

const CONFIG = { supabaseUrl: "https://demo.supabase.co", supabaseAnonKey: "anon", title: "Placement Job Board",
  locations: ["Bangalore", "Chennai", "Coimbatore", "Hyderabad"],
  roles: ["Java Developer", "Python Developer", "QA / Test Automation Engineer", "Data Analyst", "DevOps / Cloud Engineer"] };

const MY_JOBS = [
  { id: "1", title: "Java Developer", company: "Acme", location: "Bengaluru", tags: ["bangalore"], url: "https://acme.example/apply/1", posted: today, found: today, level: "experienced", exp_min: 3, exp_max: null, skills: ["Java", "Spring Boot", "AWS"], matched_skills: ["java", "spring boot"], mode: "hybrid", score: 86, band: "Excellent" },
  { id: "2", title: "Java Full Stack Developer", company: "Beta", location: "Chennai", tags: ["chennai"], url: "https://beta.example/2", posted: null, found: daysAgo(1), level: "experienced", exp_min: 2, exp_max: 4, skills: ["Java", "React"], matched_skills: ["java"], mode: "onsite", score: 72, band: "Good" },
  { id: "3", title: "Associate Java Developer <b>", company: "Gamma", location: "Coimbatore", tags: ["coimbatore"], url: "javascript:alert(1)", posted: daysAgo(2), found: daysAgo(2), level: "experienced", exp_min: 0, exp_max: 2, skills: ["Java"], matched_skills: ["java"], mode: null, score: 90, band: "Excellent" },
  { id: "4", title: "Senior Java Developer", company: "Delta", location: "Pune", tags: ["other"], url: "https://delta.example/4", posted: daysAgo(10), found: daysAgo(10), level: "experienced", exp_min: 5, exp_max: null, skills: ["Java", "Kafka"], matched_skills: ["java"], mode: "remote", score: 60, band: "Potential" },
];

function fakeSupabase({ session = null, me = null, jobs = [] } = {}) {
  const log = { updates: [], invokes: [], otp: [], verify: [], password: [], signOut: 0, uploads: [], removed: [] };
  const tables = { candidates: () => me, my_jobs: () => jobs };
  function builder(table) {
    let op = "select", values = null;
    const b = {
      select() { return b; }, order() { return b; }, limit() { return b; },
      eq() { return b; },
      update(v) { op = "update"; values = v; return b; },
      maybeSingle() { return Promise.resolve({ data: tables[table]() ?? null, error: null }); },
      then(res, rej) {
        if (op === "update") {
          log.updates.push({ table, values });
          // same effects as the database trigger
          if (me && values.resume_path) Object.assign(me, values, { resume_status: "pending", needs_match: true });
          else if (me) Object.assign(me, values, { profile_complete: true, needs_match: true });
          return Promise.resolve({ error: null }).then(res, rej);
        }
        return Promise.resolve({ data: tables[table](), error: null }).then(res, rej);
      },
    };
    return b;
  }
  const client = {
    auth: {
      getSession: async () => ({ data: { session } }),
      signInWithPassword: async ({ email, password }) =>
        password === "Right123" ? ((session = { user: { id: "u1", email } }), { error: null }) : { error: { message: "Invalid login credentials" } },
      signInWithOtp: async (args) => { log.otp.push(args); return { error: null }; },
      verifyOtp: async (args) => { log.verify.push(args); return args.token === "123456" ? { error: null } : { error: { message: "Token has expired or is invalid" } }; },
      updateUser: async (args) => { log.password.push(args.password); return { error: null }; },
      signOut: async () => { log.signOut += 1; },
    },
    from: (t) => builder(t),
    storage: { from: (bucket) => ({
      upload: async (path, file, opts) => { log.uploads.push({ bucket, path, size: file.size, type: opts.contentType }); return { data: { path }, error: null }; },
      remove: async (paths) => { log.removed.push(...paths); return { error: null }; },
    }) },
    functions: { invoke: async (name, opts) => { log.invokes.push({ name, opts }); return { data: { note: "Finding jobs for your profile." } }; } },
  };
  return { client, log };
}

async function open(page, fake, query = "") {
  const scripts = { "login.html": ["common.js", "login.js"], "profile.html": ["common.js", "profile.js"],
    "index.html": ["common.js", "filters.js", "app.js"] }[page];
  let html = readFileSync(join(SITE, page), "utf8").replace(/<script src="[^"]+"><\/script>\s*/g, "");
  html = html.replace("</body>", `<script>window.APP_CONFIG = ${JSON.stringify(CONFIG)};</script>` +
    scripts.map((s) => `<script>${readFileSync(join(SITE, s), "utf8")}</script>`).join("") + "</body>");
  const nav = [];
  const dom = new JSDOM(html, {
    url: `http://localhost:8000/${page}${query}`, runScripts: "dangerously", pretendToBeVisual: true,
    beforeParse(w) {
      w.supabase = { createClient: () => fake.client };
      w.__portalNavigate = (u) => nav.push(u);
      w.__portalPollMs = 30;
    },
  });
  windows.push(dom.window);
  await tick();
  return { w: dom.window, doc: dom.window.document, nav };
}

const ME = () => ({ id: "u1", email: "asha@test.local", full_name: "Asha Rao", preferred_roles: ["Java Developer"], skills: ["Java", "Spring Boot", "SQL"],
  level: "experienced", experience_years: 2.5, grad_year: null, degree: null, profile_complete: true, needs_match: false });
const titles = (doc) => [...doc.querySelectorAll(".job-title")].map((e) => e.textContent);
const loc = (doc, k) => doc.querySelector(`.loc[data-loc="${k}"]`);

// ------------------------------------------------------------------ job board
test("board sends logged-out visitors to the login page", async () => {
  const { nav } = await open("index.html", fakeSupabase());
  assert.deepEqual(nav, ["login.html?next=index.html"]);
});

test("board sends new candidates to their profile first", async () => {
  const me = ME();
  me.profile_complete = false;
  const { nav } = await open("index.html", fakeSupabase({ session: { user: { id: "u1" } }, me }));
  assert.deepEqual(nav, ["profile.html?welcome=1"]);
});

test("board shows only the candidate's matched jobs, newest first, with location counts", async () => {
  const { doc } = await open("index.html", fakeSupabase({ session: { user: { id: "u1" } }, me: ME(), jobs: MY_JOBS }));
  assert.deepEqual(titles(doc), ["Java Developer", "Java Full Stack Developer", "Associate Java Developer <b>", "Senior Java Developer"]);
  assert.equal(doc.getElementById("headline").textContent, "1 new job for you today");
  assert.match(doc.getElementById("subline").textContent, /Matched to your profile: Java Developer; 2.5 years of experience/);
  const counts = [...doc.querySelectorAll(".loc")].map((b) => [b.dataset.loc, b.querySelector(".loc-count").textContent]);
  assert.deepEqual(counts, [["all", "4"], ["bangalore", "1"], ["chennai", "1"], ["coimbatore", "1"], ["hyderabad", "0"], ["other", "1"]]);
  assert.deepEqual([...doc.querySelectorAll(".chip-band")].map((c) => c.textContent),
    ["Strong match", "Good match", "Strong match", "Possible match"]);
  // no search box and no fresher / experienced filter
  assert.equal(doc.querySelector('input[type="search"]'), null);
  assert.equal(doc.getElementById("level"), null);
});

test("location, date, work mode and sort filters", async () => {
  const { doc } = await open("index.html", fakeSupabase({ session: { user: { id: "u1" } }, me: ME(), jobs: MY_JOBS }));
  loc(doc, "chennai").click();
  loc(doc, "coimbatore").click();
  assert.deepEqual(titles(doc), ["Java Full Stack Developer", "Associate Java Developer <b>"]);
  loc(doc, "all").click();
  doc.querySelector('#days button[data-days="1"]').click();
  assert.deepEqual(titles(doc), ["Java Developer"]);
  doc.querySelector('#days button[data-days="30"]').click();
  const mode = doc.getElementById("mode");
  mode.value = "remote";
  mode.dispatchEvent(new doc.defaultView.Event("change"));
  assert.deepEqual(titles(doc), ["Senior Java Developer"]);
  doc.getElementById("clear").click();
  const sort = doc.getElementById("sort");
  sort.value = "match";
  sort.dispatchEvent(new doc.defaultView.Event("change"));
  assert.deepEqual(titles(doc), ["Associate Java Developer <b>", "Java Developer", "Java Full Stack Developer", "Senior Java Developer"]);
});

test("apply links open the company site; unsafe links and text are neutralised", async () => {
  const { doc } = await open("index.html", fakeSupabase({ session: { user: { id: "u1" } }, me: ME(), jobs: MY_JOBS }));
  const links = [...doc.querySelectorAll("a.apply")];
  assert.equal(links[0].href, "https://acme.example/apply/1");
  assert.equal(links[0].target, "_blank");
  assert.match(links[0].rel, /noopener/);
  assert.equal(links.find((a) => a.getAttribute("aria-label").includes("Associate")).getAttribute("href"), "#");
  assert.equal(doc.querySelectorAll(".job-title b").length, 0);
});

test("after a profile change the board says jobs are being prepared", async () => {
  const me = ME();
  me.needs_match = true;
  const { doc } = await open("index.html", fakeSupabase({ session: { user: { id: "u1" } }, me, jobs: [] }));
  assert.equal(doc.getElementById("headline").textContent, "Finding jobs for your profile");
  assert.equal(doc.getElementById("board").hidden, true);
});

test("log out", async () => {
  const fake = fakeSupabase({ session: { user: { id: "u1" } }, me: ME(), jobs: MY_JOBS });
  const { doc, nav } = await open("index.html", fake);
  doc.getElementById("logout").click();
  await tick();
  assert.equal(fake.log.signOut, 1);
  assert.equal(nav.at(-1), "login.html");
});

// ------------------------------------------------------------------ login and sign up
test("login: wrong password shows a clear error; right password opens the board", async () => {
  const { doc, nav } = await open("login.html", fakeSupabase());
  doc.getElementById("login-email").value = "Asha@Test.local";
  doc.getElementById("login-password").value = "nope";
  doc.getElementById("login-form").dispatchEvent(new doc.defaultView.Event("submit", { cancelable: true }));
  await tick();
  assert.equal(doc.getElementById("login-error").textContent, "Email or password is incorrect.");
  doc.getElementById("login-password").value = "Right123";
  doc.getElementById("login-form").dispatchEvent(new doc.defaultView.Event("submit", { cancelable: true }));
  await tick();
  assert.deepEqual(nav, ["index.html"]);
});

test("sign up: email, 6-digit code, then password, then the profile page", async () => {
  const fake = fakeSupabase();
  const { doc, nav } = await open("login.html", fake);
  const submit = (id) => doc.getElementById(id).dispatchEvent(new doc.defaultView.Event("submit", { cancelable: true }));
  doc.getElementById("tab-signup").click();
  assert.equal(doc.getElementById("code-flow").hidden, false);
  doc.getElementById("flow-email").value = " Ravi@Test.Local ";
  submit("email-form");
  await tick();
  assert.deepEqual(plain(fake.log.otp), [{ email: "ravi@test.local", options: { shouldCreateUser: true } }]);
  assert.equal(doc.getElementById("code-form").hidden, false);
  assert.match(doc.getElementById("code-sent").textContent, /6-digit code to ravi@test.local/);
  doc.getElementById("flow-code").value = "000000";
  submit("code-form");
  await tick();
  assert.match(doc.getElementById("code-error").textContent, /wrong or has expired/);
  doc.getElementById("flow-code").value = "123456";
  submit("code-form");
  await tick();
  assert.equal(doc.getElementById("password-form").hidden, false);
  doc.getElementById("pw1").value = "short";
  doc.getElementById("pw2").value = "short";
  submit("password-form");
  await tick();
  assert.match(doc.getElementById("pw-error").textContent, /8 characters/);
  doc.getElementById("pw1").value = "Secure123";
  doc.getElementById("pw2").value = "Secure124";
  submit("password-form");
  await tick();
  assert.match(doc.getElementById("pw-error").textContent, /do not match/);
  doc.getElementById("pw2").value = "Secure123";
  submit("password-form");
  await tick();
  assert.deepEqual(fake.log.password, ["Secure123"]);
  assert.deepEqual(nav, ["profile.html?welcome=1"]);
});

test("forgot password uses the same code flow without creating accounts", async () => {
  const fake = fakeSupabase();
  const { doc } = await open("login.html", fake);
  doc.getElementById("login-email").value = "asha@test.local";
  doc.getElementById("forgot").click();
  assert.equal(doc.getElementById("flow-title").textContent, "Reset your password");
  doc.getElementById("email-form").dispatchEvent(new doc.defaultView.Event("submit", { cancelable: true }));
  await tick();
  assert.deepEqual(plain(fake.log.otp), [{ email: "asha@test.local", options: { shouldCreateUser: false } }]);
});

// ------------------------------------------------------------------ profile
test("profile: checks answers, saves roles / skills / experience, and starts matching", async () => {
  const me = { id: "u1", email: "ravi@test.local", full_name: null, preferred_roles: [], skills: [], level: null,
    experience_years: 0, grad_year: null, degree: null, profile_complete: false, needs_match: true };
  const fake = fakeSupabase({ session: { user: { id: "u1" } }, me });
  const { doc, nav } = await open("profile.html", fake, "?welcome=1");
  const W = doc.defaultView;
  assert.match(doc.getElementById("p-title").textContent, /Welcome/);
  doc.getElementById("profile-form").dispatchEvent(new W.Event("submit", { cancelable: true }));
  await tick();
  assert.equal(doc.getElementById("roles-error").textContent, "Choose at least one role. Or upload your resume above.");
  assert.equal(doc.getElementById("level-error").textContent, "Choose Fresher or Experienced. Or upload your resume above.");

  const boxes = [...doc.querySelectorAll("#roles input")];
  [0, 2, 3, 4].forEach((i) => { boxes[i].checked = true; boxes[i].dispatchEvent(new W.Event("change", { bubbles: true })); });
  assert.equal(boxes[4].checked, false);                       // at most 3 roles
  assert.match(doc.getElementById("roles-error").textContent, /at most 3/);
  const input = doc.getElementById("skill-input");
  for (const s of ["Java", "Selenium", "java"]) {
    input.value = s;
    input.dispatchEvent(new W.KeyboardEvent("keydown", { key: "Enter" }));
  }
  assert.deepEqual([...doc.querySelectorAll(".tag")].map((t) => t.firstChild.textContent), ["Java", "Selenium"]);
  doc.querySelector('input[name="level"][value="experienced"]').click();
  assert.equal(doc.getElementById("exp-fields").hidden, false);
  doc.getElementById("years").value = "2.7";
  doc.getElementById("name").value = "Ravi Kumar";
  doc.getElementById("profile-form").dispatchEvent(new W.Event("submit", { cancelable: true }));
  await tick(80);
  assert.deepEqual(plain(fake.log.updates[0].values), {
    preferred_roles: ["Java Developer", "QA / Test Automation Engineer", "Data Analyst"], skills: ["Java", "Selenium"],
    level: "experienced", experience_years: 2.5, grad_year: null, degree: null, full_name: "Ravi Kumar", phone: null });
  assert.equal(fake.log.invokes[0].name, "refresh-my-jobs");
  assert.deepEqual(nav, ["index.html?preparing=1"]);
});

test("profile: freshers give graduation year instead of experience", async () => {
  const me = { ...ME(), level: "fresher", experience_years: 0, grad_year: 2026, degree: "B.Tech" };
  const fake = fakeSupabase({ session: { user: { id: "u1" } }, me });
  const { doc } = await open("profile.html", fake);
  assert.equal(doc.getElementById("fresher-fields").hidden, false);
  assert.equal(doc.getElementById("exp-fields").hidden, true);
  assert.equal(doc.getElementById("grad").value, "2026");
  doc.getElementById("profile-form").dispatchEvent(new doc.defaultView.Event("submit", { cancelable: true }));
  await tick(80);
  assert.equal(fake.log.updates[0].values.level, "fresher");
  assert.equal(fake.log.updates[0].values.grad_year, 2026);
  assert.equal(fake.log.updates[0].values.experience_years, 0);
});

// ------------------------------------------------------------------ resume
const NEW = () => ({ id: "u1", email: "ravi@test.local", full_name: null, preferred_roles: [], skills: [], level: null,
  experience_years: 0, grad_year: null, degree: null, profile_complete: false, needs_match: true, resume_status: "none" });
const RESUME = { skills: ["java", "spring boot", "kafka", "aws", "git"], tools: ["aws", "git"], target_roles: ["Java Developer"],
  previous_roles: ["Senior Software Engineer"], years: 6.5, years_source: "dates", level: "experienced", degrees: ["B.E"], grad_year: 2020 };

function choose(doc, name, size, type = "application/pdf") {
  const W = doc.defaultView;
  const file = new W.File([new Uint8Array(size)], name, { type });
  const input = doc.getElementById("resume-file");
  Object.defineProperty(input, "files", { value: [file], configurable: true });
  input.dispatchEvent(new W.Event("change"));
}

test("resume: only PDF or Word files up to 2 MB", async () => {
  const fake = fakeSupabase({ session: { user: { id: "u1" } }, me: NEW() });
  const { doc } = await open("profile.html", fake, "?welcome=1");
  assert.match(doc.getElementById("p-title").textContent, /Upload your resume/);
  choose(doc, "cv.png", 1000, "image/png");
  await tick();
  assert.match(doc.getElementById("resume-error").textContent, /PDF or Word/);
  choose(doc, "cv.pdf", 2 * 1024 * 1024 + 1);
  await tick();
  assert.match(doc.getElementById("resume-error").textContent, /larger than 2 MB/);
  assert.equal(fake.log.uploads.length, 0);
});

test("resume: upload, reading, then what was found fills the empty fields", async () => {
  const me = NEW();
  const fake = fakeSupabase({ session: { user: { id: "u1" } }, me });
  const { doc, nav } = await open("profile.html", fake, "?welcome=1");
  choose(doc, "Ravi CV.pdf", 50000);
  await tick(60);
  const up = fake.log.uploads[0];
  assert.equal(up.bucket, "resumes");
  assert.match(up.path, /^u1\/resume-\d+\.pdf$/);                  // inside the candidate's own folder
  assert.deepEqual(plain(fake.log.updates[0].values), { resume_path: up.path, resume_name: "Ravi CV.pdf" });
  assert.equal(fake.log.invokes[0].name, "refresh-my-jobs");
  assert.match(doc.getElementById("resume-status").textContent, /Reading Ravi CV.pdf/);

  // the agent reads it (on the server); the page notices by itself
  Object.assign(me, { resume_status: "done", resume_data: RESUME, profile_complete: true });
  await tick(120);
  const found = doc.getElementById("resume-found");
  assert.equal(found.hidden, false);
  assert.match(found.textContent, /6.5 years/);
  assert.match(found.textContent, /Senior Software Engineer/);
  assert.match(found.textContent, /B.E \(2020\)/);
  assert.deepEqual([...doc.querySelectorAll("#roles input:checked")].map((i) => i.value), ["Java Developer"]);
  assert.deepEqual([...doc.querySelectorAll(".tag")].map((t) => t.firstChild.textContent), ["Java", "Spring Boot", "Kafka", "AWS", "Git"]);
  assert.equal(doc.querySelector('input[name="level"]:checked').value, "experienced");
  assert.equal(doc.getElementById("years").value, "6.5");
  assert.equal(doc.getElementById("degree").value, "B.E");
  assert.equal(doc.getElementById("resume-go").hidden, false);
  doc.getElementById("resume-jobs").click();
  assert.deepEqual(nav, ["index.html"]);
});

test("resume: replacing it removes the old file; the candidate's own answers are kept", async () => {
  const me = { ...ME(), resume_path: "u1/resume-1.docx", resume_name: "old.docx", resume_status: "done", resume_data: RESUME };
  const fake = fakeSupabase({ session: { user: { id: "u1" } }, me });
  const { doc } = await open("profile.html", fake);
  assert.match(doc.getElementById("resume-btn-label").textContent, /Replace/);
  choose(doc, "new.docx", 4000, "application/vnd.openxmlformats-officedocument.wordprocessingml.document");
  await tick(60);
  assert.deepEqual(fake.log.removed, ["u1/resume-1.docx"]);
  Object.assign(me, { resume_status: "done" });
  await tick(120);
  // the profile already had roles, level and 2.5 years: not overwritten; resume skills are added
  assert.deepEqual([...doc.querySelectorAll("#roles input:checked")].map((i) => i.value), ["Java Developer"]);
  assert.equal(doc.getElementById("years").value, "2.5");
  assert.ok([...doc.querySelectorAll(".tag")].map((t) => t.firstChild.textContent).includes("Kafka"));
});

test("resume: a file that could not be read is explained", async () => {
  const me = { ...NEW(), resume_path: "u1/resume-1.pdf", resume_name: "scan.pdf", resume_status: "failed",
    resume_error: "This file looks like a scanned image." };
  const { doc } = await open("profile.html", fakeSupabase({ session: { user: { id: "u1" } }, me }));
  assert.match(doc.getElementById("resume-error").textContent, /scanned image.*fill in the form/);
  assert.equal(doc.getElementById("resume-found").hidden, true);
});

test("board: a resume being read shows the waiting state, then the jobs matched to the resume", async () => {
  const me = { ...NEW(), resume_path: "u1/resume-1.pdf", resume_status: "pending" };
  const list = [];
  const fake = fakeSupabase({ session: { user: { id: "u1" } }, me, jobs: list });
  const { doc, nav } = await open("index.html", fake);
  assert.deepEqual(nav, []);                                          // not sent back to the profile
  assert.equal(doc.getElementById("headline").textContent, "Finding jobs for your profile");
  assert.match(doc.getElementById("subline").textContent, /Reading your resume/);
  Object.assign(me, { resume_status: "done", resume_data: RESUME, profile_complete: true, needs_match: false });
  list.push(...MY_JOBS);
  await tick(120);
  assert.match(doc.getElementById("subline").textContent, /Matched to your resume: Java Developer; 6.5 years of experience/);
  assert.equal(doc.querySelectorAll(".job-title").length, 4);
});
