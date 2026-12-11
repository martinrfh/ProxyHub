from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger("proxy_hub.fetcher")

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
_DEFAULT_USER_AGENT = "ProxyHubBot/1.0 (+collector)"


class FetchError(Exception):
    """Raised when a URL cannot be fetched (after retries and mirror fallback)."""

    def __init__(self, message: str, url: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.url = url
        self.status_code = status_code


@dataclass(frozen=True)
class HttpResponse:
    url: str
    status_code: int
    text: str
    etag: str | None
    not_modified: bool


class HttpFetcher:
    """Thin wrapper around httpx.Client with retries, ETag caching and mirror fallback."""

    def __init__(
        self,
        timeout: float = 15.0,
        max_retries: int = 2,
        max_bytes: int = 10 * 1024 * 1024,
    ) -> None:
        self.timeout = timeout
        self.max_retries = max_retries
        self.max_bytes = max_bytes
        self._client: httpx.Client | None = None

    def __enter__(self) -> HttpFetcher:
        self._client = httpx.Client(
            timeout=httpx.Timeout(
                connect=min(5.0, self.timeout),
                read=self.timeout,
                write=min(5.0, self.timeout),
                pool=min(5.0, self.timeout),
            ),
            follow_redirects=True,
            headers={"User-Agent": _DEFAULT_USER_AGENT},
        )
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            raise RuntimeError("HttpFetcher must be used as a context manager (use 'with HttpFetcher() as f:')")
        return self._client

    def _fetch_text_raw(self, url: str, etag: str | None) -> HttpResponse:
        attempts = self.max_retries + 1
        headers: dict[str, str] = {}
        if etag:
            headers["If-None-Match"] = etag

        last_exc: Exception | None = None
        for attempt in range(attempts):
            is_last = attempt == attempts - 1
            try:
                with self.client.stream("GET", url, headers=headers) as response:
                    status_code = response.status_code
                    if status_code in _RETRYABLE_STATUS_CODES and not is_last:
                        logger.warning(
                            "fetch attempt %d/%d got retryable status %s for %s",
                            attempt + 1,
                            attempts,
                            status_code,
                            url,
                        )
                        time.sleep(min(2**attempt, 8))
                        continue

                    if status_code == 304:
                        return HttpResponse(
                            url=url, status_code=304, text="", etag=etag, not_modified=True
                        )

                    if status_code >= 400:
                        raise FetchError(
                            f"HTTP {status_code} fetching {url}",
                            url=url,
                            status_code=status_code,
                        )

                    content_length = response.headers.get("content-length")
                    if content_length is not None:
                        try:
                            if int(content_length) > self.max_bytes:
                                raise FetchError(
                                    f"response too large ({content_length} bytes, limit {self.max_bytes}) fetching {url}",
                                    url=url,
                                    status_code=status_code,
                                )
                        except ValueError:
                            pass

                    chunks: list[bytes] = []
                    total = 0
                    for chunk in response.iter_bytes():
                        total += len(chunk)
                        if total > self.max_bytes:
                            raise FetchError(
                                f"response too large (>{self.max_bytes} bytes) fetching {url}",
                                url=url,
                                status_code=status_code,
                            )
                        chunks.append(chunk)

                    encoding = response.encoding or "utf-8"
                    text = b"".join(chunks).decode(encoding, errors="replace")
                    return HttpResponse(
                        url=url,
                        status_code=status_code,
                        text=text,
                        etag=response.headers.get("etag"),
                        not_modified=False,
                    )
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_exc = exc
                logger.warning(
                    "fetch attempt %d/%d failed for %s: %s", attempt + 1, attempts, url, exc
                )
                if is_last:
                    raise FetchError(f"network error fetching {url}: {exc}", url=url) from exc
                time.sleep(min(2**attempt, 8))

        raise FetchError(f"exhausted retries fetching {url}", url=url) from last_exc

    def get_text(
        self,
        url: str,
        etag: str | None = None,
        mirror_url: str | None = None,
    ) -> HttpResponse:
        """Fetch a URL as text, retrying transient failures and falling back to a mirror."""
        try:
            return self._fetch_text_raw(url, etag)
        except FetchError as primary_exc:
            if mirror_url is None:
                raise
            logger.warning(
                "primary fetch failed for %s (%s); trying mirror %s", url, primary_exc, mirror_url
            )
            try:
                # Never send primary host's ETag to a different CDN/mirror host.
                return self._fetch_text_raw(mirror_url, etag=None)
            except FetchError as mirror_exc:
                raise FetchError(
                    f"primary and mirror both failed for {url}: {primary_exc}; mirror {mirror_url}: {mirror_exc}",
                    url=url,
                    status_code=mirror_exc.status_code,
                ) from mirror_exc

    def get_json(
        self,
        url: str,
        etag: str | None = None,
        mirror_url: str | None = None,
    ) -> tuple[Any | None, HttpResponse]:
        """Fetch and parse JSON. Returns (data, response); data is None when not_modified."""
        response = self.get_text(url, etag=etag, mirror_url=mirror_url)
        if response.not_modified:
            return None, response
        try:
            data = json.loads(response.text)
        except json.JSONDecodeError as exc:
            raise FetchError(f"invalid JSON from {response.url}: {exc}", url=response.url) from exc
        return data, response
