import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.db.base import Base
from backend.app.db.session import make_engine
from backend.app.models import (
    Application,
    ApplicationAnswer,
    Job,
    PendingAction,
    Profile,
    QABank,
    Resume,
    RunLog,
    SearchConfig,
    SearchRun,
    Setting,
    TailoredResume,
)
from backend.app.platforms.searchers import JobCandidate
from backend.app.services.resume import validate_no_fabrication
from backend.app.services.search_scoring import JobScorer
from backend.app.schemas.resume import StructuredResume
from backend.app.services.form_engine import match_answer
from backend.app.platforms.handlers import TopJobsLKHandler
from backend.app.services.pending_actions import resolve_pending_action


def candidate(**overrides):
    values = {
        "source": "generic",
        "title": "Senior Python Engineer",
        "company": "Example Inc",
        "location": "Remote",
        "job_url": "https://jobs.example.test/engineer",
        "description": "Build Python services and data platforms.",
    }
    values.update(overrides)
    return JobCandidate(**values)


def test_qa_matching_requires_a_relevant_saved_answer():
    entry = QABank(question="Why are you interested in this role?", answer="Saved response.")
    match, source = match_answer(
        "Why are you interested in this position?", None, [entry]
    )
    assert match is not None
    assert match.answer == entry.answer
    assert source is entry

    unrelated, source = match_answer(
        "What is your favorite color?",
        None,
        [entry],
        ai_provider=type(
            "Provider",
            (),
            {"generate_json": lambda self, *_args, **_kwargs: {"qa_id": 999, "confidence": 1}},
        )(),
    )
    assert unrelated is None
    assert source is None


def test_job_scoring_hard_rejects_excluded_terms_and_location_mismatch():
    scorer = JobScorer()
    config = {
        "job_titles": ["Python Engineer"],
        "keywords": ["Python", "services"],
        "locations": ["London"],
        "filters": {"exclude_keywords": ["intern"]},
    }
    excluded = scorer.score(candidate(description="Python engineering intern"), config)
    assert excluded["score"] == 0
    assert excluded["hard_rejected"] is True
    assert any("Excluded terms" in reason for reason in excluded["reasons"])

    mismatched = scorer.score(
        candidate(location="New York", description="Python services engineering"),
        config,
    )
    assert mismatched["score"] == 0
    assert mismatched["hard_rejected"] is True
    assert any("Location does not match" in reason for reason in mismatched["reasons"])


def test_ai_score_is_clamped_and_blended_with_deterministic_score():
    class Provider:
        def generate_json(self, *_args, **_kwargs):
            return {"score": 140, "reason": "Strong match"}

    result = JobScorer(Provider()).score(
        candidate(),
        {"job_titles": ["Python Engineer"], "keywords": ["Python"], "locations": ["Remote"]},
        {"headline": "Python engineer", "summary": "Build services"},
    )
    assert result["ai_score"] == 100
    assert result["score"] == round(result["hard_score"] * 0.6 + 100 * 0.4)
    assert "AI: Strong match" in result["reasons"]


def test_no_fabrication_rejects_new_skills_and_unsupported_experience_facts():
    base = StructuredResume(
        experience=[
            {
                "title": "Engineer",
                "company": "Northwind",
                "start_date": "2020",
                "end_date": "2023",
                "bullets": ["Built Python APIs"],
            }
        ],
        skills=["Python"],
    )
    fabricated = base.model_dump()
    fabricated["experience"][0]["company"] = "Contoso"
    fabricated["experience"][0]["end_date"] = "2025"
    fabricated["skills"].append("Kubernetes")

    result = validate_no_fabrication(fabricated, base)
    assert result.valid is False
    assert any("factual details" in issue for issue in result.issues)
    assert any("Skill not present" in issue for issue in result.issues)


def test_db_model_defaults_indexes_and_foreign_key_behaviors():
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            profile = Profile(full_name="Alex Example")
            qa = QABank(question="Why this role?")
            resume = Resume(original_filename="resume.pdf", profile_id=None)
            job = Job(title="Engineer")
            db.add_all([profile, qa, resume, job])
            db.flush()

            application = Application(job_id=job.id)
            db.add(application)
            db.flush()
            answer = ApplicationAnswer(
                application_id=application.id, question="Question", answer="Answer"
            )
            action = PendingAction(job_id=job.id, application_id=application.id)
            search = SearchConfig(name="Default")
            run = SearchRun(platforms=["generic"], settings={"config": {}})
            log = RunLog(message="Started")
            setting = Setting(key="theme", value="dark")
            tailored = TailoredResume(job_id=job.id, resume_id=resume.id)
            db.add_all([answer, action, search, run, log, setting, tailored])
            db.commit()

            assert qa.answer == "" and qa.tags == [] and qa.metadata_json == {}
            assert resume.parsed_data == {} and resume.is_primary is False
            assert application.form_state == {} and application.form_snapshots == []
            assert action.status == "pending" and action.details == {}
            assert db.scalar(select(ApplicationAnswer)).answer == "Answer"
            assert search.enabled is False and search.keywords == []
            assert run.status == "queued" and run.control == "run"
            assert log.level == "info" and log.details == {}
            assert setting.value == "dark"
            assert tailored.status == "pending_review" and tailored.diff_data == []

            db.delete(job)
            db.flush()
            db.expire(application)
            db.expire(action)
            assert db.get(Application, application.id).job_id is None
            assert db.get(PendingAction, action.id).job_id is None

            db.delete(application)
            db.flush()
            assert db.scalar(
                select(ApplicationAnswer.id).where(ApplicationAnswer.id == answer.id)
            ) is None

            db.add_all(
                [
                    Job(source="board", external_id="external-1"),
                    Job(source="board", external_id="external-1"),
                ]
            )
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()
            db.add_all([Job(dedupe_key="same-job"), Job(dedupe_key="same-job")])
            with pytest.raises(IntegrityError):
                db.flush()
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_email_pending_action_requires_exact_send_approval(tmp_path):
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    sent = []
    try:
        with Session(engine) as db:
            job = Job(
                source="topjobs_lk",
                title="Engineer",
                company="Example Co",
                details={"application_email": "jobs@example.test"},
            )
            application = Application()
            db.add(job)
            db.flush()
            application.job_id = job.id
            db.add(application)
            db.flush()
            handler = TopJobsLKHandler(email_sender=lambda draft, profile: sent.append(draft))
            paused = handler.apply(db, application, object(), tmp_path)
            action = db.get(PendingAction, paused["pending_action_id"])

            resolve_pending_action(db, action, decision="answer", answer="yes")
            result = handler.resume(
                db, application, object(), action, "yes", tmp_path
            )

            assert result == {"status": "draft_saved", "email_sent": False}
            assert sent == []
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
