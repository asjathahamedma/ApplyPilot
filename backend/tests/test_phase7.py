from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.db.base import Base
from backend.app.main import create_app
from backend.app.models import (
    Application,
    ApplicationAnswer,
    Job,
    Profile,
    QABank,
    Resume,
)
from backend.app.services.form_engine import match_answer

FIXTURE_HTML = Path(__file__).parent / "fixtures" / "generic_multipart_form.html"


class MappingProvider:
    def __init__(self, qa_id):
        self.qa_id = qa_id

    def generate_json(self, prompt, max_attempts=3):
        assert "Do not invent" in prompt
        return {"qa_id": self.qa_id, "confidence": 0.91}


class FakeLocator:
    def __init__(self, page, selector, index=0):
        self.page, self.selector, self.index = page, selector, index

    def nth(self, index):
        return FakeLocator(self.page, self.selector, index)

    def fill(self, value):
        self.page.fields[self.index]["value"] = value

    def select_option(self, value):
        self.page.fields[self.index]["value"] = value

    def check(self):
        self.page.fields[self.index]["checked"] = True

    def uncheck(self):
        self.page.fields[self.index]["checked"] = False

    def set_input_files(self, path):
        self.page.fields[self.index]["value"] = path

    def count(self):
        return len(self.page.fields)

    def get_attribute(self, name):
        return self.page.fields[self.index].get(name)

    def click(self):
        if "button" in self.selector:
            self.page.step += 1
            self.page.url = f"https://fixture.test/apply?step={self.page.step}"
        if "submit" in self.selector:
            self.page.submitted = True


class FixturePage:
    def __init__(self):
        self.fixture_html = FIXTURE_HTML.read_text(encoding="utf-8")
        self.step = 1
        self.url = "https://fixture.test/apply"
        self.fields = []
        self.submitted = False
        self.errors = []
        self._load_step()

    def _load_step(self):
        if self.step == 1:
            self.fields = [
                {
                    "index": 0, "tag": "input", "type": "email", "name": "email",
                    "id": "email", "label": "Email", "value": "", "required": True,
                    "disabled": False, "visible": True, "options": [], "checked": False,
                },
                {
                    "index": 1, "tag": "select", "type": "select", "name": "country",
                    "id": "country", "label": "Country", "group_label": "", "value": "",
                    "required": False, "disabled": False, "visible": True,
                    "options": [
                        {"value": "us", "label": "United States"},
                        {"value": "uk", "label": "United Kingdom"},
                    ],
                    "checked": False,
                },
                {
                    "index": 2, "tag": "input", "type": "radio", "name": "work-arrangement",
                    "id": "", "label": "Preferred work arrangement? Remote",
                    "group_label": "Preferred work arrangement?", "value": "remote",
                    "required": False, "disabled": False, "visible": True,
                    "options": [], "checked": False, "group_indices": [2, 3],
                },
                {
                    "index": 3, "tag": "input", "type": "radio", "name": "work-arrangement",
                    "id": "", "label": "Preferred work arrangement? On-site",
                    "group_label": "Preferred work arrangement?", "value": "onsite",
                    "required": False, "disabled": False, "visible": True,
                    "options": [], "checked": False, "group_indices": [2, 3],
                },
                {
                    "index": 4, "tag": "input", "type": "checkbox", "name": "updates",
                    "id": "", "label": "Would you like to receive updates?",
                    "group_label": "", "value": "", "required": False, "disabled": False,
                    "visible": True, "options": [], "checked": False,
                },
                {
                    "index": 5, "tag": "input", "type": "file", "name": "resume",
                    "id": "resume", "label": "Resume", "group_label": "", "value": "",
                    "required": False, "disabled": False, "visible": True,
                    "options": [], "checked": False,
                },
                {
                    "index": 6, "tag": "input", "type": "text", "name": "authorization",
                    "id": "authorization", "label": "Are you authorized to work in this location?",
                    "value": "", "required": True, "disabled": False, "visible": True,
                    "options": [], "checked": False,
                },
            ]
        else:
            self.fields = [
                {
                    "index": 0, "tag": "textarea", "type": "textarea",
                    "name": "motivation", "id": "motivation",
                    "label": "Why are you interested in this role?", "value": "",
                    "required": True, "disabled": False, "visible": True, "options": [],
                    "checked": False,
                },
            ]

    def evaluate(self, script):
        if "const controls" in script:
            return self.fields
        if "querySelectorAll('button, input[type=submit]" in script:
            if self.step == 1:
                return [{"index": 0, "text": "Next"}]
            return [{"index": 0, "text": "Submit application"}]
        if "[aria-invalid" in script:
            return self.errors
        raise AssertionError("Unexpected browser evaluation")

    def locator(self, selector):
        self._load_step()
        return FakeLocator(self, selector)

    def screenshot(self, path, full_page=True):
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = f"step-{self.step}".encode()
        target.write_bytes(data)
        return data

    def wait_for_load_state(self, *args, **kwargs):
        self._load_step()


class FixtureBrowser:
    def __init__(self):
        self.pages = {}

    def run_application_form(self, application_id, callback, url=None):
        page = self.pages.setdefault(application_id, FixturePage())
        if url:
            page.url = url
        return callback(page)

    def close(self):
        pass


@pytest.fixture()
def form_client(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    browser = FixtureBrowser()
    app = create_app(
        api_token="test-token",
        db_engine=engine,
        storage_dir=tmp_path,
        browser_profile=browser,
    )
    with TestClient(app) as client:
        with Session(engine) as db:
            job = Job(title="Designer", company="Example", job_url="https://fixture.test/apply")
            profile = Profile(full_name="Alex Example", email="alex@example.test")
            answer = QABank(
                question="Why are you interested in this role?",
                answer="The role aligns with my product design experience.",
            )
            db.add_all(
                [
                    job,
                    profile,
                    answer,
                    QABank(question="Preferred work arrangement?", answer="Remote"),
                    QABank(question="Would you like to receive updates?", answer="No"),
                    QABank(question="Country", answer="United States"),
                    Resume(
                        original_filename="resume.pdf",
                        file_path=str(tmp_path / "resume.pdf"),
                        is_primary=True,
                    ),
                ]
            )
            db.commit()
            job_id = job.id
            (tmp_path / "resume.pdf").write_bytes(b"fixture resume")
        yield client, engine, browser, job_id
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_exact_fuzzy_and_ai_mapping_uses_saved_answers():
    profile = Profile(full_name="Alex Example", email="alex@example.test")
    exact, _ = match_answer("Email", profile, [])
    fuzzy, _ = match_answer("Please enter your email address", profile, [])
    first, _ = match_answer("First name", profile, [])
    last, _ = match_answer("Family name", profile, [])
    assert exact and exact.answer == "alex@example.test"
    assert fuzzy and fuzzy.answer == "alex@example.test"
    assert fuzzy.confidence >= 0.8
    assert first and first.answer == "Alex"
    assert last and last.answer == "Example"
    approved = QABank(id=17, question="Why this role?", answer="Saved, reviewed answer.")
    ai_match, source = match_answer(
        "What makes you interested in this position?",
        None,
        [approved],
        MappingProvider(17),
    )
    assert ai_match and ai_match.answer == "Saved, reviewed answer."
    assert ai_match.source == "ai_mapping"
    assert source is approved


def test_generic_form_pauses_resumes_each_step_and_requires_submit_approval(form_client):
    client, engine, browser, job_id = form_client
    headers = {"X-ApplyPilot-Token": "test-token"}
    created = client.post("/applications", headers=headers, json={"job_id": job_id})
    assert created.status_code == 201
    application_id = created.json()["id"]

    started = client.post(f"/applications/{application_id}/forms/start", headers=headers)
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "paused"
    sensitive_action_id = started.json()["pending_action_id"]
    with Session(engine) as db:
        application = db.get(Application, application_id)
        assert application.form_state["status"] == "paused"
        assert application.form_snapshots[0]["screenshot"]
        answers = list(db.scalars(select(ApplicationAnswer)))
        assert any(item.question == "Email" and item.answer == "alex@example.test" for item in answers)
        assert any(item.question == "Preferred work arrangement?" and item.answer == "Remote" for item in answers)
        assert any(item.question == "Would you like to receive updates?" and item.answer == "unchecked" for item in answers)
        assert any(item.question == "Country" and item.answer == "United States" for item in answers)
        assert any(item.question == "Resume" and item.source == "resume" for item in answers)

    answered = client.post(
        f"/pending-actions/{sensitive_action_id}/resolve",
        headers=headers,
        json={"decision": "answer", "answer": "Yes"},
    )
    assert answered.status_code == 200
    continued = client.post(f"/applications/{application_id}/forms/resume", headers=headers)
    assert continued.status_code == 200, continued.text
    assert continued.json()["status"] == "paused"
    paused_action = client.get(
        f"/pending-actions/{continued.json()['pending_action_id']}", headers=headers
    ).json()
    assert paused_action["action_type"] == "submission_confirmation", paused_action
    submit_action_id = continued.json()["pending_action_id"]
    with Session(engine) as db:
        application = db.get(Application, application_id)
        assert len(application.form_snapshots) == 2
        assert application.form_snapshots[1]["screenshot"]
        motivation_answer = db.scalar(
            select(ApplicationAnswer).where(
                ApplicationAnswer.application_id == application_id,
                ApplicationAnswer.question == "Why are you interested in this role?",
            )
        )
        assert motivation_answer is not None, (continued.json(), [
            (item.question, item.answer, item.source)
            for item in db.scalars(select(ApplicationAnswer))
        ])
        assert motivation_answer.source == "qa_bank"

    client.post(
        f"/pending-actions/{submit_action_id}/resolve",
        headers=headers,
        json={"decision": "answer", "answer": "submit"},
    )
    submitted = client.post(f"/applications/{application_id}/forms/resume", headers=headers)
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "submitted"
    assert browser.pages[application_id].submitted
    with Session(engine) as db:
        application = db.get(Application, application_id)
        assert application.form_state["submitted"] is True
        assert application.applied_at is not None
        assert any(snapshot.get("submitted") for snapshot in application.form_snapshots)


def test_playwright_scans_fixture_control_types():
    playwright = pytest.importorskip("playwright.sync_api")
    from backend.app.services.form_engine import extract_form_fields

    runner = playwright.sync_playwright().start()
    try:
        try:
            browser = runner.chromium.launch(headless=True)
        except Exception as error:
            pytest.skip(f"Playwright Chromium is not installed: {error}")
        page = browser.new_page()
        page.set_content(FIXTURE_HTML.read_text(encoding="utf-8"))
        fields = extract_form_fields(page)
        assert {field["type"] for field in fields} >= {
            "email", "select", "radio", "checkbox", "file", "text"
        }
        assert next(field for field in fields if field["type"] == "select")["options"][0]["label"] == "United States"
        browser.close()
    finally:
        runner.stop()


def test_low_confidence_and_validation_errors_pause(form_client):
    client, engine, browser, job_id = form_client
    headers = {"X-ApplyPilot-Token": "test-token"}
    application_id = client.post(
        "/applications", headers=headers, json={"job_id": job_id}
    ).json()["id"]
    page = FixturePage()
    page.fields = [
        {
            "index": 0, "tag": "input", "type": "text", "name": "certificate",
            "id": "certificate", "label": "Required professional certificate number",
            "value": "", "required": True, "disabled": False, "visible": True,
            "options": [], "checked": False,
        }
    ]
    page.evaluate = lambda script: (
        page.fields if "const controls" in script else
        [] if "[aria-invalid" in script else
        [] if "querySelectorAll('button, input[type=submit]" in script else
        []
    )
    browser.pages[application_id] = page
    paused = client.post(
        f"/applications/{application_id}/forms/start", headers=headers
    )
    assert paused.status_code == 200
    action = client.get(
        f"/pending-actions/{paused.json()['pending_action_id']}", headers=headers
    ).json()
    assert action["action_type"] == "low_confidence_answer"

    application_id = client.post(
        "/applications", headers=headers, json={"job_id": job_id}
    ).json()["id"]
    page = FixturePage()
    page.fields = [
        {
            "index": 0, "tag": "input", "type": "email", "name": "email",
            "id": "email", "label": "Email", "value": "", "required": True,
            "disabled": False, "visible": True, "options": [], "checked": False,
        }
    ]
    page.errors = ["Email address is invalid"]
    browser.pages[application_id] = page
    paused = client.post(
        f"/applications/{application_id}/forms/start", headers=headers
    )
    assert paused.status_code == 200
    action = client.get(
        f"/pending-actions/{paused.json()['pending_action_id']}", headers=headers
    ).json()
    assert action["action_type"] == "form_validation_error"
    with Session(engine) as db:
        application = db.get(Application, application_id)
        assert application.form_snapshots[-1]["validation_errors"] == [
            "Email address is invalid"
        ], (paused.json(), application.form_snapshots)
