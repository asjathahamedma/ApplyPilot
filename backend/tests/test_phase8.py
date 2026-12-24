from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.db.base import Base
from backend.app.models import Application, Job, PendingAction, Profile, SearchRun, Setting
from backend.app.platforms.handlers import (
    HANDLERS,
    GlassdoorHandler,
    GreenhouseHandler,
    IndeedHandler,
    LinkedInHandler,
    ReedHandler,
    TopJobsLKHandler,
    handler_for_job,
)
from backend.app.services.pending_actions import resolve_pending_action
from backend.app.platforms.searchers import SearchVerificationRequiredError
from backend.app.services.search_orchestrator import SearchOrchestrator


class Locator:
    def __init__(self, visible=False, text="", attributes=None):
        self.visible = visible
        self.text = text
        self.attributes = attributes or {}
        self.first = self

    def count(self):
        return int(self.visible or bool(self.text or self.attributes))

    def is_visible(self):
        return self.visible

    def is_enabled(self):
        return True

    def inner_text(self, timeout=None):
        return self.text

    def get_attribute(self, name):
        return self.attributes.get(name)


class Page:
    def __init__(self, visible=(), url="https://example.test/job"):
        self.visible = set(visible)
        self.url = url

    def locator(self, selector):
        return Locator(visible=selector in self.visible)

    def screenshot(self, **kwargs):
        return b"fixture"


def _database():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return engine


def test_platform_handlers_have_search_detail_and_apply_interface():
    expected = {
        "linkedin": LinkedInHandler,
        "indeed": IndeedHandler,
        "glassdoor": GlassdoorHandler,
        "reed": ReedHandler,
        "topjobs_lk": TopJobsLKHandler,
        "greenhouse": GreenhouseHandler,
        "lever": "backend.app.platforms.lever.selectors",
        "workday": "backend.app.platforms.workday.selectors",
        "ashby": "backend.app.platforms.ashby.selectors",
        "smartrecruiters": "backend.app.platforms.smartrecruiters.selectors",
        "generic": "backend.app.platforms.generic.selectors",
    }
    assert set(HANDLERS) == set(expected)
    for platform, value in expected.items():
        handler = HANDLERS[platform]
        assert callable(handler.login_check)
        assert callable(handler.search)
        assert callable(handler.fetch_details)
        assert callable(handler.apply)
        if isinstance(value, str):
            assert handler.selectors_module == value
        else:
            assert isinstance(handler, value)


def test_handler_login_check_and_apply_pause_for_verification():
    engine = _database()
    try:
        with Session(engine) as db:
            job = Job(source="linkedin", job_url="https://linkedin.test/job")
            db.add(job)
            db.flush()
            application = Application(job_id=job.id)
            db.add(application)
            db.flush()
            handler = HANDLERS["linkedin"]
            page = Page(visible={"[data-sitekey]"})

            assert handler.login_check(page) == "verification_required"
            result = handler.apply(db, application, page, Path("screenshots"))
            assert result["status"] == "paused"
            action = db.get(PendingAction, result["pending_action_id"])
            assert action.action_type == "verification_required"
            assert action.details["platform"] == "linkedin"
            assert application.form_state["status"] == "paused"
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_topjobs_email_waits_for_approval_before_sending():
    engine = _database()
    sent = []
    try:
        with Session(engine) as db:
            job = Job(
                source="topjobs_lk",
                title="Software Engineer",
                company="Example Co",
                details={"application_email": "jobs@example.test"},
            )
            profile = Profile(full_name="Alex Example", email="alex@gmail.test")
            db.add_all([job, profile])
            db.flush()
            application = Application(job_id=job.id)
            db.add(application)
            db.flush()
            handler = TopJobsLKHandler(email_sender=lambda draft, sender: sent.append((draft, sender)))
            page = Page()

            paused = handler.apply(db, application, page, Path("screenshots"))
            assert paused["status"] == "paused"
            assert sent == []
            action = db.get(PendingAction, paused["pending_action_id"])
            assert action.action_type == "email_approval"
            assert "Type SEND" in action.message
            assert action.details["email_draft"]["recipient"] == "jobs@example.test"
            assert "Software Engineer" in action.details["email_draft"]["body"]

            resolve_pending_action(
                db, action, decision="answer", answer="send"
            )
            result = handler.resume(
                db, application, page, action, "send", Path("screenshots")
            )
            assert result == {"status": "submitted", "email_sent": True}
            assert len(sent) == 1
            assert application.form_state["email_sent"] is True
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_topjobs_auto_pilot_setting_is_the_only_approval_bypass():
    engine = _database()
    sent = []
    try:
        with Session(engine) as db:
            job = Job(
                source="topjobs_lk",
                title="Analyst",
                company="Example Co",
                details={"contact_email": "hiring@example.test"},
            )
            profile = Profile(full_name="Alex Example", email="alex@gmail.test")
            db.add_all([job, profile, Setting(key="auto_pilot", value=True)])
            db.flush()
            application = Application(job_id=job.id)
            db.add(application)
            db.flush()
            handler = TopJobsLKHandler(email_sender=lambda draft, sender: sent.append(draft))

            result = handler.apply(db, application, Page(), Path("screenshots"))
            assert result == {"status": "submitted", "email_sent": True}
            assert len(sent) == 1
            assert application.form_state["status"] == "submitted"
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_expired_topjobs_email_approval_cannot_send_or_resume():
    engine = _database()
    sent = []
    try:
        with Session(engine) as db:
            job = Job(
                source="topjobs_lk",
                title="Analyst",
                company="Example Co",
                details={"contact_email": "hiring@example.test"},
            )
            profile = Profile(full_name="Alex Example", email="alex@gmail.test")
            db.add_all([job, profile])
            db.flush()
            application = Application(job_id=job.id)
            db.add(application)
            db.flush()
            handler = TopJobsLKHandler(email_sender=lambda draft, sender: sent.append(draft))
            paused = handler.apply(db, application, Page(), Path("screenshots"))
            action = db.get(PendingAction, paused["pending_action_id"])
            action.status = "timed_out"
            action.details = {**action.details, "response": {"decision": "timeout"}}

            result = handler.resume(
                db, application, Page(), action, "", Path("screenshots")
            )
            assert result == {"status": "stopped"}
            assert application.status == "stopped"
            assert sent == []
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_job_handler_uses_ats_hostname_when_job_source_is_generic():
    job = Job(source="generic", job_url="https://boards.greenhouse.io/example/jobs/42")
    assert handler_for_job(job) is HANDLERS["greenhouse"]


def test_search_verification_creates_pending_action_and_pauses_run():
    engine = _database()
    try:
        with Session(engine) as db:
            run = SearchRun(platforms=["linkedin"], settings={})
            db.add(run)
            db.commit()
            run_id = run.id

        class Searcher:
            def build_search_url(self, config):
                return "https://www.linkedin.com/jobs/search/"

        class Browser:
            def run_search(self, *args, **kwargs):
                raise SearchVerificationRequiredError("linkedin")

        orchestrator = SearchOrchestrator(
            lambda: Session(engine),
            Browser(),
            {"linkedin": Searcher()},
        )
        orchestrator.run(run_id)

        with Session(engine) as db:
            run = db.get(SearchRun, run_id)
            action = db.query(PendingAction).one()
            assert run.status == "paused"
            assert run.control == "pause"
            assert action.action_type == "verification_required"
            assert action.details == {"platform": "linkedin", "search_run_id": run_id}
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
