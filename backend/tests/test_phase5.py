from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from starlette.websockets import WebSocketDisconnect

from backend.app.db.base import Base
from backend.app.main import create_app
from backend.app.models import Application, ApplicationAnswer, Job, PendingAction


@pytest.fixture()
def client(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    app = create_app(api_token="test-token", db_engine=engine, storage_dir=tmp_path)
    with TestClient(app) as test_client:
        yield test_client
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_pending_action_crud_broadcasts_and_pauses_job(client: TestClient):
    headers = {"X-ApplyPilot-Token": "test-token"}
    with Session(client.app.state.database_engine) as db:
        job = Job(title="Designer", company="Acme", status="queued")
        db.add(job)
        db.commit()
        job_id = job.id
        application = Application(job_id=job_id)
        db.add(application)
        db.commit()
        application_id = application.id

    assert client.get("/pending-actions").status_code == 401
    with client.websocket_connect("/ws/pending-actions?token=test-token") as socket:
        created = client.post(
            "/pending-actions",
            headers=headers,
            json={
                "application_id": application_id,
                "action_type": "answer_question",
                "title": "Work authorization",
                "message": "Are you authorized to work here?",
                "details": {"question": "Are you authorized to work here?"},
                "screenshot": "data:image/png;base64,aGVsbG8=",
                "ai_suggestion": "Review your own eligibility before answering.",
                "timeout_seconds": 60,
            },
        )
        assert created.status_code == 201
        event = socket.receive_json()
        assert event["event"] == "pending_action.created"
        assert event["pending_action"]["id"] == created.json()["id"]
        action_id = created.json()["id"]
        assert created.json()["screenshot"].startswith("data:image/png")
        assert created.json()["ai_suggestion"]
        assert created.json()["timeout_seconds"] == 60
        assert created.json()["expires_at"]

        with Session(client.app.state.database_engine) as db:
            assert db.get(Job, job_id).status == "needs_attention"

        fetched = client.get(f"/pending-actions/{action_id}", headers=headers)
        assert fetched.status_code == 200
        assert client.get("/pending-actions", headers=headers).json()[0]["id"] == action_id
        updated = client.patch(
            f"/pending-actions/{action_id}",
            headers=headers,
            json={"title": "Confirm work authorization", "timeout_seconds": 90},
        )
        assert updated.status_code == 200
        assert updated.json()["timeout_seconds"] == 90
        assert updated.json()["expires_at"]
        assert socket.receive_json()["event"] == "pending_action.updated"

        resolved = client.post(
            f"/pending-actions/{action_id}/resolve",
            headers=headers,
            json={"decision": "answer", "answer": "Yes, I am authorized."},
        )
        assert resolved.status_code == 200
        assert resolved.json()["status"] == "answered"
        assert resolved.json()["details"]["response"] == {
            "decision": "answer",
            "answer": "Yes, I am authorized.",
        }
        assert socket.receive_json()["event"] == "pending_action.updated"

    with Session(client.app.state.database_engine) as db:
        assert db.get(Job, job_id).status == "queued"
        answer = db.scalar(select(ApplicationAnswer))
        assert answer.question == "Are you authorized to work here?"
        assert answer.answer == "Yes, I am authorized."
    assert client.get("/pending-actions", headers=headers).json() == []
    assert client.delete(f"/pending-actions/{action_id}", headers=headers).status_code == 204
    assert client.get(f"/pending-actions/{action_id}", headers=headers).status_code == 404


@pytest.mark.parametrize(
    "action_type",
    [
        "answer_question",
        "confirmation_required",
        "form_review",
        "human_review",
        "login_required",
        "review_application",
        "submission_confirmation",
        "verification_required",
    ],
)
def test_human_action_types_share_the_pause_and_resolve_flow(client: TestClient, action_type):
    headers = {"X-ApplyPilot-Token": "test-token"}
    with Session(client.app.state.database_engine) as db:
        job = Job(title="Product designer")
        db.add(job)
        db.commit()
        job_id = job.id

    created = client.post(
        "/pending-actions",
        headers=headers,
        json={"job_id": job_id, "action_type": action_type, "title": "Human review"},
    )
    assert created.status_code == 201
    assert created.json()["status"] == "pending"
    with Session(client.app.state.database_engine) as db:
        assert db.get(Job, job_id).status == "needs_attention"

    resolved = client.post(
        f"/pending-actions/{created.json()['id']}/resolve",
        headers=headers,
        json={"decision": "skip"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "skipped"
    with Session(client.app.state.database_engine) as db:
        assert db.get(Job, job_id).status == "new"


def test_pending_action_websocket_requires_the_api_token(client: TestClient):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/pending-actions"):
            pass


@pytest.mark.parametrize(
    ("decision", "expected_status", "expected_job_status"),
    [
        ("answer", "answered", "new"),
        ("save", "saved", "new"),
        ("skip", "skipped", "new"),
        ("stop", "stopped", "stopped"),
    ],
)
def test_pending_action_decisions_restore_or_stop_job(
    client: TestClient, decision, expected_status, expected_job_status
):
    headers = {"X-ApplyPilot-Token": "test-token"}
    with Session(client.app.state.database_engine) as db:
        job = Job(title="Engineer", status="new")
        db.add(job)
        db.commit()
        job_id = job.id
    action = client.post(
        "/pending-actions",
        headers=headers,
        json={"job_id": job_id, "action_type": "human_review", "title": "Review"},
    ).json()
    resolved = client.post(
        f"/pending-actions/{action['id']}/resolve",
        headers=headers,
        json={"decision": decision, "answer": "A human response"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == expected_status
    with Session(client.app.state.database_engine) as db:
        assert db.get(Job, job_id).status == expected_job_status


def test_pending_actions_timeout_and_delete_are_bot_safe(client: TestClient):
    headers = {"X-ApplyPilot-Token": "test-token"}
    with Session(client.app.state.database_engine) as db:
        job = Job(title="Analyst", status="queued")
        db.add(job)
        db.commit()
        action = PendingAction(
            job_id=job.id,
            title="Timed review",
            details={"_previous_job_status": "queued"},
            status="pending",
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        )
        job.status = "needs_attention"
        db.add(action)
        db.commit()
        action_id = action.id
        job_id = job.id
    assert client.get("/pending-actions", headers=headers).json() == []
    with Session(client.app.state.database_engine) as db:
        assert db.get(PendingAction, action_id).status == "timed_out"
        assert db.get(Job, job_id).status == "stopped"

    assert client.delete("/pending-actions/999", headers=headers).status_code == 404


def test_pending_action_timeout_uses_configured_setting(client: TestClient):
    headers = {"X-ApplyPilot-Token": "test-token"}
    saved = client.put(
        "/settings/pending_action_timeout_seconds",
        headers=headers,
        json={"value": 45},
    )
    assert saved.status_code == 200
    action = client.post(
        "/pending-actions",
        headers=headers,
        json={"action_type": "verification_required", "title": "Verify account"},
    )
    assert action.status_code == 201
    assert action.json()["timeout_seconds"] == 45
    assert action.json()["expires_at"]

    client.put(
        "/settings/pending_action_timeout_seconds",
        headers=headers,
        json={"value": 0},
    )
    without_timeout = client.post(
        "/pending-actions",
        headers=headers,
        json={"action_type": "human_review", "title": "Review"},
    )
    assert without_timeout.json()["timeout_seconds"] == 0
    assert without_timeout.json()["expires_at"] is None


def test_stop_closes_all_pending_actions_for_the_job(client: TestClient):
    headers = {"X-ApplyPilot-Token": "test-token"}
    with Session(client.app.state.database_engine) as db:
        job = Job(title="Researcher", status="queued")
        db.add(job)
        db.commit()
        job_id = job.id
    first = client.post(
        "/pending-actions",
        headers=headers,
        json={"job_id": job_id, "title": "Review one"},
    ).json()
    second = client.post(
        "/pending-actions",
        headers=headers,
        json={"job_id": job_id, "title": "Review two"},
    ).json()
    stopped = client.post(
        f"/pending-actions/{first['id']}/resolve",
        headers=headers,
        json={"decision": "stop"},
    )
    assert stopped.json()["status"] == "stopped"
    all_actions = client.get(
        "/pending-actions?include_resolved=true", headers=headers
    ).json()
    assert {item["id"] for item in all_actions} == {first["id"], second["id"]}
    assert {item["status"] for item in all_actions} == {"stopped"}
    with Session(client.app.state.database_engine) as db:
        assert db.get(Job, job_id).status == "stopped"
