"""Test doubles: canned websites and an in-memory stand-in for the Supabase REST API (no internet needed)."""
from __future__ import annotations

import itertools
import json

import httpx

IDENTITY: set[str] = set()


class FakeDB:
    """Implements the subset of PostgREST filters the agent uses."""

    def __init__(self):
        self.t: dict[str, list[dict]] = {k: [] for k in ("jobs", "matches", "candidates", "agent_state")}
        self.ids = {k: itertools.count(1) for k in IDENTITY}

    # -- filter helpers
    @staticmethod
    def _match(row: dict, key: str, cond: str) -> bool:
        v = row.get(key)
        if cond.startswith("eq."):
            target = cond[3:]
            return str(v).lower() == target.lower() if isinstance(v, bool) else str(v) == target
        if cond.startswith("not.in.("):
            vals = [x.strip('"') for x in cond[8:-1].split(",") if x]
            return str(v) not in vals
        if cond.startswith("in.("):
            vals = [x.strip('"') for x in cond[4:-1].split(",") if x]
            return str(v) in vals
        if cond.startswith("lt."):
            return v is not None and str(v) < cond[3:]
        if cond == "not.is.null":
            return v is not None
        raise NotImplementedError(cond)

    def _rows(self, table, filters):
        skip = {"limit", "offset", "order"}
        return [r for r in self.t[table] if all(self._match(r, k, c) for k, c in filters.items() if k not in skip)]

    # -- API used by the agent
    def select(self, table, columns="*", **filters):
        rows = self._rows(table, filters)
        off, lim = int(filters.get("offset", 0)), filters.get("limit")
        rows = rows[off: off + int(lim)] if lim else rows[off:]
        out = []
        for r in rows:
            r = dict(r)
            if "candidate_details(*)" in columns:
                r["candidate_details"] = next((d for d in self.t["candidate_details"]
                                               if d["candidate_id"] == r["id"]), None)
            out.append(r)
        return json.loads(json.dumps(out))

    def select_all(self, table, columns="*", page=1000, **filters):
        return self.select(table, columns, **filters)

    def insert(self, table, rows, returning=True):
        rows = rows if isinstance(rows, list) else [rows]
        out = []
        for r in rows:
            r = dict(r)
            if table in IDENTITY and "id" not in r and "version" not in r:
                key = "version" if table == "matching_config" else "id"
                r[key] = next(self.ids[table])
            self.t[table].append(r)
            out.append(dict(r))
        return out if returning else []

    def upsert(self, table, rows, on_conflict, returning=False):
        keys = on_conflict.split(",")
        for r in rows:
            existing = next((x for x in self.t[table] if all(str(x.get(k)) == str(r.get(k)) for k in keys)), None)
            if existing:
                existing.update(r)
            else:
                self.insert(table, [r])
        return []

    def update(self, table, values, **filters):
        assert filters
        for r in self._rows(table, filters):
            r.update(values)

    def delete(self, table, **filters):
        assert filters
        doomed = self._rows(table, filters)
        self.t[table] = [r for r in self.t[table] if r not in doomed]


def site(routes: dict[str, object], status: dict[str, int] | None = None):
    """httpx MockTransport serving canned responses. Keys are URL prefixes (without query)."""
    status = status or {}

    def handler(request: httpx.Request):
        url = str(request.url).split("?")[0]
        if url.endswith("/robots.txt"):
            return httpx.Response(404)
        for prefix, code in status.items():
            if url.startswith(prefix):
                return httpx.Response(code)
        for prefix in sorted(routes, key=len, reverse=True):
            if url == prefix or url.startswith(prefix):
                body = routes[prefix]
                if isinstance(body, (dict, list)):
                    return httpx.Response(200, json=body)
                return httpx.Response(200, text=body, headers={"content-type": "text/html"})
        return httpx.Response(404)
    return httpx.MockTransport(handler)
