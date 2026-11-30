"""Phenom People career sites (URLs like careers.abb/global/en/search-results).

The page is built with JavaScript, but the server embeds the first page of
results as JSON (`"eagerLoadRefineSearch": {...}`). We read that JSON and page
through results with the `from=` parameter.
"""
from __future__ import annotations

import json
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from ..http import FetchError
from ..models import RawJob
from . import out_of_time

PAGE = 10
MAX_PAGES = 15
_KEY = '"eagerLoadRefineSearch"'


def is_phenom(markup: str) -> bool:
    return _KEY in markup or "phApp.ddo" in markup


def _json_object_at(text: str, start: int) -> dict | None:
    """Parse the JSON object that starts at text[start] == '{' (handles nested braces and strings)."""
    depth, in_str, esc = 0, False, False
    for i in range(start, min(len(text), start + 3_000_000)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except ValueError:
                    return None
    return None


def extract(markup: str) -> tuple[list[dict], int]:
    """Jobs on this page and the total number of hits."""
    k = markup.find(_KEY)
    if k < 0:
        return [], 0
    brace = markup.find("{", k + len(_KEY))
    data = _json_object_at(markup, brace) if brace >= 0 else None
    if not data:
        return [], 0
    inner = data.get("data") or {}
    return inner.get("jobs") or [], int(data.get("totalHits") or data.get("hits") or 0)


def _page_url(url: str, offset: int) -> str:
    p = urlparse(url)
    q = [(k, v) for k, v in parse_qsl(p.query) if k not in ("from", "s")]
    if offset:
        q += [("from", str(offset)), ("s", "1")]
    return urlunparse(p._replace(query=urlencode(q), fragment=""))


def _job_base(url: str) -> str:
    """https://careers.abb/global/en/search-results -> https://careers.abb/global/en"""
    p = urlparse(url)
    path = re.split(r"/(search-results|search-page|jobs|c/|home)", p.path)[0].rstrip("/")
    return f"{p.scheme}://{p.netloc}{path}"


def collect(source: dict, client, max_jobs: int = 150, first_page: str | None = None, **_) -> list[RawJob]:
    url = source["url"]
    if "search-results" not in url and "search-page" not in url and first_page is None:
        url = url.rstrip("/") + "/search-results"
    jobs: list[RawJob] = []
    base = _job_base(url)
    for page in range(MAX_PAGES):
        if page and out_of_time(source):
            break
        markup = first_page if (page == 0 and first_page is not None) else client.get(_page_url(url, page * PAGE)).text
        found, total = extract(markup)
        if page == 0 and not found and not is_phenom(markup):
            raise FetchError("page is not a Phenom job search page")
        for j in found:
            loc = j.get("location") or ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
            seq = j.get("jobSeqNo") or j.get("jobId") or ""
            jobs.append(RawJob(
                title=(j.get("title") or "").strip(),
                company=source["company"],
                apply_url=j.get("applyUrl") or (f"{base}/job/{seq}" if seq else source["url"]),
                description=j.get("descriptionTeaser") or j.get("description") or "",
                location=loc or "",
                posted_at=(j.get("postedDate") or j.get("dateCreated") or "")[:10] or None,
                experience_text=j.get("experienceLevel") or None,
                country=j.get("countryCode") or None,
            ))
        if len(jobs) >= max_jobs or not found or (page + 1) * PAGE >= total:
            break
    return jobs[:max_jobs]
