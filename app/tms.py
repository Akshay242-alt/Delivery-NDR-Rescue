"""Reliable TMS adapter. Retry writes using an unchanged idempotency key."""
import hashlib
import logging
import os
import random
import threading
import time
from collections import defaultdict, deque
from typing import Iterator
from urllib.parse import quote
import httpx

log = logging.getLogger("rescue.tms")
BASE_URL = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/")

class TMSError(Exception):
    def __init__(self, status: int, retryable: bool = False):
        super().__init__(f"TMS request failed (HTTP {status})")
        self.status, self.retryable = status, retryable

class RateLimiter:
    def __init__(self, limit=30, period=60):
        self.limit, self.period = limit, period
        self.events = defaultdict(deque)
        self.lock = threading.Lock()

    def acquire(self, identity):
        while True:
            with self.lock:
                now = time.monotonic()
                q = self.events[identity]
                while q and now - q[0] >= self.period:
                    q.popleft()
                if len(q) < self.limit:
                    q.append(now)
                    return
                delay = max(.02, self.period - (now - q[0]))
            time.sleep(delay)

limiter = RateLimiter()

def stable_key(ndr_id: str, action: str) -> str:
    # One accepted outcome of each type per NDR. Never include PII.
    return "rescue-" + hashlib.sha256(f"{ndr_id}:{action}".encode()).hexdigest()[:40]

class TMSClient:
    def __init__(self, key: str, *, base_url=BASE_URL, transport=None, sleep=time.sleep, rate_limiter=limiter):
        self.key = key
        self.identity = hashlib.sha256(key.encode()).hexdigest()
        self.sleep = sleep
        self.limiter = rate_limiter
        self.on_retry = None
        self.http = httpx.Client(base_url=base_url, headers={"Authorization": f"Bearer {key}"},
                                 timeout=httpx.Timeout(15, connect=5), transport=transport)
    def close(self):
        self.http.close()

    def request(self, method, path, *, params=None, data=None, idem=None):
        if method == "POST" and not idem:
            raise ValueError("Every mutation must have an idempotency key")
        headers = {"Idempotency-Key": idem} if idem else {}
        last = 503
        for attempt in range(5):
            self.limiter.acquire(self.identity)
            try:
                r = self.http.request(method, path, params=params, json=data, headers=headers)
                last = r.status_code
                if 200 <= last < 300:
                    return r.json() if r.content else {}
                if last != 429 and last < 500:
                    raise TMSError(last)
                try:
                    retry_after = float(r.headers.get("Retry-After", 0))
                except ValueError:
                    retry_after = 0
            except httpx.TransportError:
                last, retry_after = 503, 0
            if attempt < 4:
                delay = max(retry_after, min(8, .5 * 2**attempt + random.uniform(0, .25)))
                # Do not log paths, payloads, authorization, or response bodies.
                log.warning("TMS transient error status=%s; retry=%s", last, attempt + 1)
                if self.on_retry:
                    self.on_retry(last,attempt+1)
                self.sleep(delay)
        raise TMSError(last, True)

    def ndr(self, awb):
        result = self.request("GET", "/v1/ndr", params={"awb": awb, "page": 1, "per_page": 50})
        rows = result.get("data", [])
        match=next((row for row in rows if row["awb"]==awb),None)
        if not match:
            raise TMSError(404)
        return match

    def iter_ndrs(self, status="open") -> Iterator[dict]:
        page, seen = 1, set()
        while page is not None and page not in seen:
            seen.add(page)
            result = self.request("GET", "/v1/ndr", params={"status": status, "page": page, "per_page": 50})
            yield from result.get("data", [])
            page = result.get("next_page")

    def shipment(self, awb):
        return self.request("GET", f"/v1/shipments/{quote(awb, safe='')}")

    def serviceable(self, pin):
        if len(pin) != 6 or not pin.isascii() or not pin.isdigit() or pin.startswith("0"):
            return False
        result = self.request("GET", f"/v1/pincodes/{pin}")
        return bool(result.get("valid") and result.get("serviceable"))

    def write(self, awb, action, payload, idem):
        endpoint = {"reattempt":"reattempt", "address_update":"address", "prepaid":"payment-mode",
                    "rto":"rto", "opt_out":"opt-out"}[action]
        return self.request("POST", f"/v1/shipments/{quote(awb, safe='')}/{endpoint}", data=payload, idem=idem)
