"""
Shared rate limiter for API requests.
Mock server enforces 20 requests/minute across all endpoints.
"""
import threading
import time

# 20 req/min = 1 req per 3 seconds. Use 4s for headroom (external traffic, retries).
_MIN_INTERVAL = 4.0
_last_request_time = 0.0
_lock = threading.Lock()


def wait_before_request() -> None:
    """Sleep if needed to stay under rate limit before making a request."""
    global _last_request_time
    with _lock:
        now = time.time()
        elapsed = now - _last_request_time
        if elapsed < _MIN_INTERVAL and _last_request_time > 0:
            sleep_time = _MIN_INTERVAL - elapsed
            time.sleep(sleep_time)
        _last_request_time = time.time()
