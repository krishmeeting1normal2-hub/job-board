"""Tiny Supabase (PostgREST) client using the service key (collector only; never in the website).

Only what the agent needs: select, insert, upsert, update. Every call retries
network errors and 5xx responses 3 times with a growing pause (NFR-2).
"""
from __future__ import annotations

import time
from typing import Any

import httpx



class DBError(RuntimeError):
    pass


class DB:
    def __init__(self, url: str, service_key: str, transport: httpx.BaseTransport | None = None,
                 retries: int = 3, backoff: float = 1.5):
        self._client = httpx.Client(
            base_url=url.rstrip("/") + "/rest/v1",
            headers={"apikey": service_key,
                     "Authorization": f"Bearer {service_key}",
                     "Content-Type": "application/json"},
            timeout=20.0, transport=transport)
        self._retries = retries
        self._backoff = backoff

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "DB":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------------
    def _request(self, method: str, path: str, **kw) -> httpx.Response:
        last: Exception | None = None
        for attempt in range(1, self._retries + 1):
            try:
                r = self._client.request(method, path, **kw)
                if r.status_code < 500:
                    if r.status_code >= 400:
                        raise DBError(f"{method} {path} failed ({r.status_code}): {r.text[:300]}")
                    return r
                last = DBError(f"{method} {path} server error {r.status_code}: {r.text[:200]}")
            except httpx.TransportError as e:
                last = e
            if attempt < self._retries:
                time.sleep(self._backoff ** attempt)
        raise DBError(f"{method} {path} failed after {self._retries} attempts: {last}")

    def select(self, table: str, columns: str = "*", **filters: str) -> list[dict[str, Any]]:
        """filters use PostgREST syntax, e.g. select("sources", active="eq.true")."""
        params = {"select": columns, **filters}
        return self._request("GET", f"/{table}", params=params).json()

    def insert(self, table: str, rows: list[dict] | dict, returning: bool = True) -> list[dict]:
        headers = {"Prefer": "return=representation" if returning else "return=minimal"}
        r = self._request("POST", f"/{table}", json=rows, headers=headers)
        return r.json() if returning and r.content else []

    def upsert(self, table: str, rows: list[dict], on_conflict: str, returning: bool = False) -> list[dict]:
        if not rows:
            return []
        prefer = "resolution=merge-duplicates," + ("return=representation" if returning else "return=minimal")
        r = self._request("POST", f"/{table}", params={"on_conflict": on_conflict},
                          json=rows, headers={"Prefer": prefer})
        return r.json() if returning and r.content else []

    def update(self, table: str, values: dict, **filters: str) -> None:
        if not filters:
            raise DBError("update() needs at least one filter; refusing to update every row")
        self._request("PATCH", f"/{table}", params=filters, json=values,
                      headers={"Prefer": "return=minimal"})

    def delete(self, table: str, **filters: str) -> None:
        if not filters:
            raise DBError("delete() needs at least one filter; refusing to delete every row")
        self._request("DELETE", f"/{table}", params=filters, headers={"Prefer": "return=minimal"})

    def select_all(self, table: str, columns: str = "*", page: int = 1000, **filters: str) -> list[dict]:
        """Like select() but pages through results (Supabase returns at most 1000 rows per call)."""
        out: list[dict] = []
        offset = 0
        while True:
            batch = self.select(table, columns, limit=str(page), offset=str(offset), **filters)
            out += batch
            if len(batch) < page:
                return out
            offset += page
