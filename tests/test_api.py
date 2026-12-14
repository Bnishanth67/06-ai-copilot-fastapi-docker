"""FastAPI integration tests for health, UI, Q&A, rate limiting, and pilot telemetry."""

from pathlib import Path
from fastapi.testclient import TestClient

from src.main import create_app


def test_end_to_end_copilot_api_and_pilot_metrics(tmp_path: Path):
    app = create_app(db_path=tmp_path / "test_telemetry.db", rate_limit_per_min=3)
    client = TestClient(app)

    assert client.get("/health").status_code == 200
    assert "Enterprise AI Ops Copilot" in client.get("/").text

    ask_resp = client.post(
        "/api/ask",
        json={"user_id": "pilot-alice", "query": "What is the P1 incident escalation policy?"},
    )
    assert ask_resp.status_code == 200
    body = ask_resp.json()
    assert "KB-02" in body["citations"]

    fb_resp = client.post(
        "/api/feedback",
        json={
            "request_id": body["request_id"],
            "user_id": "pilot-alice",
            "helpful": True,
            "comment": "Clear SLA answer",
        },
    )
    assert fb_resp.status_code == 200

    # Trigger rate limit on 4th request for same user
    client.post("/api/ask", json={"user_id": "pilot-alice", "query": "Warehouse SLA?"})
    client.post("/api/ask", json={"user_id": "pilot-alice", "query": "Refund policy?"})
    limited = client.post("/api/ask", json={"user_id": "pilot-alice", "query": "Extra call"})
    assert limited.status_code == 429

    metrics = client.get("/api/metrics").json()
    assert metrics["active_pilot_users"] == 1
    assert metrics["total_requests"] == 3
    assert metrics["helpful_rate"] == 1.0
