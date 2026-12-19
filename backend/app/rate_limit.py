"""Bounded, process-local rate limiting for API write requests."""
from collections import OrderedDict, deque
from hashlib import sha256
from threading import Lock
from time import monotonic
from math import ceil

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class WriteRateLimitMiddleware(BaseHTTPMiddleware):
    """Limit write requests per bearer token, or per client address when unauthenticated.

    This is a lightweight single-process safety net, not a distributed rate limiter.
    """

    def __init__(
        self,
        app,
        max_requests: int = 300,
        window_seconds: int = 60,
        max_clients: int = 10000,
        exempt_paths: tuple[str, ...] = ("/health", "/ready"),
    ):
        super().__init__(app)
        if max_requests < 1 or window_seconds < 1 or max_clients < 1:
            raise ValueError("Rate-limit settings must be positive")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_clients = max_clients
        self.exempt_paths = frozenset(exempt_paths)
        self._requests: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = Lock()

    @staticmethod
    def _client_key(request: Request) -> str:
        authorization = request.headers.get("authorization", "")
        scheme, _, credential = authorization.partition(" ")
        if scheme.lower() == "bearer" and credential:
            return "token:" + sha256(credential.encode("utf-8")).hexdigest()
        host = request.client.host if request.client else "unknown"
        return "ip:" + host

    async def dispatch(self, request: Request, call_next):
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"} or request.url.path in self.exempt_paths:
            return await call_next(request)

        now = monotonic()
        key = self._client_key(request)
        with self._lock:
            events = self._requests.get(key)
            if events is None:
                events = deque()
                self._requests[key] = events
            else:
                self._requests.move_to_end(key)
            cutoff = now - self.window_seconds
            while events and events[0] <= cutoff:
                events.popleft()

            if len(events) >= self.max_requests:
                retry_after = max(1, ceil(self.window_seconds - (now - events[0])))
                response = JSONResponse(
                    status_code=429,
                    content={"detail": "Too many write requests. Please retry later."},
                    headers={"Retry-After": str(retry_after)},
                )
            else:
                events.append(now)
                response = None

            while len(self._requests) > self.max_clients:
                self._requests.popitem(last=False)

        if response is not None:
            return response
        return await call_next(request)
