"""Data shapes passed between the collection steps."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class RawJob:
    """A job exactly as a collector found it (before cleaning)."""
    title: str
    company: str
    apply_url: str
    description: str = ""            # HTML or plain text
    location: str = ""
    posted_at: str | None = None      # ISO date if the site states it
    deadline: str | None = None
    salary_text: str | None = None
    work_mode: str | None = None
    employment_type: str | None = None
    experience_text: str | None = None
    country: str | None = None        # ISO country code when the site gives one


@dataclass
class Job:
    """A cleaned job as stored in site/data/jobs.json and shown on the board."""
    id: str                     # stable fingerprint (company + title + city)
    title: str
    company: str
    location: str               # as written by the company, tidied
    tags: list[str]             # location filter keys: bangalore, chennai, coimbatore, hyderabad, other
    url: str                    # direct application link
    posted: str | None          # date the company posted it (if stated)
    found: str                  # date this board first saw it
    seen: str                   # date it was last seen on the company site
    level: str                  # fresher | experienced
    exp: list[float] | None     # [min, max] years; max may be null
    skills: list[str]
    mode: str | None            # remote | hybrid | onsite
    remote: bool = False
    source: str = ""            # career page URL it came from
    extra_links: list[str] = field(default_factory=list)
    batches: list[int] = field(default_factory=list)   # graduation years a fresher job asks for
    role_family: str | None = None                     # java_backend, qa_automation, ... (for matching)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Job":
        known = cls.__dataclass_fields__
        return cls(**{k: v for k, v in d.items() if k in known})
