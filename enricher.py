"""
Data enrichment service for firmographic and contact data.
"""
import logging
import time
from typing import Dict, Any, Optional

import httpx
from pydantic import ValidationError

from rate_limiter import wait_before_request
from models import Firmographic, Contact

logger = logging.getLogger(__name__)


class Enricher:
    """Handles data enrichment for firms with retry logic and rate-limit handling."""

    def __init__(
        self,
        base_url: str,
        timeout: float = 30.0,
        max_retries: int = 3,
    ):
        """
        Initialize enricher with API configuration.

        Args:
            base_url: Base URL for enrichment API
            timeout: Request timeout in seconds
            max_retries: Maximum number of retries for transient failures
        """
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries

    def _request_with_retry(
        self,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> Optional[Dict[str, Any]]:
        """
        Make HTTP request with exponential backoff retry logic.
        Handles 429 (rate limit), 500, and network errors.
        """
        url = f"{self.base_url}{path}"
        last_exception: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            wait_before_request()
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.request(method, url, **kwargs)

                if response.status_code == 200:
                    return response.json()

                if response.status_code == 429:
                    retry_after = response.headers.get("Retry-After", "60")
                    wait_seconds = int(retry_after) if retry_after.isdigit() else 60
                    logger.warning(
                        "Rate limited (429), waiting %ds before retry (attempt %d/%d)",
                        wait_seconds,
                        attempt + 1,
                        self.max_retries + 1,
                    )
                    time.sleep(wait_seconds)
                    continue

                if response.status_code >= 500:
                    backoff = 2**attempt
                    logger.warning(
                        "Server error %d, retrying in %ds (attempt %d/%d)",
                        response.status_code,
                        backoff,
                        attempt + 1,
                        self.max_retries + 1,
                    )
                    time.sleep(backoff)
                    continue

                logger.error("Request failed with status %d: %s", response.status_code, path)
                return None

            except (httpx.TimeoutException, httpx.ConnectError) as e:
                last_exception = e
                backoff = 2**attempt
                logger.warning(
                    "Network error %s, retrying in %ds (attempt %d/%d)",
                    type(e).__name__,
                    backoff,
                    attempt + 1,
                    self.max_retries + 1,
                )
                time.sleep(backoff)

        logger.error("Request failed after %d attempts: %s", self.max_retries + 1, last_exception)
        return None

    def fetch_firms_page(self, page: int = 1, per_page: int = 50) -> Optional[Dict[str, Any]]:
        """
        Fetch a paginated page of firms from the API.

        Args:
            page: Page number (1-based)
            per_page: Items per page

        Returns:
            Response with items, page, per_page, total, total_pages or None
        """
        return self._request_with_retry(
            "GET",
            f"/firms?page={page}&per_page={per_page}",
        )

    def fetch_firmographic(self, firm_id: str) -> Optional[Dict[str, Any]]:
        """
        Fetch firmographic data for a firm.

        Handles schema inconsistency: normalizes num_lawyers vs lawyer_count.
        Returns None if unavailable or after max retries.

        Args:
            firm_id: Unique identifier for the firm

        Returns:
            Firmographic data (normalized) or None if unavailable
        """
        data = self._request_with_retry("GET", f"/firms/{firm_id}/firmographic")
        if data is None:
            return None

        # Validate / normalize with Pydantic model and return a dict
        try:
            fg = Firmographic.model_validate(data)
            return fg.model_dump()
        except ValidationError as e:
            logger.warning("Firmographic validation failed for %s: %s", firm_id, e)
            return None

    def fetch_contact(self, firm_id: str) -> Optional[Dict[str, Any]]:
        """
        Fetch contact information for a firm.

        ~30% of contacts may have null email or null LinkedIn URL.
        Returns raw data; caller should handle missing fields.

        Args:
            firm_id: Unique identifier for the firm

        Returns:
            Contact data or None if unavailable
        """
        data = self._request_with_retry("GET", f"/firms/{firm_id}/contact")
        if data is None:
            return None

        try:
            c = Contact.model_validate(data)
            return c.model_dump()
        except ValidationError as e:
            logger.warning("Contact validation failed for %s: %s", firm_id, e)
            return None
