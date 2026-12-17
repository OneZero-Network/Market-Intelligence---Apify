"""HTTP client: rate limiting, retries/backoff, timeouts, request budget. Token only in header, never logged."""
import logging
import os
import time
import requests

log = logging.getLogger("mio.http")


class BudgetExceeded(Exception):
    pass


class ApifyHTTP:
    def __init__(self, cfg, token=None, session=None, sleep=time.sleep, clock=time.monotonic):
        a = cfg["api"]
        self.base = a["base_url"].rstrip("/")
        self.timeout = a["timeout_seconds"]
        self.min_interval = a["min_interval_seconds"]
        self.max_retries = a["max_retries"]
        self.backoff = a["backoff_base_seconds"]
        self.max_requests = cfg["limits"]["max_requests_per_run"]
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = a["user_agent"]
        token = token if token is not None else os.environ.get("APIFY_TOKEN")
        if token:  # optional: public store endpoints work unauthenticated
            self.session.headers["Authorization"] = f"Bearer {token}"
        self._token = token
        self.sleep, self.clock = sleep, clock
        self._last = None
        self.requests_made = 0
        self.bytes = 0

    def _redact(self, s):
        return s.replace(self._token, "***") if self._token and s else s

    def get(self, path, params=None):
        """Returns (status_code, json_or_None, error_or_None). 404 is returned, not retried."""
        url = f"{self.base}/{path.lstrip('/')}"
        last_err = None
        for attempt in range(self.max_retries + 1):
            if self.requests_made >= self.max_requests:
                raise BudgetExceeded(f"request budget {self.max_requests} exhausted")
            if self._last is not None:
                wait = self.min_interval - (self.clock() - self._last)
                if wait > 0:
                    self.sleep(wait)
            self._last = self.clock()
            self.requests_made += 1
            try:
                r = self.session.get(url, params=params, timeout=self.timeout)
            except (requests.ConnectionError, requests.Timeout) as e:
                last_err = self._redact(f"{type(e).__name__}: {e}")
                self.sleep(self.backoff * (2 ** attempt))
                continue
            self.bytes += len(r.content or b"")
            if r.status_code == 429 or r.status_code >= 500:
                last_err = f"HTTP {r.status_code}"
                ra = r.headers.get("Retry-After")
                delay = float(ra) if ra and ra.replace(".", "", 1).isdigit() else self.backoff * (2 ** attempt)
                log.warning("retry %s on %s (attempt %d)", r.status_code, path, attempt + 1)
                self.sleep(min(delay, 120))
                continue
            if r.status_code >= 400:
                return r.status_code, None, f"HTTP {r.status_code}"
            try:
                return r.status_code, r.json(), None
            except ValueError:
                return r.status_code, None, "invalid JSON body"
        return 0, None, f"gave up after {self.max_retries + 1} attempts: {last_err}"
