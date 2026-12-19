from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.rate_limit import WriteRateLimitMiddleware


def create_limited_client(max_requests=2):
    app = FastAPI()
    app.add_middleware(
        WriteRateLimitMiddleware,
        max_requests=max_requests,
        window_seconds=60,
        max_clients=10,
    )

    @app.post("/write")
    def write():
        return {"ok": True}

    @app.get("/read")
    def read():
        return {"ok": True}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return TestClient(app)


def test_write_rate_limit_returns_429_and_retry_after():
    client = create_limited_client(max_requests=2)
    assert client.post("/write").status_code == 200
    assert client.post("/write").status_code == 200

    limited = client.post("/write")

    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) >= 1
    assert limited.json()["detail"] == "Too many write requests. Please retry later."


def test_rate_limit_does_not_block_read_requests_or_health_checks():
    client = create_limited_client(max_requests=1)
    assert client.post("/write").status_code == 200
    assert client.post("/write").status_code == 429
    assert client.get("/read").status_code == 200
    assert client.get("/health").status_code == 200


def test_rate_limit_is_scoped_to_bearer_token():
    client = create_limited_client(max_requests=1)
    assert client.post("/write", headers={"Authorization": "Bearer token-a"}).status_code == 200
    assert client.post("/write", headers={"Authorization": "Bearer token-a"}).status_code == 429
    assert client.post("/write", headers={"Authorization": "Bearer token-b"}).status_code == 200
