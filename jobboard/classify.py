"""Work out what kind of source a URL is, so the right collector is used (FR-2.3)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


@dataclass(frozen=True)
class SourceKind:
    source_type: str          # ats | job_board | career_page
    ats_kind: str             # greenhouse | lever | ... | linkedin | naukri | html
    board_token: str | None   # company id inside the ATS, when there is one


# (kind, host regex, path regex capturing the board token or None)
_ATS = [
    ("greenhouse", r"(?:boards|job-boards)\.greenhouse\.io$", r"^/([^/?#]+)"),
    ("greenhouse", r"boards-api\.greenhouse\.io$", r"^/v1/boards/([^/?#]+)"),
    ("lever", r"jobs(?:\.eu)?\.lever\.co$", r"^/([^/?#]+)"),
    ("smartrecruiters", r"(?:careers|jobs)\.smartrecruiters\.com$", r"^/([^/?#]+)"),
    ("ashby", r"jobs\.ashbyhq\.com$", r"^/([^/?#]+)"),
    ("workday", r"^[\w-]+\.wd\d+\.myworkdayjobs\.com$", None),
    ("zoho", r"\.zohorecruit\.(?:com|in)$", None),
]
_BOARDS = {
    "linkedin": r"(?:^|\.)linkedin\.com$", "naukri": r"(?:^|\.)naukri\.com$",
    "indeed": r"(?:^|\.)indeed\.(?:com|co\.in)$", "foundit": r"(?:^|\.)foundit\.in$",
    "instahyre": r"(?:^|\.)instahyre\.com$", "cutshort": r"(?:^|\.)cutshort\.io$",
    "wellfound": r"(?:^|\.)wellfound\.com$", "internshala": r"(?:^|\.)internshala\.com$",
}
_TRACKING = re.compile(r"^(utm_|gclid$|fbclid$|ref$|source$)", re.I)


def normalise_url(url: str) -> str:
    """Canonical form used to spot duplicate rows: lower-case host, no tracking
    parameters, no fragment, no trailing slash."""
    p = urlparse(url.strip())
    query = urlencode([(k, v) for k, v in parse_qsl(p.query) if not _TRACKING.match(k)])
    path = p.path.rstrip("/") or ""
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, "", query, ""))


def classify_url(url: str) -> SourceKind:
    p = urlparse(url)
    host = p.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    for kind, host_re, path_re in _ATS:
        if re.search(host_re, host):
            token = None
            if path_re:
                m = re.search(path_re, p.path)
                token = m.group(1) if m else None
            return SourceKind("ats", kind, token)
    for kind, host_re in _BOARDS.items():
        if re.search(host_re, host):
            return SourceKind("job_board", kind, None)
    return SourceKind("career_page", "html", None)
