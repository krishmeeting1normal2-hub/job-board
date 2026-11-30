"""Read the list of career pages from the placement team's Excel file."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from openpyxl import load_workbook

from .classify import classify_url, normalise_url

_PREFIXES = {"www", "careers", "career", "jobs", "job", "apply", "join", "work", "hire", "hiring", "recruit",
             "recruitment", "talent", "en", "in", "global", "app", "workforcenow"}
_GENERIC_HOSTS = {"myworkdayjobs", "greenhouse", "lever", "smartrecruiters", "ashbyhq", "icims", "jobvite",
                  "oraclecloud", "successfactors", "zohorecruit", "darwinbox", "keka", "eightfold",
                  "careerpuck", "workable", "breezy", "bamboohr", "teamtailor", "ripplehire", "turbohire"}
_TLDS = {"com", "in", "co", "io", "ai", "net", "org", "tech", "us", "uk", "global", "group", "jobs", "careers", "aero", "dev", "cloud", "eu", "de"}


@dataclass
class Source:
    row: int          # Excel row number, for messages
    url: str
    company: str


@dataclass
class ExcelResult:
    sources: list[Source]
    skipped: list[tuple[int, str, str]]   # (row, value, reason)


def company_from_url(url: str) -> str:
    """Best guess at a company name from a careers URL (used when the Excel has no Company column)."""
    k = classify_url(url)
    p = urlparse(url)
    if k.board_token:
        name = k.board_token
    elif k.ats_kind == "workday":
        name = p.netloc.split(".")[0]
    else:
        parts = [x for x in p.netloc.lower().split(":")[0].split(".") if x]
        labels = [x for x in parts if x not in _TLDS]
        name = labels[-1] if labels else parts[0]           # the registrable name: careers.dell.com -> dell
        if name in _GENERIC_HOSTS:                            # acme.darwinbox.in -> acme
            first = labels[0] if labels else parts[0]
            name = re.sub(r"^(careers?|jobs?)[-.]", "", first)
            if name in _PREFIXES or name in _GENERIC_HOSTS:
                segs = [x for x in p.path.split("/") if x and len(x) > 2]
                name = segs[-1] if segs else name
    name = re.sub(r"[-_]+", " ", name).strip()
    if len(name) <= 4 and name.isalpha():
        return name.upper()
    return " ".join(w.capitalize() for w in name.split())


def _header_index(header: tuple, wanted: str, fallbacks: tuple[str, ...]) -> int | None:
    names = [str(h or "").strip().lower() for h in header]
    for cand in (wanted.lower(), *fallbacks):
        if cand in names:
            return names.index(cand)
    return None


def read_sources(path: str | Path, sheet: str = "", url_column: str = "Career URL",
                 company_column: str = "Company") -> ExcelResult:
    wb = load_workbook(path, read_only=True, data_only=True)
    if sheet and sheet in wb.sheetnames:
        ws = wb[sheet]
    elif sheet:
        raise ValueError(f"The Excel file has no sheet named '{sheet}'. Sheets found: {', '.join(wb.sheetnames)}")
    else:
        ws = wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = next(rows, None) or ()
    ucol = _header_index(header, url_column, ("url", "career url", "career page", "career page url", "link", "website"))
    ccol = _header_index(header, company_column, ("company", "company name"))
    rcol = _header_index(header, "row", ())
    if ucol is None:
        raise ValueError(f"Cannot find the '{url_column}' column. Columns found: "
                         f"{', '.join(str(h) for h in header if h)}")
    sources: list[Source] = []
    skipped: list[tuple[int, str, str]] = []
    seen: dict[str, int] = {}
    for i, values in enumerate(rows, start=2):
        raw = str(values[ucol] or "").strip() if ucol < len(values) else ""
        excel_row = values[rcol] if rcol is not None and rcol < len(values) and isinstance(values[rcol], int) else i
        if not raw:
            continue
        p = urlparse(raw)
        if p.scheme not in ("http", "https") or "." not in p.netloc or raw.count("://") > 1:
            skipped.append((excel_row, raw, "not a valid web address"))
            continue
        norm = normalise_url(raw)
        if norm in seen:
            skipped.append((excel_row, raw, f"same link as row {seen[norm]}"))
            continue
        seen[norm] = excel_row
        company = ""
        if ccol is not None and ccol < len(values) and values[ccol]:
            company = str(values[ccol]).strip()
        sources.append(Source(excel_row, raw, company or company_from_url(raw)))
    return ExcelResult(sources, skipped)
