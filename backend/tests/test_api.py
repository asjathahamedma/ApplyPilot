import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.db.base import Base
from backend.app.main import create_app
from backend.app.models import PendingAction


@pytest.fixture()
def client():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_engine)
    app = create_app(api_token="test-token", db_engine=test_engine)
    with TestClient(app) as test_client:
        yield test_client
    Base.metadata.drop_all(test_engine)
    test_engine.dispose()


def test_health_is_available_without_token(client: TestClient):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

    preflight = client.options(
        "/status",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-applypilot-token",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_profile_and_settings_round_trip(client: TestClient):
    headers = {"X-ApplyPilot-Token": "test-token"}

    profile = client.put(
        "/profile",
        headers=headers,
        json={"full_name": "Avery Applicant", "years_experience": 4},
    )
    assert profile.status_code == 200
    assert profile.json()["full_name"] == "Avery Applicant"
    assert client.get("/profile", headers=headers).json()["years_experience"] == 4
    assert client.get("/jobs", headers=headers).json() == []

    setting = client.put(
        "/settings/theme",
        headers=headers,
        json={"value": "dark"},
    )
    assert setting.status_code == 200
    assert setting.json()["value"] == "dark"
    assert client.get("/settings", headers=headers).json()[0]["key"] == "theme"


def test_protected_endpoints_require_token_and_pending_actions_can_be_resolved(
    client: TestClient,
):
    assert client.get("/status").status_code == 401
    headers = {"X-ApplyPilot-Token": "test-token"}

    with Session(client.app.state.database_engine) as db:
        action = PendingAction(title="Review application", message="Check your answers")
        db.add(action)
        db.commit()
        action_id = action.id

    response = client.get("/pending-actions", headers=headers)
    assert response.status_code == 200
    assert response.json()[0]["title"] == "Review application"
    assert client.patch(
        f"/pending-actions/{action_id}", headers=headers, json={"status": "resolved"}
    ).json()["status"] == "resolved"
