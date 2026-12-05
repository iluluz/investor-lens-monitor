"""Rate-limited HTTP client: at most one retry, then raise (stop-loss rule)."""
import time

import requests


class FetchError(RuntimeError):
    pass


class Http:
    def __init__(self, user_agent: str, max_per_sec: float, timeout: int = 30):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"})
        self.min_gap = 1.0 / max_per_sec
        self.timeout = timeout
        self._last = 0.0

    def get(self, url: str, **kw) -> requests.Response:
        last_err = None
        for attempt in range(2):  # first try + one retry
            wait = self.min_gap - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                r = self.s.get(url, timeout=self.timeout, **kw)
                if r.status_code == 404:
                    raise FetchError(f"404 {url}")
                if r.status_code in (429,) or r.status_code >= 500:
                    last_err = FetchError(f"{r.status_code} {url}")
                else:
                    r.raise_for_status()
                    return r
            except FetchError:
                raise
            except requests.RequestException as e:
                last_err = e
            if attempt == 0:
                time.sleep(2.0)
        raise FetchError(f"failed after 1 retry: {last_err}")
