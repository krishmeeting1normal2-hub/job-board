"""Portal set-up pieces: site/config.js, settings from .env, role list, schema file."""
import json
from pathlib import Path

import pytest

from jobboard.match import ROLE_OPTIONS, families_for, suits_level
from jobboard.matching_engine.roles import classify_role
from jobboard.settings import Settings, SetupError, require_database
from jobboard.siteconfig import write_site_config

ROOT = Path(__file__).resolve().parents[1]


def test_site_config_has_only_public_values(tmp_path):
    s = Settings(site_dir=tmp_path, supabase_url="https://x.supabase.co", supabase_anon_key="anon-key",
                 supabase_service_key="service-key")
    path = write_site_config(s)
    text = path.read_text()
    assert "anon-key" in text and "service-key" not in text
    cfg = json.loads(text.split("window.APP_CONFIG = ", 1)[1].rstrip().rstrip(";"))
    assert cfg["locations"] == ["Bangalore", "Chennai", "Coimbatore", "Hyderabad"] and cfg["roles"] == ROLE_OPTIONS


def test_site_config_refuses_missing_or_secret_key(tmp_path):
    with pytest.raises(SetupError):
        write_site_config(Settings(site_dir=tmp_path, supabase_url="https://x.supabase.co"))
    with pytest.raises(SetupError, match="anon"):
        write_site_config(Settings(site_dir=tmp_path, supabase_url="https://x.supabase.co",
                                   supabase_anon_key="same", supabase_service_key="same"))


def test_database_settings_are_checked():
    with pytest.raises(SetupError, match="Copy .env.example"):
        require_database(Settings())
    with pytest.raises(SetupError, match="https"):
        require_database(Settings(supabase_url="http://x", supabase_service_key="k"))


def test_every_profile_role_maps_to_a_job_family():
    assert all(classify_role(r) for r in ROLE_OPTIONS)
    assert families_for(["Java Developer"]) == {"java_backend", "fullstack", "software_engineer"}
    assert "python_backend" not in families_for(["Java Developer"])


@pytest.mark.parametrize("level,years,job,ok", [
    ("fresher", 0, {"level": "fresher"}, True),
    ("fresher", 0, {"level": "experienced", "exp_min": 0}, True),      # 0-2 yrs entry-level role
    ("fresher", 0, {"level": "experienced", "exp_min": 2}, False),
    ("fresher", 0, {"level": "experienced", "exp_min": None}, False),
    ("experienced", 1, {"level": "fresher"}, True),
    ("experienced", 3, {"level": "fresher"}, False),
    ("experienced", 3, {"level": "experienced", "exp_min": 5}, True),  # experience gap handled by scoring
])
def test_level_rules(level, years, job, ok):
    assert suits_level(level, years, job) is ok


def test_shipped_files_are_consistent():
    schema = (ROOT / "supabase" / "schema.sql").read_text()
    assert "enable row level security" in schema and "create view public.my_jobs" in schema
    assert ".env" in (ROOT / ".gitignore").read_text().split()
    html = (ROOT / "site" / "index.html").read_text()
    assert "vendor/supabase-2.118.0.js" in html and (ROOT / "site" / "vendor" / "supabase-2.118.0.js").exists()
