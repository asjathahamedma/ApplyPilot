from __future__ import annotations

import base64
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Application, Job, PendingAction, Profile, Resume, Setting
from backend.app.platforms.searchers import GenericBoardSearcher, SEARCHERS
from backend.app.services.form_engine import apply_human_answer, run_form_step
from backend.app.services.login_check import _visible
from backend.app.services.pending_actions import create_pending_action
from backend.app.services.secret_store import read_secret

_CAPTCHA_SELECTORS = (
    "iframe[src*='captcha']",
    "iframe[title*='captcha' i]",
    "[id*='captcha' i]",
    "[class*='captcha' i]",
    "[data-sitekey]",
    "[data-testid*='challenge' i]",
    "[class*='verification' i]",
)
_LOGIN_URL_MARKERS = ("/login", "/signin", "/sign-in", "authwall", "/session/new")


class VerificationRequiredError(RuntimeError):
    pass


class ApplicationHandler:
    platform: str
    selectors_module: str

    def __init__(self, email_sender: Callable[..., None] | None = None) -> None:
        from importlib import import_module

        self.selectors = import_module(self.selectors_module).SELECTORS
        self.email_sender = email_sender or send_gmail_message

    def login_check(self, page: Any) -> str:
        """Classify a site session without attempting credentials or verification."""
        if _visible_any(page, (*_CAPTCHA_SELECTORS, *self._selector_list("verification"))):
            return "verification_required"
        if _visible_any(page, self._selector_list("authenticated")):
            return "connected"
        current_url = str(getattr(page, "url", "")).lower()
        if _visible_any(page, self._selector_list("login")) or any(
            marker in current_url for marker in _LOGIN_URL_MARKERS
        ):
            return "login_required"
        return "unknown"

    def search(
        self,
        context: Any,
        config: dict[str, Any],
        may_continue: Callable[[], bool],
        page_limit: int = 1000,
    ) -> list[Any]:
        searcher = SEARCHERS.get(self.platform)
        if searcher is None:
            searcher = GenericBoardSearcher()
            searcher.selectors = self.selectors
            searcher.platform = "generic"
            candidates = searcher.search(context, config, may_continue, page_limit)
            return [
                type(candidate)(
                    source=self.platform,
                    title=candidate.title,
                    company=candidate.company,
                    location=candidate.location,
                    job_url=candidate.job_url,
                    description=candidate.description,
                    external_id=candidate.external_id,
                )
                for candidate in candidates
            ]
        return searcher.search(context, config, may_continue, page_limit=page_limit)

    def fetch_details(self, page: Any, url: str) -> dict[str, str]:
        page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        status = self.login_check(page)
        if status in {"login_required", "verification_required"}:
            raise VerificationRequiredError(
                f"Complete {self.platform} sign-in or verification manually before continuing."
            )
        return {
            "title": self._first_text(page, "detail_title", "h1"),
            "company": self._first_text(page, "detail_company"),
            "location": self._first_text(page, "detail_location"),
            "description": self._first_text(page, "description"),
            "application_email": self._application_email(page),
            "url": str(getattr(page, "url", url)),
        }

    def apply(
        self,
        db: Session,
        application: Application,
        page: Any,
        screenshot_dir: Path,
        ai_provider: Any = None,
    ) -> dict[str, Any]:
        """Prepare and safely complete a platform application."""
        status = self.login_check(page)
        if status in {"login_required", "verification_required"}:
            return _pause_for_manual_action(
                db,
                application,
                page,
                platform=self.platform,
                action_type=status,
                title=(
                    f"Complete verification for {self.platform}"
                    if status == "verification_required"
                    else f"Sign in to {self.platform}"
                ),
                message=(
                    "Complete the verification manually in the browser. ApplyPilot will not "
                    "solve CAPTCHAs or verification challenges."
                    if status == "verification_required"
                    else "Sign in manually in the browser, then resume this application."
                ),
            )
        self._open_application_form(page)
        status = self.login_check(page)
        if status in {"login_required", "verification_required"}:
            return _pause_for_manual_action(
                db,
                application,
                page,
                platform=self.platform,
                action_type=status,
                title=f"Complete {self.platform} sign-in or verification",
                message=(
                    "A verification challenge appeared. Complete it manually in the browser; "
                    "ApplyPilot will not attempt to solve it."
                    if status == "verification_required"
                    else "Sign in manually in the browser before resuming."
                ),
            )
        return run_form_step(db, application, page, screenshot_dir, ai_provider)

    def resume(
        self,
        db: Session,
        application: Application,
        page: Any,
        action: PendingAction,
        answer: str,
        screenshot_dir: Path,
        ai_provider: Any = None,
    ) -> dict[str, Any]:
        status = self.login_check(page)
        if status in {"login_required", "verification_required"}:
            return _pause_for_manual_action(
                db,
                application,
                page,
                platform=self.platform,
                action_type=status,
                title=f"Complete {self.platform} sign-in or verification",
                message=(
                    "Complete the site's challenge manually in the browser before resuming."
                    if status == "verification_required"
                    else "Sign in manually in the browser before resuming."
                ),
            )
        result = apply_human_answer(
            db, application, page, action, answer, screenshot_dir, ai_provider
        )
        if result.get("status") == "submitted":
            return result
        return run_form_step(db, application, page, screenshot_dir, ai_provider)

    def _open_application_form(self, page: Any) -> None:
        selectors = self._selector_list("apply_button")
        if not _visible_any(page, selectors):
            return
        for selector in selectors:
            try:
                locator = page.locator(selector).first
                if locator.count() and locator.is_visible() and locator.is_enabled():
                    href = locator.get_attribute("href") or ""
                    if href and not href.startswith(("mailto:", "javascript:")):
                        page.goto(urljoin(str(getattr(page, "url", "")), href),
                                  wait_until="domcontentloaded", timeout=30_000)
                    else:
                        locator.click(timeout=4_000)
                    try:
                        page.wait_for_load_state("domcontentloaded", timeout=5_000)
                    except Exception:
                        pass
                    return
            except Exception:
                continue

    def _selector_list(self, key: str) -> tuple[str, ...]:
        value = self.selectors.get(key, "")
        if isinstance(value, (tuple, list)):
            return tuple(str(item) for item in value if item)
        return tuple(item.strip() for item in str(value).split(",") if item.strip())

    def _first_text(self, page: Any, key: str, fallback: str = "") -> str:
        for selector in self._selector_list(key) or (fallback,):
            try:
                locator = page.locator(selector).first
                if locator.count() and locator.is_visible():
                    return " ".join(locator.inner_text(timeout=2_000).split())
            except Exception:
                continue
        return ""

    def _application_email(self, page: Any) -> str:
        for selector in self._selector_list("application_email"):
            try:
                locator = page.locator(selector).first
                if not locator.count():
                    continue
                href = locator.get_attribute("href") or ""
                text = locator.inner_text(timeout=1_000) or ""
                value = href.removeprefix("mailto:").split("?")[0] if href.startswith("mailto:") else text
                _, address = parseaddr(value.strip())
                if _valid_email(address):
                    return address
            except Exception:
                continue
        return ""


class LinkedInHandler(ApplicationHandler):
    platform = "linkedin"
    selectors_module = "backend.app.platforms.linkedin.selectors"


class IndeedHandler(ApplicationHandler):
    platform = "indeed"
    selectors_module = "backend.app.platforms.indeed.selectors"


class GlassdoorHandler(ApplicationHandler):
    platform = "glassdoor"
    selectors_module = "backend.app.platforms.glassdoor.selectors"


class ReedHandler(ApplicationHandler):
    platform = "reed"
    selectors_module = "backend.app.platforms.reed.selectors"


class TopJobsLKHandler(ApplicationHandler):
    platform = "topjobs_lk"
    selectors_module = "backend.app.platforms.topjobs_lk.selectors"

    def apply(
        self,
        db: Session,
        application: Application,
        page: Any,
        screenshot_dir: Path,
        ai_provider: Any = None,
    ) -> dict[str, Any]:
        status = self.login_check(page)
        if status in {"login_required", "verification_required"}:
            return super().apply(db, application, page, screenshot_dir, ai_provider)
        job = db.get(Job, application.job_id) if application.job_id else None
        details = dict(job.details or {}) if job is not None else {}
        recipient = details.get("application_email") or details.get("contact_email")
        if not recipient:
            recipient = self._application_email(page)
        _, recipient = parseaddr(str(recipient or ""))
        if job is None or not _valid_email(recipient):
            return super().apply(db, application, page, screenshot_dir, ai_provider)

        profile = db.scalar(select(Profile).order_by(Profile.id).limit(1))
        resume = db.scalar(
            select(Resume)
            .where(Resume.is_primary.is_(True))
            .order_by(Resume.id.desc())
            .limit(1)
        )
        resume_path = resume.file_path if resume and Path(resume.file_path).is_file() else ""
        subject, body = build_application_email(job, profile, resume_available=bool(resume_path))
        draft = {
            "platform": self.platform,
            "recipient": recipient,
            "subject": subject,
            "body": body,
            "resume_path": resume_path,
            "resume_filename": resume.original_filename if resume else "",
        }
        setting = db.scalar(select(Setting).where(Setting.key == "auto_pilot"))
        auto_pilot = setting is not None and setting.value is True
        application.form_state = {
            **(application.form_state or {}),
            "status": "running",
            "flow": "topjobs_email",
            "email_draft": draft,
        }
        if auto_pilot:
            self.email_sender(draft, profile)
            application.status = "applied"
            application.applied_at = datetime.now(timezone.utc)
            application.form_state = {
                **application.form_state,
                "status": "submitted",
                "email_sent": True,
            }
            return {"status": "submitted", "email_sent": True}

        action = create_pending_action(
            db,
            application_id=application.id,
            action_type="email_approval",
            title="Review TopJobs.lk application email",
            message=(
                f"Review the application email to {recipient}. Type SEND to approve delivery. "
                "The message and any primary resume attachment will not be sent before approval."
            ),
            details={"platform": self.platform, "email_draft": draft},
            ai_suggestion=body,
        )
        application.form_state = {
            **application.form_state,
            "status": "paused",
            "pending_action_id": action.id,
        }
        return {"status": "paused", "pending_action_id": action.id, "message": action.message}

    def resume(
        self,
        db: Session,
        application: Application,
        page: Any,
        action: PendingAction,
        answer: str,
        screenshot_dir: Path,
        ai_provider: Any = None,
    ) -> dict[str, Any]:
        if action.action_type != "email_approval":
            return super().resume(
                db, application, page, action, answer, screenshot_dir, ai_provider
            )
        response = (action.details or {}).get("response", {})
        decision = response.get("decision")
        approved = decision == "answer" and str(response.get("answer", "")).strip().casefold() in {
            "send",
            "approve",
            "yes",
            "send email",
        }
        if decision in {"stop", "timeout"} or action.status == "timed_out":
            application.status = "stopped"
            application.form_state = {**(application.form_state or {}), "status": "stopped"}
            return {"status": "stopped"}
        if not approved:
            application.status = "saved"
            application.form_state = {
                **(application.form_state or {}),
                "status": "draft_saved",
                "pending_action_id": None,
            }
            return {"status": "draft_saved", "email_sent": False}
        draft = (action.details or {}).get("email_draft") or (application.form_state or {}).get(
            "email_draft"
        )
        if not isinstance(draft, dict) or not _valid_email(str(draft.get("recipient", ""))):
            raise ValueError("The approved application email draft is invalid.")
        profile = db.scalar(select(Profile).order_by(Profile.id).limit(1))
        self.email_sender(draft, profile)
        application.status = "applied"
        application.applied_at = datetime.now(timezone.utc)
        application.form_state = {
            **(application.form_state or {}),
            "status": "submitted",
            "email_sent": True,
            "pending_action_id": None,
        }
        return {"status": "submitted", "email_sent": True}


class GreenhouseHandler(ApplicationHandler):
    platform = "greenhouse"
    selectors_module = "backend.app.platforms.greenhouse.selectors"


class LeverHandler(ApplicationHandler):
    platform = "lever"
    selectors_module = "backend.app.platforms.lever.selectors"


class WorkdayHandler(ApplicationHandler):
    platform = "workday"
    selectors_module = "backend.app.platforms.workday.selectors"


class AshbyHandler(ApplicationHandler):
    platform = "ashby"
    selectors_module = "backend.app.platforms.ashby.selectors"


class SmartRecruitersHandler(ApplicationHandler):
    platform = "smartrecruiters"
    selectors_module = "backend.app.platforms.smartrecruiters.selectors"


class GenericHandler(ApplicationHandler):
    platform = "generic"
    selectors_module = "backend.app.platforms.generic.selectors"


_HOST_HANDLERS = {
    "greenhouse.io": "greenhouse",
    "lever.co": "lever",
    "myworkdayjobs.com": "workday",
    "ashbyhq.com": "ashby",
    "smartrecruiters.com": "smartrecruiters",
}


def handler_for_job(job: Job | None, handlers: dict[str, ApplicationHandler] | None = None) -> ApplicationHandler:
    available = handlers or HANDLERS
    if job is None:
        return available["generic"]
    platform = str((job.details or {}).get("platform") or job.source or "").casefold()
    if platform not in {"generic", "manual"} and platform in available:
        return available[platform]
    hostname = urlsplit(job.job_url or "").hostname or ""
    for domain, handler_name in _HOST_HANDLERS.items():
        if hostname == domain or hostname.endswith("." + domain):
            return available[handler_name]
    if platform in available:
        return available[platform]
    return available["generic"]


def build_application_email(
    job: Job, profile: Profile | None, *, resume_available: bool = True
) -> tuple[str, str]:
    title = (job.title or "the advertised position").strip()
    company = (job.company or "your organization").strip()
    name = (profile.full_name or "Applicant").strip() if profile else "Applicant"
    subject = f"Application for {title} at {company}"
    lines = [
        f"Dear {company} Hiring Team,",
        "",
        f"I would like to apply for the {title} position.",
        "",
        (
            "Please find my resume attached. I would welcome the opportunity to discuss my application."
            if resume_available
            else "I would welcome the opportunity to discuss my application."
        ),
        "",
        "Kind regards,",
        name,
    ]
    if profile and profile.email:
        lines.append(profile.email.strip())
    if profile and profile.phone:
        lines.append(profile.phone.strip())
    return subject, "\n".join(lines)


def send_gmail_message(draft: dict[str, Any], profile: Profile | None = None) -> None:
    password = read_secret("gmail_app_password")
    sender = (profile.email if profile else "") or ""
    if not password or not _valid_email(sender):
        raise RuntimeError("Configure a profile email and Gmail app password before sending.")
    recipient = str(draft.get("recipient", ""))
    if not _valid_email(recipient):
        raise ValueError("Application recipient is not a valid email address.")
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = str(draft.get("subject") or "Job application")
    message.set_content(str(draft.get("body") or ""))
    resume_path = str(draft.get("resume_path") or "")
    if resume_path and Path(resume_path).is_file():
        path = Path(resume_path)
        message.add_attachment(
            path.read_bytes(),
            maintype="application",
            subtype="octet-stream",
            filename=str(draft.get("resume_filename") or path.name),
        )
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.ehlo()
        smtp.login(sender, password)
        smtp.send_message(message)


def _pause_for_manual_action(
    db: Session,
    application: Application,
    page: Any,
    *,
    platform: str,
    action_type: str,
    title: str,
    message: str,
) -> dict[str, Any]:
    screenshot = None
    try:
        image = page.screenshot(full_page=True)
        if image:
            screenshot = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
    except Exception:
        pass
    action = create_pending_action(
        db,
        application_id=application.id,
        action_type=action_type,
        title=title,
        message=message,
        details={"platform": platform, "url": str(getattr(page, "url", ""))},
        screenshot=screenshot,
    )
    application.form_state = {
        **(application.form_state or {}),
        "status": "paused",
        "pending_action_id": action.id,
    }
    return {"status": "paused", "pending_action_id": action.id, "message": message}


def _valid_email(value: str) -> bool:
    _, address = parseaddr(value)
    if address != value or len(address) > 320:
        return False
    local, separator, domain = address.rpartition("@")
    return bool(separator and local and "." in domain and not domain.startswith(".") and not domain.endswith("."))


def _visible_any(page: Any, selectors: tuple[str, ...]) -> bool:
    if not selectors:
        return False
    evaluate = getattr(page, "evaluate", None)
    if callable(evaluate):
        try:
            return bool(
                evaluate(
                    """selectors => selectors.some(selector => {
                      try {
                        return [...document.querySelectorAll(selector)].some(el =>
                          el.offsetWidth || el.offsetHeight || el.getClientRects().length);
                      } catch (_) { return false; }
                    })""",
                    list(selectors),
                )
            )
        except TypeError:
            return False
        except Exception:
            return False
    return _visible(page, selectors)


HANDLERS: dict[str, ApplicationHandler] = {
    handler.platform: handler()
    for handler in (
        LinkedInHandler,
        IndeedHandler,
        GlassdoorHandler,
        ReedHandler,
        TopJobsLKHandler,
        GreenhouseHandler,
        LeverHandler,
        WorkdayHandler,
        AshbyHandler,
        SmartRecruitersHandler,
        GenericHandler,
    )
}
