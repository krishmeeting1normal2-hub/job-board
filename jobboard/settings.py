"""Settings from config/settings.toml (all keys optional; defaults below)."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FILE = ROOT / "config" / "settings.toml"


@dataclass
class Settings:
    excel_file: Path = ROOT / "config" / "career_links.xlsx"
    excel_sheet: str = "Working Links"
    url_column: str = "Career URL"
    company_column: str = "Company"
    workers: int = 16
    delay_seconds: float = 1.5
    timeout_seconds: float = 20
    max_jobs_per_site: int = 150
    max_seconds_per_site: float = 120
    follow_links_per_site: int = 12
    user_agent: str = "PlacementJobBoard/1.0"
    india_only: bool = True
    it_jobs_only: bool = True
    exclude_internships: bool = True
    max_age_days: int = 30
    keep_unseen_days: int = 3
    board_title: str = "Placement Job Board"
    locations: list[str] = field(default_factory=lambda: ["Bangalore", "Chennai", "Coimbatore", "Hyderabad"])
    site_dir: Path = ROOT / "site"
    # matching (see [matching] in settings.toml)
    show_from_score: float = 55
    experience_tolerance_years: float = 1.5
    max_experience_gap_years: float = 3.0
    fresher_batch_window: int = 2
    # Supabase (from .env or GitHub secrets; never in settings.toml)
    supabase_url: str = ""
    supabase_service_key: str = ""
    supabase_anon_key: str = ""

    @property
    def data_dir(self) -> Path:
        return self.site_dir / "data"


def load_settings(path: Path | None = None) -> Settings:
    path = path or DEFAULT_FILE
    s = Settings()
    load_dotenv(ROOT / ".env", override=False)
    s.supabase_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    s.supabase_service_key = os.getenv("SUPABASE_SERVICE_KEY", "").strip()
    s.supabase_anon_key = os.getenv("SUPABASE_ANON_KEY", "").strip()
    if not path.exists():
        return s
    with open(path, "rb") as f:
        t = tomllib.load(f)
    ex, co, fi, bo, ma = (t.get(k, {}) for k in ("excel", "collection", "filters", "board", "matching"))
    for k in ("show_from_score", "experience_tolerance_years", "max_experience_gap_years", "fresher_batch_window"):
        if k in ma:
            setattr(s, k, ma[k])
    if ex.get("file"):
        p = Path(ex["file"])
        s.excel_file = p if p.is_absolute() else ROOT / p
    s.excel_sheet = ex.get("sheet", s.excel_sheet)
    s.url_column = ex.get("url_column", s.url_column)
    s.company_column = ex.get("company_column", s.company_column)
    for k in ("workers", "delay_seconds", "timeout_seconds", "max_jobs_per_site", "max_seconds_per_site",
              "follow_links_per_site", "user_agent"):
        if k in co:
            setattr(s, k, co[k])
    for k in ("india_only", "it_jobs_only", "exclude_internships", "max_age_days", "keep_unseen_days"):
        if k in fi:
            setattr(s, k, fi[k])
    s.board_title = bo.get("title", s.board_title)
    s.locations = bo.get("locations", s.locations)
    return s


class SetupError(RuntimeError):
    pass


def require_database(s: Settings) -> None:
    missing = [n for n, v in (("SUPABASE_URL", s.supabase_url), ("SUPABASE_SERVICE_KEY", s.supabase_service_key)) if not v]
    if missing:
        raise SetupError(f"Missing {', '.join(missing)}. Copy .env.example to .env in the project folder and fill it in "
                         "(Supabase → Project Settings → API). See docs/SETUP.md, Part 3.")
    if not s.supabase_url.startswith("https://"):
        raise SetupError("SUPABASE_URL must start with https://")
