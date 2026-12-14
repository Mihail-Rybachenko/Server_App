from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from internal.controller.errors import install_error_handlers
from internal.controller.limits import RateLimit


def test_window_expires_and_returns_retry_header():
    now = [0]
    app = FastAPI(dependencies=[Depends(RateLimit(2, lambda: now[0]))])
    install_error_handlers(app)

    @app.get("/")
    def probe():
        return True

    with TestClient(app) as client:
        for _ in range(2):
            assert client.get("/").status_code == 200
        blocked = client.get("/")
        assert blocked.status_code == 429
        assert blocked.headers["Retry-After"] == "60"
        assert blocked.json()["error"]["requestId"] == blocked.headers["X-Request-ID"]
        now[0] = 60
        assert client.get("/").status_code == 200
