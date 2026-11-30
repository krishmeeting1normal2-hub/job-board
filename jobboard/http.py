"""Polite, thread-safe HTTP fetching.

* identifies itself with a clear User-Agent and obeys robots.txt
* waits between requests to the same website (different websites run in parallel)
* retries timeouts / server errors; 403, 429 and 999 mean "blocked" (no hammering)
"""
from __future__ import annotations

import threading
import time
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx


class FetchError(RuntimeError):
    pass


class BlockedError(FetchError):
    """The site refused automated access (robots.txt, 403, 429, 999)."""


class PoliteClient:
    def __init__(self, user_agent: str, delay_seconds: float = 1.5, timeout: float = 20.0,
                 retries: int = 2, transport: httpx.BaseTransport | None = None,
                 respect_robots: bool = True, sleep=time.sleep):
        self.user_agent = user_agent
        self.delay = delay_seconds
        self.retries = retries
        self.respect_robots = respect_robots
        self._sleep = sleep
        self._lock = threading.Lock()
        self._host_locks: dict[str, threading.Lock] = {}
        self._last_hit: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser | None] = {}
        self._client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept-Language": "en-IN,en;q=0.9"},
            timeout=timeout, follow_redirects=True, transport=transport,
            limits=httpx.Limits(max_connections=64, max_keepalive_connections=32))
        self.requests_made = 0

    def close(self) -> None:
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------------
    def _host_lock(self, host: str) -> threading.Lock:
        with self._lock:
            return self._host_locks.setdefault(host, threading.Lock())

    def _wait_for_host(self, host: str) -> None:
        with self._host_lock(host):
            last = self._last_hit.get(host)
            if last is not None:
                wait = self.delay - (time.monotonic() - last)
                if wait > 0:
                    self._sleep(wait)
            self._last_hit[host] = time.monotonic()

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        with self._host_lock(base):
            if base not in self._robots:
                rp: RobotFileParser | None = RobotFileParser()
                try:
                    r = self._client.get(base + "/robots.txt", timeout=10)
                    if r.status_code == 200 and "html" not in r.headers.get("content-type", ""):
                        rp.parse(r.text.splitlines())
                    else:
                        rp = None            # no robots.txt: allowed
                except httpx.HTTPError:
                    rp = None
                self._robots[base] = rp
        rp = self._robots[base]
        return True if rp is None else rp.can_fetch(self.user_agent, url)

    def get(self, url: str, *, params: dict | None = None, accept_json: bool = False) -> httpx.Response:
        return self._send("GET", url, params=params, accept_json=accept_json)

    def get_json(self, url: str, params: dict | None = None):
        r = self._send("GET", url, params=params, accept_json=True)
        try:
            return r.json()
        except ValueError as e:
            raise FetchError(f"{url} did not return JSON") from e

    def post_json(self, url: str, payload: dict):
        r = self._send("POST", url, json_body=payload, accept_json=True)
        try:
            return r.json()
        except ValueError as e:
            raise FetchError(f"{url} did not return JSON") from e

    def _send(self, method: str, url: str, *, params: dict | None = None, json_body: dict | None = None,
              accept_json: bool = False) -> httpx.Response:
        if not self.allowed(url):
            raise BlockedError("the site's robots.txt does not allow automated access to this page")
        host = urlparse(url).netloc
        last_err: Exception | None = None
        for attempt in range(1, self.retries + 1):
            self._wait_for_host(host)
            try:
                headers = {"Accept": "application/json"} if accept_json else None
                r = self._client.request(method, url, params=params, json=json_body, headers=headers)
                with self._lock:
                    self.requests_made += 1
            except httpx.TimeoutException as e:
                last_err = FetchError(f"timed out after {self._client.timeout.read:g} s")
            except httpx.TransportError as e:
                last_err = FetchError(f"could not connect ({type(e).__name__})")
            else:
                if r.status_code in (401, 403, 429, 999):
                    raise BlockedError(f"the site refused automated access (HTTP {r.status_code})")
                if r.status_code >= 500:
                    last_err = FetchError(f"server error HTTP {r.status_code}")
                elif r.status_code >= 400:
                    raise FetchError(f"page not found or not available (HTTP {r.status_code})")
                else:
                    return r
            if attempt < self.retries:
                self._sleep(2 * attempt)
        raise last_err or FetchError("request failed")
