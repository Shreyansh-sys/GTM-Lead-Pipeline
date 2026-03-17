"""
Webhook client for firing events to downstream systems.
"""
import logging
import time
from typing import Dict, Any

import httpx

from rate_limiter import wait_before_request

logger = logging.getLogger(__name__)


class WebhookClient:
    """Handles webhook delivery to external systems (CRM, email)."""

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize webhook client with configuration.

        Args:
            config: Webhook config with crm_endpoint, email_endpoint, timeout, max_retries
        """
        apis = config.get("apis", config)
        webhooks = apis.get("webhooks", config)
        self.crm_endpoint = webhooks.get("crm_endpoint", "http://localhost:8000/webhooks/crm")
        self.email_endpoint = webhooks.get("email_endpoint", "http://localhost:8000/webhooks/email")
        self.timeout = webhooks.get("timeout", 10)
        self.max_retries = webhooks.get("max_retries", 2)

    def _post_with_retry(self, url: str, payload: Dict[str, Any]) -> bool:
        """POST payload to URL with exponential backoff retries."""
        for attempt in range(self.max_retries + 1):
            wait_before_request()
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.post(url, json=payload)
                if response.status_code in (200, 201, 202):
                    return True
                if response.status_code == 429 and attempt < self.max_retries:
                    retry_after = response.headers.get("Retry-After", "60")
                    wait_seconds = int(retry_after) if retry_after.isdigit() else 60
                    logger.warning(
                        "Webhook rate limited (429), waiting %ds before retry",
                        wait_seconds,
                    )
                    time.sleep(wait_seconds)
                    continue
                if response.status_code >= 500 and attempt < self.max_retries:
                    backoff = 2**attempt
                    logger.warning(
                        "Webhook %s failed with %d, retrying in %ds (attempt %d/%d)",
                        url,
                        response.status_code,
                        backoff,
                        attempt + 1,
                        self.max_retries + 1,
                    )
                    time.sleep(backoff)
                    continue
                logger.error("Webhook failed: %s status=%d", url, response.status_code)
                return False
            except (httpx.TimeoutException, httpx.ConnectError) as e:
                if attempt < self.max_retries:
                    backoff = 2**attempt
                    logger.warning(
                        "Webhook %s network error %s, retrying in %ds",
                        url,
                        type(e).__name__,
                        backoff,
                    )
                    time.sleep(backoff)
                else:
                    logger.error("Webhook failed after retries: %s", e)
                    return False
        return False

    def fire_crm(self, payload: Dict[str, Any]) -> bool:
        """Fire lead payload to CRM webhook."""
        return self._post_with_retry(self.crm_endpoint, payload)

    def fire_email(self, payload: Dict[str, Any]) -> bool:
        """Fire campaign payload to email webhook."""
        return self._post_with_retry(self.email_endpoint, payload)

    def fire(self, payload: Dict[str, Any]) -> bool:
        """
        Fire webhook with payload to configured endpoints.

        For pipeline use, prefer fire_crm() and fire_email() with specific payloads.
        This method is a fallback that fires to CRM only (legacy interface).

        Args:
            payload: Data to send in webhook

        Returns:
            True if successful, False otherwise
        """
        return self.fire_crm(payload)
