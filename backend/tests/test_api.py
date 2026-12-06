"""Ручки API без живой базы: подключение подменяется, математика настоящая."""

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch):
    import app.db as db

    monkeypatch.setattr(db, "init_db", lambda: None)
    monkeypatch.setattr(db, "add_log", lambda action, message: None)
    monkeypatch.setattr(db, "save_solution", lambda task_id, result: None)

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_solve_square(client):
    response = client.post(
        "/solve",
        json={
            "algorithm": "brute",
            "cities": [
                {"name": "A", "x": 0, "y": 0},
                {"name": "B", "x": 0, "y": 1},
                {"name": "C", "x": 1, "y": 1},
                {"name": "D", "x": 1, "y": 0},
            ],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["distance"] == pytest.approx(4)
    assert body["algorithm"] == "brute"
    assert body["elapsed_seconds"] >= 0
    assert body["route"][0] == "A"


def test_stats_endpoint(client, monkeypatch):
    import app.db as db

    monkeypatch.setattr(
        db,
        "activity_stats",
        lambda: [{"action": "solve", "count": 3}, {"action": "create", "count": 1}],
    )
    response = client.get("/stats")
    assert response.status_code == 200
    body = response.json()
    assert body[0]["action"] == "solve"
    assert body[0]["count"] == 3
