import pytest
from fastapi.testclient import TestClient

import agent
import main
import store
import tools


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(agent, "run", lambda msg, hist=None: {
        "reply": f"echo: {msg}", "tool_calls": ["search_kb"], "escalated": False})
    monkeypatch.delenv("ADMIN_API_KEY", raising=False)
    with TestClient(main.app) as c:
        yield c


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_chat_logs_and_metrics(client):
    r = client.post("/chat", json={"message": "hi", "history": [{"role": "user", "content": "x"}]})
    assert r.status_code == 200 and r.json()["reply"] == "echo: hi"
    m = client.get("/metrics").json()
    assert m["chats"] == 1 and m["tool_usage"] == {"search_kb": 1}


def test_refund_approval_flow(client):
    rid = tools.process_refund("ORD-1003", "damaged")["refund_id"]
    assert client.get("/refunds").json()[0]["id"] == rid
    assert client.post(f"/refunds/{rid}/approve").json()["status"] == "approved"
    assert client.post(f"/refunds/{rid}/approve").status_code == 404
    assert store.get_order("ORD-1003")["status"] == "refunded"


def test_reject_and_unknown_refund(client):
    rid = tools.process_refund("ORD-1003", "damaged")["refund_id"]
    assert client.post(f"/refunds/{rid}/reject").json()["status"] == "rejected"
    assert client.post("/refunds/RFD-9999/approve").status_code == 404


def test_escalation_resolve(client):
    eid = tools.escalate_to_human("s", "angry")["escalation_id"]
    assert client.post(f"/escalations/{eid}/resolve").json()["status"] == "resolved"
    assert client.post("/escalations/ESC-9999/resolve").status_code == 404


def test_admin_key_required_when_set(client, monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "secret")
    assert client.get("/refunds").status_code == 401
    assert client.get("/refunds", headers={"X-API-Key": "secret"}).status_code == 200
    assert client.get("/health").status_code == 200  # public
