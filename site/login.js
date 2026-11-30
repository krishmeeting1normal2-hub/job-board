/* Log in, sign up (email → 6-digit code → password) and password reset. */
(function () {
  "use strict";
  const P = window.Portal;
  const $ = (id) => document.getElementById(id);
  const STRONG = /^(?=.*[A-Za-z])(?=.*\d).{8,}$/;
  let mode = "signup";            // signup | reset
  let email = "";
  let current = 1;                // step shown: 1 email, 2 code, 3 password
  P.setTitle("Log in");

  function err(id, msg) {
    const e = $(id);
    e.textContent = msg || "";
    e.hidden = !msg;
  }
  function busy(btn, on, label) {
    btn.disabled = on;
    btn.textContent = on ? "Please wait..." : label;
  }
  function nextPage(fallback) {
    const n = new URLSearchParams(location.search).get("next");
    return n && /^[\w-]+\.html(\?[\w=&,%-]*)?$/.test(n) ? n : fallback;
  }

  function showLogin() {
    $("tab-login").setAttribute("aria-selected", "true");
    $("tab-signup").setAttribute("aria-selected", "false");
    $("login-form").hidden = false;
    $("code-flow").hidden = true;
  }
  function showFlow(m) {
    mode = m;
    $("tab-login").setAttribute("aria-selected", "false");
    $("tab-signup").setAttribute("aria-selected", String(m === "signup"));
    $("login-form").hidden = true;
    $("code-flow").hidden = false;
    $("flow-title").textContent = m === "signup" ? "Create your account" : "Reset your password";
    $("email-hint").textContent = m === "signup"
      ? "We will email you a 6-digit code to confirm the address."
      : "We will email you a 6-digit code so you can choose a new password.";
    step(1);
  }
  function step(n) {
    current = n;
    $("email-form").hidden = n !== 1;
    $("code-form").hidden = n !== 2;
    $("password-form").hidden = n !== 3;
    [1, 2, 3].forEach((i) => $("st" + i).classList.toggle("on", i <= n));
    const focus = { 1: "flow-email", 2: "flow-code", 3: "pw1" }[n];
    setTimeout(() => $(focus).focus(), 0);
  }

  async function sendCode() {
    const btn = $("send-btn");
    busy(btn, true, "Send code");
    err("email-error");
    const { error } = await P.client.auth.signInWithOtp({ email, options: { shouldCreateUser: mode === "signup" } });
    busy(btn, false, "Send code");
    if (error) { err(current === 2 ? "code-error" : "email-error", P.friendlyError(error.message)); return false; }
    $("code-sent").textContent = `We sent a 6-digit code to ${email}. Check your inbox and spam folder. It expires in 10 minutes.`;
    return true;
  }

  if (!P.configured) {
    P.showSetupMessage($("setup"));
    document.querySelectorAll("form button[type=submit]").forEach((b) => (b.disabled = true));
    return;
  }

  // already logged in? go straight to the board
  P.client.auth.getSession().then(({ data }) => {
    if (data.session && !new URLSearchParams(location.search).has("next")) P.go("index.html");
  });

  $("tab-login").addEventListener("click", showLogin);
  $("tab-signup").addEventListener("click", () => showFlow("signup"));
  $("forgot").addEventListener("click", () => {
    $("flow-email").value = $("login-email").value;
    showFlow("reset");
  });
  $("back-login").addEventListener("click", showLogin);

  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $("login-btn");
    busy(btn, true, "Log in");
    err("login-error");
    const { error } = await P.client.auth.signInWithPassword({
      email: $("login-email").value.trim().toLowerCase(), password: $("login-password").value });
    busy(btn, false, "Log in");
    if (error) return err("login-error", P.friendlyError(error.message));
    P.go(nextPage("index.html"));
  });

  $("email-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    email = $("flow-email").value.trim().toLowerCase();
    if (await sendCode()) step(2);
  });
  $("resend").addEventListener("click", async () => {
    err("code-error");
    if (await sendCode()) P.toast("A new code is on its way.");
  });

  $("flow-code").addEventListener("input", (e) => (e.target.value = e.target.value.replace(/\D/g, "").slice(0, 6)));
  $("code-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $("verify-btn");
    busy(btn, true, "Verify code");
    err("code-error");
    const { error } = await P.client.auth.verifyOtp({ email, token: $("flow-code").value.trim(), type: "email" });
    busy(btn, false, "Verify code");
    if (error) return err("code-error", P.friendlyError(error.message));
    step(3);
  });

  $("password-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const pw = $("pw1").value;
    if (!STRONG.test(pw)) return err("pw-error", "Use at least 8 characters with a letter and a number.");
    if (pw !== $("pw2").value) return err("pw-error", "The two passwords do not match.");
    const btn = $("pw-btn");
    busy(btn, true, "Save password");
    err("pw-error");
    const { error } = await P.client.auth.updateUser({ password: pw });
    busy(btn, false, "Save password");
    if (error) return err("pw-error", P.friendlyError(error.message));
    P.go(mode === "signup" ? "profile.html?welcome=1" : "index.html");
  });

  if (new URLSearchParams(location.search).get("mode") === "signup") showFlow("signup");
})();
