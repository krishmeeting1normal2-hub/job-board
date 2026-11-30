// Edge Function: refresh-my-jobs
// Called by the portal right after a candidate saves their profile. Starts the "Match candidates"
// GitHub workflow so the candidate's job list is ready in a few minutes instead of at the next hourly run.
// At most one start every 3 minutes for everyone together (later saves are picked up by that run).
//
// Secrets (Supabase → Edge Functions → Secrets):
//   GH_DISPATCH_TOKEN  fine-grained GitHub token, this repository only, "Actions: Read and write"
//   GH_REPO            e.g. "your-account/job-board"
// SUPABASE_URL, SUPABASE_ANON_KEY and SUPABASE_SERVICE_ROLE_KEY are provided by Supabase automatically.
import { createClient } from "npm:@supabase/supabase-js@2";

const cors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { ...cors, "Content-Type": "application/json" } });
const GAP_MS = 3 * 60 * 1000;

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
  if (req.method !== "POST") return json(405, { error: "Use POST" });
  const auth = req.headers.get("Authorization");
  if (!auth) return json(401, { error: "Not logged in" });

  const url = Deno.env.get("SUPABASE_URL")!;
  const asUser = createClient(url, Deno.env.get("SUPABASE_ANON_KEY")!, { global: { headers: { Authorization: auth } } });
  const { data: me } = await asUser.from("candidates").select("id, profile_complete, needs_match, resume_status").maybeSingle();
  if (!me) return json(401, { error: "Not logged in" });
  if (!me.profile_complete && me.resume_status !== "pending") {
    return json(400, { error: "Upload your resume or complete your profile first" });
  }

  const repo = Deno.env.get("GH_REPO");
  const token = Deno.env.get("GH_DISPATCH_TOKEN");
  if (!repo || !token) return json(200, { started: false, note: "Your jobs will be ready within the hour." });

  const admin = createClient(url, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!);
  const { data: last } = await admin.from("agent_state").select("value").eq("key", "match_dispatch").maybeSingle();
  if (last?.value && Date.now() - new Date(last.value).getTime() < GAP_MS) {
    return json(200, { started: false, note: "A matching run is already starting. Your jobs will appear in a few minutes." });
  }
  await admin.from("agent_state").upsert({ key: "match_dispatch", value: new Date().toISOString() });

  const res = await fetch(`https://api.github.com/repos/${repo}/actions/workflows/match.yml/dispatches`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "placement-job-board",
    },
    body: JSON.stringify({ ref: Deno.env.get("GH_REF") ?? "main", inputs: { changed_only: "true" } }),
  });
  if (res.status !== 204) {
    return json(200, { started: false, note: "Your jobs will be ready within the hour.", detail: `GitHub ${res.status}` });
  }
  return json(200, { started: true, note: "Finding jobs for your profile. This takes about 2-4 minutes." });
});
