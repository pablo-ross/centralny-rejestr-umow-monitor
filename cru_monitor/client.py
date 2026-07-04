"""
Thin HTTP client for the public (undocumented) CRU search API at
rejestrumow.gov.pl/api-dp/v1.

Based on findings in the blog post "Publiczne API do CRU":
- Search is POST, not GET (GET returns 401).
- Filter criteria must be nested under a "menuGlowne" object, not sent
  as top-level fields, or they are silently ignored.
- Pagination uses offset/limit query params; response includes
  totalElements.
"""

import logging
import random
import time
from typing import Any, Dict, Iterator, Optional

import requests

logger = logging.getLogger(__name__)

BASE_URL = "https://rejestrumow.gov.pl/api-dp/v1"
DEFAULT_PAGE_SIZE = 50
DEFAULT_TIMEOUT = 30
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = 5

# No official rate limit is documented for this undocumented API, so we
# throttle proactively rather than find the limit by getting banned.
DEFAULT_MIN_REQUEST_INTERVAL = 1.5
DEFAULT_RATE_LIMIT_BACKOFF_SECONDS = 60


class CRUClientError(Exception):
    """Raised when the CRU API cannot be reached or returns an error."""


class CRUClient:
    """Client for the public CRU agreements search/detail endpoints."""

    def __init__(
        self,
        base_url: str = BASE_URL,
        timeout: int = DEFAULT_TIMEOUT,
        session: Optional[requests.Session] = None,
        min_request_interval: float = DEFAULT_MIN_REQUEST_INTERVAL,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()
        # No documented rate limit exists for this API, so we proactively
        # space out requests rather than hammer it and risk a WAF ban.
        # Applies to every request (search pages, OR-expanded queries,
        # per-record detail lookups) since they all funnel through here.
        self.min_request_interval = min_request_interval
        self._last_request_at: Optional[float] = None
        # The site sits behind an Imperva WAF/CDN which occasionally
        # returns an empty 200 body for no apparent reason; a browser-like
        # UA plus the JSON retry below in _request_json make this rare in
        # practice.
        self.session.headers.setdefault(
            "User-Agent",
            "Mozilla/5.0 (X11; Linux x86_64) cru-monitor/1.0",
        )

    def _throttle(self) -> None:
        if self.min_request_interval <= 0 or self._last_request_at is None:
            return
        elapsed = time.monotonic() - self._last_request_at
        wait = self.min_request_interval - elapsed
        if wait > 0:
            time.sleep(wait)

    def _request_with_retry(self, method: str, url: str, **kwargs) -> requests.Response:
        last_error: Optional[Exception] = None
        for attempt in range(1, MAX_RETRIES + 1):
            self._throttle()
            try:
                response = self.session.request(
                    method, url, timeout=self.timeout, **kwargs
                )
                self._last_request_at = time.monotonic()
                if response.status_code == 429 and attempt < MAX_RETRIES:
                    retry_after = self._parse_retry_after(response)
                    logger.warning(
                        "CRU API rate-limited us (429), attempt %d/%d; backing off %.1fs",
                        attempt,
                        MAX_RETRIES,
                        retry_after,
                    )
                    time.sleep(retry_after)
                    continue
                response.raise_for_status()
                return response
            except requests.RequestException as exc:
                self._last_request_at = time.monotonic()
                last_error = exc
                logger.warning(
                    "CRU API request failed (attempt %d/%d): %s",
                    attempt,
                    MAX_RETRIES,
                    exc,
                )
                if attempt < MAX_RETRIES:
                    backoff = RETRY_BACKOFF_SECONDS * attempt
                    backoff += random.uniform(0, backoff * 0.25)
                    time.sleep(backoff)
        raise CRUClientError(f"Request to {url} failed after {MAX_RETRIES} attempts") from last_error

    @staticmethod
    def _parse_retry_after(response: requests.Response) -> float:
        header = response.headers.get("Retry-After")
        if header:
            try:
                return max(float(header), DEFAULT_RATE_LIMIT_BACKOFF_SECONDS)
            except ValueError:
                pass
        return DEFAULT_RATE_LIMIT_BACKOFF_SECONDS

    def _request_json(self, method: str, url: str, **kwargs) -> Dict[str, Any]:
        """Like _request_with_retry, but also retries on a response that
        isn't valid JSON (seen intermittently from the WAF in front of
        the site)."""
        last_error: Optional[Exception] = None
        for attempt in range(1, MAX_RETRIES + 1):
            response = self._request_with_retry(method, url, **kwargs)
            try:
                return response.json()
            except ValueError as exc:
                last_error = exc
                logger.warning(
                    "CRU API returned non-JSON response (attempt %d/%d): %r",
                    attempt,
                    MAX_RETRIES,
                    response.text[:200],
                )
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_BACKOFF_SECONDS * attempt)
        raise CRUClientError(f"Request to {url} returned invalid JSON after {MAX_RETRIES} attempts") from last_error

    def search(
        self,
        criteria: Dict[str, Any],
        offset: int = 0,
        limit: int = DEFAULT_PAGE_SIZE,
    ) -> Dict[str, Any]:
        """
        Run a single search page.

        Args:
            criteria: fields to nest under "menuGlowne" (e.g. nip,
                przedmiotUmowy, regon, nazwa, dataZmianyOd, dataZmianyDo).
            offset: pagination offset.
            limit: page size.

        Returns:
            Parsed JSON response with "content" and "totalElements".
        """
        url = f"{self.base_url}/agreements/search"
        params = {"offset": offset, "limit": limit}
        body = {"menuGlowne": criteria} if criteria else {}
        return self._request_json(
            "POST", url, params=params, json=body,
            headers={"Content-Type": "application/json"},
        )

    def search_all(
        self,
        criteria: Dict[str, Any],
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> Iterator[Dict[str, Any]]:
        """Yield every matching agreement record across all pages."""
        offset = 0
        while True:
            page = self.search(criteria, offset=offset, limit=page_size)
            content = page.get("content", [])
            for record in content:
                yield record
            total = page.get("totalElements", 0)
            offset += len(content)
            if not content or offset >= total:
                break

    def get_agreement(self, id_umowy: str) -> Dict[str, Any]:
        """Fetch full details for a single agreement by idUmowy."""
        url = f"{self.base_url}/agreement/{id_umowy}"
        return self._request_json("GET", url)
