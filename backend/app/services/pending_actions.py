from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.app.models import Application, ApplicationAnswer, Job, PendingAction, Setting

DEFAULT_TIMEOUT_SECONDS = 300
TIMEOUT_SETTING_KEY = "pending_action_timeout_seconds"
_DECISION_STATUS = {
    "answer": "answered",
    "save": "saved",
    "skip": "skipped",
    "stop": "stopped",
}


def configured_timeout(db: Session) -> int:
    setting = db.scalar(select(Setting).where(Setting.key == TIMEOUT_SETTING_KEY))
    value = setting.value if setting is not None else DEFAULT_TIMEOUT_SECONDS
    if isinstance(value, bool) or not isinstance(value, int):
        return DEFAULT_TIMEOUT_SECONDS
    return min(max(value, 0), 86400)


def create_pending_action(
    db: Session,
    *,
    action_type: str = "human_review",
    title: str = "Action needed",
    message: str = "",
    details: dict[str, Any] | None = None,
    job_id: int | None = None,
    application_id: int | None = None,
    screenshot: str | None = None,
    ai_suggestion: str | None = None,
    timeout_seconds: int | None = None,
) -> PendingAction:
    extra = dict(details or {})
    application = db.get(Application, application_id) if application_id is not None else None
    if application_id is not None and application is None:
        raise ValueError("Application not found")
    if job_id is None and application is not None:
        job_id = application.job_id
    job = db.get(Job, job_id) if job_id is not None else None
    if job_id is not None and job is None:
        raise ValueError("Job not found")

    timeout = configured_timeout(db) if timeout_seconds is None else timeout_seconds
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=timeout) if timeout else None
    if job is not None and job.status != "needs_attention":
        extra["_previous_job_status"] = job.status
        job.status = "needs_attention"
    elif job is not None:
        existing = db.scalar(
            select(PendingAction)
            .where(
                PendingAction.job_id == job.id,
                PendingAction.status == "pending",
            )
            .order_by(PendingAction.id)
            .limit(1)
        )
        if existing is not None and "_previous_job_status" in (existing.details or {}):
            extra["_previous_job_status"] = existing.details["_previous_job_status"]

    action = PendingAction(
        job_id=job_id,
        application_id=application_id,
        action_type=action_type,
        title=title,
        message=message,
        details=extra,
        screenshot=screenshot,
        ai_suggestion=ai_suggestion,
        timeout_seconds=timeout,
        expires_at=expires_at,
        status="pending",
    )
    db.add(action)
    db.flush()
    return action


def resolve_pending_action(
    db: Session,
    action: PendingAction,
    *,
    decision: str,
    answer: str = "",
) -> PendingAction:
    if action.status != "pending":
        return action
    action.status = _DECISION_STATUS[decision]
    action.resolved_at = datetime.now(timezone.utc)
    saved_answer = answer if decision in {"answer", "save"} else ""
    action.details = {
        **(action.details or {}),
        "response": {"decision": decision, "answer": saved_answer},
    }
    if saved_answer.strip() and action.application_id is not None:
        question = action.details.get("question") or action.title
        db.add(
            ApplicationAnswer(
                application_id=action.application_id,
                question=str(question),
                answer=saved_answer,
                source="pending_action",
            )
        )
    db.flush()
    release_job_if_unblocked(db, action, decision=decision)
    return action


def release_job_if_unblocked(
    db: Session, action: PendingAction, *, decision: str = "answer"
) -> None:
    job_id = action.job_id
    if job_id is None and action.application_id is not None:
        application = db.get(Application, action.application_id)
        job_id = application.job_id if application is not None else None
    if job_id is not None:
        job = db.get(Job, job_id)
        if decision == "stop":
            if job is not None:
                job.status = "stopped"
            siblings = list(
                db.scalars(
                    select(PendingAction).where(
                        PendingAction.status == "pending",
                        PendingAction.id != action.id,
                        or_(
                            PendingAction.job_id == job_id,
                            PendingAction.application_id.in_(
                                select(Application.id).where(Application.job_id == job_id)
                            ),
                        ),
                    )
                )
            )
            now = datetime.now(timezone.utc)
            for sibling in siblings:
                sibling.status = "stopped"
                sibling.resolved_at = now
                sibling.details = {
                    **(sibling.details or {}),
                    "response": {"decision": "stop", "answer": ""},
                }
            return
        remaining = db.scalar(
            select(PendingAction.id)
            .where(
                PendingAction.status == "pending",
                or_(
                    PendingAction.job_id == job_id,
                    PendingAction.application_id.in_(
                        select(Application.id).where(Application.job_id == job_id)
                    ),
                ),
            )
            .limit(1)
        )
        if remaining is None:
            if job is not None and job.status == "needs_attention":
                previous = action.details.get("_previous_job_status", "new")
                job.status = previous


def expire_pending_actions(db: Session) -> list[PendingAction]:
    now = datetime.now(timezone.utc)
    due = list(
        db.scalars(
            select(PendingAction).where(
                PendingAction.status == "pending",
                PendingAction.expires_at.is_not(None),
                PendingAction.expires_at <= now,
            )
        )
    )
    for action in due:
        action.status = "timed_out"
        action.resolved_at = now
        action.details = {**(action.details or {}), "response": {"decision": "timeout"}}
    if due:
        db.flush()
    for action in due:
        release_job_if_unblocked(db, action, decision="stop")
    if due:
        db.flush()
    return due
