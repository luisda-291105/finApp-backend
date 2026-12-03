from fastapi.testclient import TestClient

from app.main import app
from app.shared.logging import JsonFormatter

client = TestClient(app)


def test_health_returns_ok_and_request_id() -> None:
    response = client.get("/health", headers={"X-Request-ID": "phase0-check-123"})

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-ID"] == "phase0-check-123"


def test_invalid_request_id_is_replaced() -> None:
    response = client.get("/health", headers={"X-Request-ID": "bad id with spaces"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] != "bad id with spaces"


def test_structured_formatter_uses_request_id_attached_to_error_record() -> None:
    import json
    import logging

    record = logging.LogRecord("test", logging.ERROR, __file__, 1, "failed", (), None)
    record.request_id = "request-from-error-handler"

    event = json.loads(JsonFormatter().format(record))

    assert event["request_id"] == "request-from-error-handler"
