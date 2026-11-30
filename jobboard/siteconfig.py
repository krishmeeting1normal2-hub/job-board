"""Write site/config.js: the public settings the website needs (Supabase address + public anon key,
board title, location buttons, the role list for profiles). The anon key is safe to publish; the
database's row-level security decides what each logged-in candidate may read."""
from __future__ import annotations

import json
from pathlib import Path

from .match import ROLE_OPTIONS
from .settings import Settings, SetupError


def write_site_config(s: Settings) -> Path:
    if not s.supabase_url or not s.supabase_anon_key:
        raise SetupError("SUPABASE_URL and SUPABASE_ANON_KEY must be in .env (Supabase → Project Settings → API).")
    if s.supabase_service_key and s.supabase_anon_key == s.supabase_service_key:
        raise SetupError("SUPABASE_ANON_KEY is the same as the service key. Use the anon (public) key for the website.")
    cfg = {"supabaseUrl": s.supabase_url, "supabaseAnonKey": s.supabase_anon_key, "title": s.board_title,
           "locations": s.locations, "roles": ROLE_OPTIONS}
    path = s.site_dir / "config.js"
    path.write_text("// Written by: python -m jobboard configure-site  (public values only)\n"
                    f"window.APP_CONFIG = {json.dumps(cfg, indent=2)};\n", encoding="utf-8")
    return path
