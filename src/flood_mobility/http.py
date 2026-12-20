"""A polite HTTP client (ADR-0002, decision 4).

Every request carries a descriptive User-Agent, waits at least `min_gap_s` since the last
request to the same host, and backs off exponentially on 429 and 5xx responses.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TypeVar
from urllib.parse import urlsplit

import httpx

USER_AGENT = (
    "charleston-flood-mobility/0.1 "
    "(public research project; https://github.com/GriffBerry/charleston-flood-mobility)"
)
T = TypeVar("T")
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


class FetchError(RuntimeError):
    """Raised when an upstream resource can't be fetched after retries."""


class PoliteClient:
    def __init__(
        self,
        user_agent: str = USER_AGENT,
        min_gap_s: float = 1.0,
        max_retries: int = 4,
        timeout_s: float = 120.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": user_agent},
            timeout=timeout_s,
            follow_redirects=True,
            transport=transport,
        )
        self._min_gap_s = min_gap_s
        self._max_retries = max_retries
        self._sleep = sleep
        self._clock = clock
        self._last: dict[str, float] = {}

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> PoliteClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _wait_for(self, url: str) -> None:
        host = urlsplit(url).netloc
        last = self._last.get(host)
        if last is not None:
            gap = self._clock() - last
            if gap < self._min_gap_s:
                self._sleep(self._min_gap_s - gap)
        self._last[host] = self._clock()

    def _with_retries(
        self, url: str, params: Mapping[str, str] | None, consume: Callable[[httpx.Response], T]
    ) -> T:
        """Run one streamed GET and `consume` its body, retrying the whole request on failure."""
        for attempt in range(self._max_retries + 1):
            self._wait_for(url)
            try:
                with self._client.stream("GET", url, params=params) as resp:
                    if resp.status_code in _RETRY_STATUS and attempt < self._max_retries:
                        resp.read()
                        self._sleep(2.0 ** (attempt + 1))
                        continue
                    if resp.status_code != 200:
                        raise FetchError(f"HTTP {resp.status_code} for {resp.request.url}")
                    return consume(resp)
            except httpx.TransportError as exc:
                if attempt == self._max_retries:
                    raise FetchError(f"network error for {url}: {exc}") from exc
                self._sleep(2.0 ** (attempt + 1))
        raise FetchError(f"gave up on {url}")  # pragma: no cover - loop returns or raises

    def get(self, url: str, params: Mapping[str, str] | None = None) -> bytes:
        return self._with_retries(url, params, lambda resp: resp.read())

    def download(self, url: str, dest: Path, params: Mapping[str, str] | None = None) -> int:
        """Stream a large file to `dest` (written via a .part file). Returns the byte count."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")

        def consume(resp: httpx.Response) -> int:
            n = 0
            with tmp.open("wb") as fh:
                for chunk in resp.iter_bytes(1 << 20):
                    fh.write(chunk)
                    n += len(chunk)
            return n

        n = self._with_retries(url, params, consume)
        tmp.replace(dest)
        return n
