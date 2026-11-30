/* Shared by every portal page: Supabase connection, login checks, small helpers. */
(function () {
  "use strict";
  const cfg = window.APP_CONFIG || {};
  const configured = Boolean(cfg.supabaseUrl && cfg.supabaseAnonKey && window.supabase);
  const client = configured
    ? window.supabase.createClient(cfg.supabaseUrl, cfg.supabaseAnonKey, { auth: { persistSession: true, autoRefreshToken: true } })
    : null;

  /** Page changes go through here (tests watch them). */
  function go(url) {
    if (window.__portalNavigate) window.__portalNavigate(url);
    else location.replace(url);
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  /** Supabase messages turned into sentences a candidate can act on. */
  function friendlyError(message) {
    const m = String(message || "").toLowerCase();
    if (!m) return "Something went wrong. Try again.";
    if (m.includes("invalid login credentials")) return "Email or password is incorrect.";
    if (m.includes("email not confirmed")) return "This email is not verified yet. Use Sign up to get a code.";
    if (m.includes("token has expired") || m.includes("otp_expired") || m.includes("invalid token") || m.includes("token is invalid"))
      return "That code is wrong or has expired. Send a new code.";
    if (m.includes("rate limit") || m.includes("over_email_send_rate_limit") || m.includes("security purposes"))
      return "Too many attempts just now. Wait a minute and try again.";
    if (m.includes("signups not allowed") || m.includes("user not found"))
      return "No account exists for this email. Use Sign up first.";
    if (m.includes("password should") || m.includes("weak password")) return "Use at least 8 characters with a letter and a number.";
    if (m.includes("same_password") || m.includes("different from the old")) return "Choose a password different from your old one.";
    if (m.includes("failed to fetch") || m.includes("network")) return "Cannot reach the server. Check your internet connection.";
    return message;
  }

  function showSetupMessage(container) {
    container.innerHTML = `<div class="note note-error">The portal is not connected to its database yet.
      In the project folder run <code>python -m jobboard configure-site</code> (see docs/SETUP.md, Part 3).</div>`;
  }

  /** Returns the session, or sends the visitor to the login page and returns null. */
  async function requireSession() {
    if (!client) return null;
    const { data } = await client.auth.getSession();
    if (!data.session) {
      const next = encodeURIComponent(location.pathname.split("/").pop() + location.search);
      go(`login.html?next=${next}`);
      return null;
    }
    return data.session;
  }

  async function signOut() {
    if (client) await client.auth.signOut();
    go("login.html");
  }

  function toast(msg, kind) {
    let t = document.getElementById("toast");
    if (!t) {
      t = document.createElement("div");
      t.id = "toast";
      t.setAttribute("role", "status");
      document.body.appendChild(t);
    }
    t.className = "toast" + (kind === "error" ? " toast-error" : "");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => (t.hidden = true), 3500);
  }

  function setTitle(page) {
    const name = cfg.title || "Placement Job Board";
    document.title = page ? `${page} - ${name}` : name;
    document.querySelectorAll("[data-brand]").forEach((e) => (e.textContent = name));
  }

  /** What the agent matches on: the profile form first, the resume fills gaps (same rule as jobboard/resumes.py). */
  function profileView(me) {
    const r = me && me.resume_status === "done" && me.resume_data ? me.resume_data : {};
    const seen = new Set();
    const skills = [...(me.skills || []), ...(r.skills || [])].filter((s) => {
      const k = String(s).trim().toLowerCase();
      if (!k || seen.has(k)) return false;
      seen.add(k);
      return true;
    });
    const formRoles = (me.preferred_roles || []).length > 0;
    const roles = formRoles ? me.preferred_roles : (r.target_roles || []);
    const level = me.level || r.level || "experienced";
    const years = me.level ? Number(me.experience_years || 0) : Number(r.years || 0);
    const usesResume = me.resume_status === "done";
    const usesForm = formRoles || (me.skills || []).length > 0;
    const source = usesResume && usesForm ? "your profile and resume" : usesResume ? "your resume" : "your profile";
    return { roles, skills, level, years, gradYear: me.grad_year || r.grad_year || null, source };
  }

  window.Portal = { cfg, client, configured, go, profileView, esc, friendlyError, showSetupMessage, requireSession, signOut, toast, setTitle };
})();
