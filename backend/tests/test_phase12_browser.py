from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from backend.app.db.base import Base
from backend.app.db.session import make_engine
from backend.app.models import Application, Job, PendingAction, Profile, QABank, Resume
from backend.app.services.form_engine import apply_human_answer, run_form_step

FIXTURE = Path(__file__).parent / "fixtures" / "generic_multipart_form.html"


def test_real_browser_fills_fixture_pauses_and_resumes_before_submission(tmp_path):
    playwright_api = pytest.importorskip("playwright.sync_api")
    runner = playwright_api.sync_playwright().start()
    try:
        try:
            browser = runner.chromium.launch(headless=True)
        except Exception as error:
            pytest.skip(f"Playwright Chromium is not installed: {error}")

        engine = make_engine("sqlite://")
        Base.metadata.create_all(engine)
        resume_path = tmp_path / "resume.pdf"
        resume_path.write_bytes(b"local fixture resume")
        page = browser.new_page()
        page.goto(FIXTURE.resolve().as_uri())

        try:
            with Session(engine, expire_on_commit=False) as db:
                job = Job(
                    title="Product designer",
                    company="Example Co",
                    job_url="https://fixture.example.test/apply",
                )
                application = Application()
                profile = Profile(full_name="Alex Example", email="alex@example.test")
                resume = Resume(
                    original_filename="resume.pdf",
                    file_path=str(resume_path),
                    is_primary=True,
                )
                answers = [
                    QABank(question="Country", answer="United States"),
                    QABank(question="Preferred work arrangement?", answer="Remote"),
                    QABank(question="Would you like to receive updates?", answer="No"),
                    QABank(
                        question="Why are you interested in this role?",
                        answer="It aligns with my product design experience.",
                    ),
                ]
                db.add(job)
                db.flush()
                application.job_id = job.id
                db.add_all([application, profile, resume, *answers])
                db.flush()

                result = run_form_step(
                    db, application, page, tmp_path / "screenshots"
                )
                assert result["status"] == "paused"
                assert page.locator("#email").input_value() == "alex@example.test"
                assert page.locator("#country").input_value() == "us"
                assert page.locator('input[name="work-arrangement"][value="remote"]').is_checked()
                assert page.locator('input[name="updates"]').is_checked() is False
                assert page.locator("#resume").evaluate(
                    "(element) => element.files[0].name"
                ) == "resume.pdf"

                sensitive_action = db.get(PendingAction, result["pending_action_id"])
                assert sensitive_action.action_type == "sensitive_question"
                resumed = apply_human_answer(
                    db,
                    application,
                    page,
                    sensitive_action,
                    "Yes",
                    tmp_path / "screenshots",
                )
                assert resumed["status"] == "paused"
                assert page.locator("#authorization").input_value() == "Yes"
                assert page.locator("#step-two").is_visible()
                assert page.locator("#motivation").input_value() == (
                    "It aligns with my product design experience."
                )

                submit_action = db.get(PendingAction, resumed["pending_action_id"])
                assert submit_action.action_type == "submission_confirmation"
                submitted = apply_human_answer(
                    db,
                    application,
                    page,
                    submit_action,
                    "submit",
                    tmp_path / "screenshots",
                )
                assert submitted["status"] == "submitted"
                assert application.form_state["submitted"] is True
                assert application.status == "applied"
                assert any(snapshot.get("submitted") for snapshot in application.form_snapshots)
        finally:
            Base.metadata.drop_all(engine)
            engine.dispose()
            browser.close()
    finally:
        runner.stop()
