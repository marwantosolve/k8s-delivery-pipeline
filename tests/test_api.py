import pytest
from fastapi.testclient import TestClient

from app.main import TASKS, app

TOKEN = {"X-API-Token": "test-token"}


@pytest.fixture()
def client():
    TASKS.clear()
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["env"] == "test"


def test_ready(client):
    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json()["status"] == "ready"


def test_create_requires_token(client):
    r = client.post("/api/tasks", json={"title": "no token"})
    assert r.status_code == 401


def test_create_rejects_wrong_token(client):
    r = client.post("/api/tasks", json={"title": "bad token"}, headers={"X-API-Token": "nope"})
    assert r.status_code == 401


def test_create_read_delete_roundtrip(client):
    created = client.post("/api/tasks", json={"title": "write the README", "priority": 2}, headers=TOKEN)
    assert created.status_code == 201
    task = created.json()
    assert task["title"] == "write the README"
    assert task["priority"] == 2
    assert task["done"] is False

    fetched = client.get(f"/api/tasks/{task['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == task["id"]

    listed = client.get("/api/tasks")
    assert listed.status_code == 200
    assert [t["id"] for t in listed.json()] == [task["id"]]

    deleted = client.delete(f"/api/tasks/{task['id']}", headers=TOKEN)
    assert deleted.status_code == 204
    assert client.get(f"/api/tasks/{task['id']}").status_code == 404


def test_unknown_task_is_404(client):
    assert client.get("/api/tasks/does-not-exist").status_code == 404
    assert client.delete("/api/tasks/does-not-exist", headers=TOKEN).status_code == 404


def test_invalid_body_is_422(client):
    assert client.post("/api/tasks", json={"title": ""}, headers=TOKEN).status_code == 422
    assert client.post("/api/tasks", json={"title": "ok", "priority": 9}, headers=TOKEN).status_code == 422


def test_task_limit_is_enforced(client):
    for i in range(5):
        assert client.post("/api/tasks", json={"title": f"task {i}"}, headers=TOKEN).status_code == 201
    overflow = client.post("/api/tasks", json={"title": "one too many"}, headers=TOKEN)
    assert overflow.status_code == 409
    assert "limit" in overflow.json()["detail"]


def test_metrics_expose_request_counters(client):
    client.get("/health")
    client.get("/health")
    body = client.get("/metrics").text
    assert "http_requests_total" in body
    assert "http_request_duration_seconds_bucket" in body
    assert 'path="/health"' in body
