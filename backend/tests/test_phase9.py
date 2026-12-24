from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.db.base import Base
from backend.app.main import create_app
from backend.app.models import Application, Job, Resume, RunLog, Setting, TailoredResume
from backend.app.schemas.resume import StructuredResume
from backend.app.services.tailoring import generate_cover_letter, tailor_resume


class SequenceProvider:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = 0

    def generate_json(self, _prompt, max_attempts=3):
        self.calls += 1
        return self.responses.pop(0)


@pytest.fixture()
def app_client(tmp_path, monkeypatch):
    import backend.app.main as main_module

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    def fake_render(resume, output_path=None):
        path = output_path
        if path is not None:
            path.write_bytes(b"%PDF test")
        return b"%PDF test"

    monkeypatch.setattr(main_module, "render_resume_pdf", fake_render)
    app = create_app(
        api_token="phase9-token",
        db_engine=engine,
        storage_dir=tmp_path,
    )
    with TestClient(app) as client:
        yield client, engine, tmp_path
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_tailoring_retries_once_then_uses_base_without_fabricated_content():
    base = StructuredResume(
        experience=[{
            "title": "Engineer",
            "company": "Northwind",
            "bullets": ["Built Python APIs"],
        }],
        skills=["Python"],
    )
    unsupported = base.model_dump()
    unsupported["experience"][0]["company"] = "Contoso"
    provider = SequenceProvider(unsupported, unsupported)

    result = tailor_resume(provider, base, {"title": "Engineer", "company": "Acme"})

    assert provider.calls == 2
    assert not result.validated
    assert result.resume == base
    assert result.issues


def test_tailoring_accepts_a_valid_reordered_resume():
    base = StructuredResume(
        experience=[{
            "title": "Engineer",
            "company": "Northwind",
            "bullets": ["Built Python APIs"],
        }],
        skills=["Python"],
    )
    provider = SequenceProvider(base.model_dump())

    result = tailor_resume(provider, base, {"title": "Engineer", "company": "Acme"})

    assert provider.calls == 1
    assert result.validated
    assert result.resume == base


def test_cover_letter_uses_the_same_no_fabrication_validator_and_retries():
    base = StructuredResume(summary="Built Python APIs for production teams", skills=["Python"])
    provider = SequenceProvider(
        {"cover_letter": "I built Python APIs and managed 500 engineers."},
        {"cover_letter": "I am excited about the Engineer opportunity at Acme. I built Python APIs for production teams."},
    )

    letter, issues = generate_cover_letter(
        provider, base, {"title": "Engineer", "company": "Acme"}
    )

    assert provider.calls == 2
    assert "managed 500 engineers" not in letter
    assert letter.startswith("I am excited")
    assert issues == []


def test_job_tailoring_persists_fallback_json_pdf_diff_and_log(app_client):
    client, engine, tmp_path = app_client
    headers = {"X-ApplyPilot-Token": "phase9-token"}
    base = StructuredResume(
        contact={"full_name": "Avery Applicant"},
        summary="Built Python services",
        skills=["Python"],
    )
    with Session(engine) as db:
        job = Job(title="Engineer", company="Acme", description="Python role")
        resume = Resume(
            title="Base",
            original_filename="base.pdf",
            file_path=str(tmp_path / "resumes" / "base.pdf"),
            is_primary=True,
            parsed_data=base.model_dump(),
        )
        db.add_all([job, resume])
        db.commit()
        job_id = job.id

    response = client.post(
        f"/jobs/{job_id}/tailor",
        headers=headers,
        json={"generate_cover_letter": False},
    )

    assert response.status_code == 201
    record = response.json()
    assert record["status"] == "fallback"
    assert record["content_data"] == base.model_dump()
    assert record["diff_data"] == []
    assert Path(record["output_path"]).is_file()
    assert client.get(f"/tailored-resumes/{record['id']}", headers=headers).status_code == 200
    assert client.get(f"/tailored-resumes/{record['id']}/pdf", headers=headers).content.startswith(b"%PDF")
    with Session(engine) as db:
        saved = db.get(TailoredResume, record["id"])
        log = db.scalar(select(RunLog).where(RunLog.category == "tailoring"))
        assert saved is not None and saved.job_id == job_id
        assert log is not None and log.level == "warning"


def test_tailor_and_ask_pauses_application_for_approval(app_client):
    client, engine, tmp_path = app_client
    headers = {"X-ApplyPilot-Token": "phase9-token"}
    base = StructuredResume(
        experience=[{
            "title": "Engineer",
            "company": "Northwind",
            "bullets": ["Built Python APIs"],
        }],
        skills=["Python"],
    )
    tailored = base.model_dump()
    tailored["summary"] = "Built Python APIs"
    class Provider:
        def generate_json(self, prompt, max_attempts=3):
            return tailored

    client.app.state.tailoring_provider_factory = Provider
    with Session(engine) as db:
        job = Job(title="Engineer", company="Acme", job_url="https://example.org/apply")
        resume = Resume(
            title="Base",
            original_filename="base.pdf",
            file_path=str(tmp_path / "resumes" / "base.pdf"),
            is_primary=True,
            parsed_data=base.model_dump(),
        )
        db.add_all([job, resume])
        db.flush()
        application = Application(job_id=job.id, tracking_url="https://example.org/apply")
        db.add(application)
        db.add(Setting(key="tailor_mode", value="tailor-and-ask"))
        db.commit()
        application_id = application.id

    response = client.post(f"/applications/{application_id}/forms/start", headers=headers)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "tailoring_review"
    record_id = result["tailored_resume_id"]
    saved_record = client.get(f"/tailored-resumes/{record_id}", headers=headers).json()
    assert saved_record["status"] == "pending_review"
    assert any(change["field"] == "summary" for change in saved_record["diff_data"])
    assert Path(saved_record["output_path"]).is_file()
    review = client.post(
        f"/tailored-resumes/{record_id}/decision",
        headers=headers,
        json={"decision": "approve"},
    )
    assert review.status_code == 200
    assert review.json()["status"] == "approved"
    with Session(engine) as db:
        application = db.get(Application, application_id)
        assert application.form_state["status"] == "ready"
        assert Path(application.form_state["tailored_resume_path"]).is_file()
