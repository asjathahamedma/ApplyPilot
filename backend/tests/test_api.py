import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from unittest.mock import Mock

from backend.app.db.base import Base
from backend.app.main import create_app
from backend.app.models import Application, PendingAction, RunLog
from backend.app.services import secret_store


@pytest.fixture()
def client(tmp_path):
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_engine)
    app = create_app(api_token="test-token", db_engine=test_engine, storage_dir=tmp_path)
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


def test_frontend_is_served_from_loopback_api(tmp_path):
    frontend_dist = tmp_path / "frontend" / "dist"
    assets = frontend_dist / "assets"
    assets.mkdir(parents=True)
    (frontend_dist / "index.html").write_text(
        '<html><script src="/assets/app.js"></script></html>', encoding="utf-8"
    )
    (assets / "app.js").write_text("window.applyPilotLoaded = true;", encoding="utf-8")
    app = create_app(frontend_dist=frontend_dist, storage_dir=tmp_path / "data")

    with TestClient(app) as test_client:
        page = test_client.get("/?apiBase=http://127.0.0.1:1234&token=test")
        script = test_client.get("/assets/app.js")

    assert page.status_code == 200
    assert "/assets/app.js" in page.text
    assert script.status_code == 200
    assert script.text == "window.applyPilotLoaded = true;"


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


def test_phase10_manual_application_list_update_and_csv_export(client: TestClient, tmp_path):
    headers = {"X-ApplyPilot-Token": "test-token"}
    created = client.post(
        "/applications/manual",
        headers=headers,
        json={
            "title": "Product designer",
            "company": "Example Co",
            "location": "Remote",
            "job_url": "https://example.com/careers/role",
            "notes": "Referral from a former colleague",
        },
    )
    assert created.status_code == 201
    application_id = created.json()["id"]

    listed = client.get("/applications", headers=headers)
    assert listed.status_code == 200
    assert listed.json()[0]["job"]["title"] == "Product designer"
    assert listed.json()[0]["notes"] == "Referral from a former colleague"
    screenshot = tmp_path / "application-screenshots" / str(application_id) / "step-001.png"
    screenshot.parent.mkdir(parents=True)
    screenshot.write_bytes(b"image-data")
    with Session(client.app.state.database_engine) as db:
        application = db.get(Application, application_id)
        application.form_snapshots = [{"step": 1, "screenshot": str(screenshot)}]
        db.add(RunLog(level="info", category="application", message="Form captured"))
        db.commit()
    image = client.get(
        f"/applications/{application_id}/screenshots/0",
        headers=headers,
    )
    assert image.status_code == 200
    assert image.content == b"image-data"
    logs = client.get("/logs", headers=headers)
    assert logs.status_code == 200
    assert logs.json()[0]["message"] == "Form captured"

    updated = client.patch(
        f"/applications/{application_id}",
        headers=headers,
        json={"status": "applied", "notes": "Submitted today"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "applied"
    assert updated.json()["applied_at"] is not None

    exported = client.get("/applications/export/csv", headers=headers)
    assert exported.status_code == 200
    assert "Product designer" in exported.text
    assert "Submitted today" in exported.text


def test_phase10_data_export_and_delete_all(client: TestClient, tmp_path):
    headers = {"X-ApplyPilot-Token": "test-token"}
    created = client.post(
        "/applications/manual",
        headers=headers,
        json={"title": "Researcher", "company": "Example"},
    )
    assert created.status_code == 201
    assert client.put(
        "/profile", headers=headers, json={"full_name": "Avery Applicant"}
    ).status_code == 200
    assert client.post(
        "/resumes",
        headers=headers,
        files={"file": ("resume.pdf", b"resume data", "application/pdf")},
    ).status_code == 201

    exported = client.get("/data/export", headers=headers)
    assert exported.status_code == 200
    data = exported.json()
    assert data["format"] == "applypilot-export-v1"
    assert data["applications"][0]["status"] == "saved"
    assert data["profile"][0]["full_name"] == "Avery Applicant"
    assert data["resumes"][0]["file_path"].startswith("resumes/")
    assert data["files"][0]["file_base64"]

    deleted = client.delete("/data", headers=headers)
    assert deleted.status_code == 204
    assert client.get("/applications", headers=headers).json() == []
    assert client.get("/jobs", headers=headers).json() == []
    assert client.get("/profile", headers=headers).json() is None
    assert not (tmp_path / "resumes").exists()


def test_qa_bank_is_prefilled_and_supports_crud(client: TestClient):
    headers = {"X-ApplyPilot-Token": "test-token"}
    seeded = client.get("/qa-bank", headers=headers)
    assert seeded.status_code == 200
    assert len(seeded.json()) >= 5
    first = seeded.json()[0]
    updated = client.put(
        f"/qa-bank/{first['id']}",
        headers=headers,
        json={
            "question": first["question"],
            "answer": "My own answer.",
            "category": "personalized",
            "tags": ["reviewed"],
        },
    )
    assert updated.status_code == 200
    assert updated.json()["answer"] == "My own answer."
    created = client.post(
        "/qa-bank",
        headers=headers,
        json={"question": "A custom question?", "answer": "A custom answer."},
    )
    assert created.status_code == 201
    assert client.delete(f"/qa-bank/{created.json()['id']}", headers=headers).status_code == 204
    for item in client.get("/qa-bank", headers=headers).json():
        assert client.delete(f"/qa-bank/{item['id']}", headers=headers).status_code == 204
    assert client.get("/qa-bank", headers=headers).json() == []
    assert client.put("/qa-bank/999", headers=headers, json={"question": "Missing"}).status_code == 404


def test_resume_upload_primary_download_and_delete(client: TestClient, tmp_path):
    headers = {"X-ApplyPilot-Token": "test-token"}
    first = client.post(
        "/resumes",
        headers=headers,
        files={"file": ("../first.pdf", b"first resume", "application/pdf")},
    )
    assert first.status_code == 201
    first_resume = first.json()
    assert first_resume["original_filename"] == "first.pdf"
    assert first_resume["is_primary"] is True
    assert list((tmp_path / "resumes").glob("*.pdf"))
    downloaded = client.get(f"/resumes/{first_resume['id']}/file", headers=headers)
    assert downloaded.status_code == 200
    assert downloaded.content == b"first resume"

    second = client.post(
        "/resumes",
        headers=headers,
        files={"file": ("second.docx", b"second resume", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert second.status_code == 201
    assert second.json()["is_primary"] is False
    assert client.post(f"/resumes/{second.json()['id']}/primary", headers=headers).json()["is_primary"]
    assert client.delete(f"/resumes/{second.json()['id']}", headers=headers).status_code == 204
    resumes = client.get("/resumes", headers=headers).json()
    assert len(resumes) == 1 and resumes[0]["is_primary"] is True
    assert client.post(
        "/resumes",
        headers=headers,
        files={"file": ("malware.exe", b"not a resume", "application/octet-stream")},
    ).status_code == 415
    assert client.get("/resumes/999/file", headers=headers).status_code == 404


def test_search_config_crud(client: TestClient):
    headers = {"X-ApplyPilot-Token": "test-token"}
    created = client.post(
        "/search-configs",
        headers=headers,
        json={"name": "Design roles", "keywords": ["designer"], "locations": ["Remote"]},
    )
    assert created.status_code == 201
    config_id = created.json()["id"]
    assert client.get("/search-configs", headers=headers).json()[0]["name"] == "Design roles"
    updated = client.put(
        f"/search-configs/{config_id}",
        headers=headers,
        json={"name": "Senior design roles", "enabled": True, "keywords": ["lead"]},
    )
    assert updated.status_code == 200
    assert updated.json()["enabled"] is True
    assert client.delete(f"/search-configs/{config_id}", headers=headers).status_code == 204
    assert client.put("/search-configs/999", headers=headers, json={"name": "Missing"}).status_code == 404


def test_credentials_never_return_secret_and_provider_test(client: TestClient, monkeypatch):
    headers = {"X-ApplyPilot-Token": "test-token"}
    stored = {}
    monkeypatch.setattr("backend.app.main.save_secret", lambda name, value: stored.update({name: value}))
    monkeypatch.setattr("backend.app.main.read_secret", lambda name: stored.get(name))
    monkeypatch.setattr("backend.app.main.remove_secret", lambda name: stored.pop(name, None))
    get_response = Mock(status_code=200)
    monkeypatch.setattr("backend.app.main.httpx.get", lambda *args, **kwargs: get_response)

    secret = "never-return-this-test-key"
    saved = client.put("/secrets/openai", headers=headers, json={"value": secret})
    assert saved.status_code == 200
    assert secret not in saved.text
    statuses = client.get("/secrets", headers=headers)
    assert statuses.status_code == 200
    assert any(
        item["name"] == "openai" and item["configured"] for item in statuses.json()
    )
    tested = client.post("/secrets/openai/test", headers=headers)
    assert tested.json() == {"configured": True, "valid": True, "message": "Connection verified."}
    assert secret not in tested.text
    assert client.delete("/secrets/openai", headers=headers).status_code == 204
    assert stored == {}


def test_secret_store_rejects_plaintext_keyring(monkeypatch):
    unsafe_backend = type(
        "FileKeyring", (), {"priority": 1, "__module__": "keyrings.alt.file"}
    )()
    monkeypatch.setattr(secret_store.keyring, "get_keyring", lambda: unsafe_backend)
    with pytest.raises(RuntimeError, match="No secure operating-system credential store"):
        secret_store.save_secret("openai", "secret")

    safe_backend = type(
        "SystemKeyring", (), {"priority": 1, "__module__": "keyring.backends.SecretService"}
    )()
    monkeypatch.setattr(secret_store.keyring, "get_keyring", lambda: safe_backend)
    saved = {}
    monkeypatch.setattr(
        secret_store.keyring,
        "set_password",
        lambda service, name, value: saved.update({(service, name): value}),
    )
    secret_store.save_secret("openai", "credential")
    assert saved == {("ApplyPilot", "openai"): "credential"}
