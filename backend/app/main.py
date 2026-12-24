import asyncio
import base64
import csv
import io
import mimetypes
import secrets
import threading
import uuid
import shutil
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Any

import httpx
from fastapi import (
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.staticfiles import StaticFiles

from backend.app.platforms.searchers import SEARCHERS
from backend.app.platforms.handlers import HANDLERS, handler_for_job
from backend.app.services.search_orchestrator import SearchOrchestrator
from backend.app.services.search_scoring import JobScorer
from backend.app.db.base import Base
from backend.app.db.session import engine as default_engine, get_db
from backend.app.config import settings
from backend.app.version import APP_VERSION
from backend.app.models import (
    Application,
    ApplicationAnswer,
    Job,
    PendingAction,
    Profile,
    QABank,
    Resume,
    SearchConfig,
    SearchRun,
    Setting,
    RunLog,
    TailoredResume,
)
from backend.app.services.pending_actions import (
    create_pending_action,
    expire_pending_actions,
    release_job_if_unblocked,
    resolve_pending_action,
)
from backend.app.services.secret_store import read_secret, remove_secret, save_secret
from backend.app.services.ai_provider import AIProviderChain, GeminiProvider, GroqProvider
from backend.app.services.resume import extract_resume_text, validate_no_fabrication
from backend.app.services.resume_ai import ResumeAIConverter
from backend.app.services.pdf_renderer import render_resume_pdf
from backend.app.services.cover_letter import create_cover_letter_placeholder
from backend.app.services.tailoring import generate_cover_letter, tailor_resume
from backend.app.services.login_check import (
    ACCOUNT_PLATFORMS,
    create_login_required_action,
    get_platform,
)
from backend.app.schemas.api import (
    ApplicationCreate,
    ApplicationUpdate,
    ApplicationRead,
    ManualApplicationCreate,
    HealthRead,
    JobRead,
    PendingActionCreate,
    PendingActionRead,
    PendingActionResolve,
    PendingActionUpdate,
    ProfilePayload,
    ProfileRead,
    QABankPayload,
    QABankRead,
    ResumeRead,
    ResumeContentUpdate,
    ResumeUpdate,
    SearchConfigPayload,
    SearchConfigRead,
    SecretPayload,
    SecretStatus,
    SecretTestResult,
    AccountLoginResult,
    AccountRead,
    SettingRead,
    SettingUpdate,
    StatusRead,
    SearchRunCreate,
    SearchRunRead,
    DashboardRead,
)
from backend.app.schemas.resume import (
    CoverLetterDraft,
    CoverLetterRequest,
    ResumeParseResponse,
    ResumeReviewRequest,
    ResumeReviewResponse,
    StructuredResume,
    TailorRequest,
    TailoredResumeDecision,
    TailoredResumeRead,
    TailoringModeUpdate,
)

_SECRET_NAMES = {"openai", "anthropic", "google", "groq", "gemini", "gmail_app_password"}
_API_PROVIDERS = {"openai", "anthropic", "google", "groq", "gemini"}
_RESUME_EXTENSIONS = {".pdf", ".doc", ".docx", ".rtf"}
_MAX_RESUME_SIZE = 20 * 1024 * 1024
_DEFAULT_QA = [
    ("Why are you interested in this role?", "I’m excited to bring my experience to a team where I can make a meaningful impact and continue growing.", "motivation"),
    ("What are your greatest strengths?", "I combine thoughtful problem-solving with clear communication and reliable follow-through.", "strengths"),
    ("What are your salary expectations?", "I’m open to discussing a fair, market-aligned range based on the role and overall compensation.", "compensation"),
    ("When could you start?", "I can discuss a start date that works for the team and my current commitments.", "availability"),
    ("Will you require visa sponsorship?", "Please update this answer to reflect your current work authorization.", "eligibility"),
]


def _check_api_token(
    request: Request,
    token_header: Annotated[str | None, Header(alias="X-ApplyPilot-Token")] = None,
) -> None:
    expected = request.app.state.api_token
    if expected and (
        token_header is None or not secrets.compare_digest(token_header, expected)
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API token")


def create_app(
    api_token: str | None = None,
    db_engine: Engine | None = None,
    storage_dir: Path | None = None,
    frontend_dist: Path | None = None,
    browser_profile: Any | None = None,
    searchers: dict[str, Any] | None = None,
    search_scorer: JobScorer | None = None,
    application_handlers: dict[str, Any] | None = None,
    tailoring_provider_factory: Any | None = None,
) -> FastAPI:
    app_engine = db_engine or default_engine
    data_dir = (storage_dir or settings.app_data_dir).resolve()
    search_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="applypilot-search")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        Base.metadata.create_all(bind=app_engine)
        (data_dir / "resumes").mkdir(parents=True, exist_ok=True)
        try:
            yield
        finally:
            app.state.search_shutdown.set()
            try:
                with Session(app_engine, autoflush=False, expire_on_commit=False) as db:
                    active_runs = list(
                        db.scalars(
                            select(SearchRun).where(
                                SearchRun.status.in_(("queued", "running", "paused"))
                            )
                        )
                    )
                    now = datetime.now(timezone.utc)
                    for run in active_runs:
                        run.control = "stop"
                        if run.status == "queued":
                            run.status = "stopped"
                            run.finished_at = now
                    db.commit()
            except Exception:
                pass
            search_executor.shutdown(wait=True, cancel_futures=False)
            profile = _app.state.browser_profile
            if profile is not None:
                profile.close()

    app = FastAPI(
        title="ApplyPilot API",
        version=APP_VERSION,
        description="Local API for the ApplyPilot desktop application.",
        lifespan=lifespan,
    )
    app.state.api_token = api_token
    app.state.database_engine = app_engine
    app.state.data_dir = data_dir
    app.state.browser_profile = browser_profile
    app.state.browser_profile_lock = threading.Lock()
    app.state.search_executor = search_executor
    app.state.search_shutdown = threading.Event()
    app.state.searchers = searchers or SEARCHERS
    app.state.application_handlers = application_handlers or HANDLERS
    app.state.search_scorer = search_scorer
    app.state.pending_action_sockets = set()
    app.state.tailoring_provider_factory = tailoring_provider_factory

    def session_override():
        yield from _session_for_engine(app_engine)

    app.dependency_overrides[get_db] = session_override
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "null"],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-ApplyPilot-Token"],
    )

    async def broadcast_pending_action(event: str, action: PendingAction | None = None) -> None:
        payload: dict[str, object] = {"event": event}
        if action is not None:
            payload["pending_action"] = PendingActionRead.model_validate(action).model_dump(
                mode="json"
            )
        sockets = tuple(app.state.pending_action_sockets)
        if sockets:
            results = await asyncio.gather(
                *(socket.send_json(payload) for socket in sockets),
                return_exceptions=True,
            )
            for socket, result in zip(sockets, results):
                if isinstance(result, Exception):
                    app.state.pending_action_sockets.discard(socket)

    @app.websocket("/ws/pending-actions")
    async def pending_action_events(
        websocket: WebSocket,
        token: Annotated[str | None, Query()] = None,
    ) -> None:
        expected = websocket.app.state.api_token
        if expected and (token is None or not secrets.compare_digest(token, expected)):
            await websocket.close(code=4401)
            return
        await websocket.accept()
        websocket.app.state.pending_action_sockets.add(websocket)
        try:
            while True:
                message = await websocket.receive_text()
                if message == "ping":
                    await websocket.send_text("pong")
        except WebSocketDisconnect:
            pass
        finally:
            websocket.app.state.pending_action_sockets.discard(websocket)

    @app.get("/health", response_model=HealthRead)
    def health() -> HealthRead:
        return HealthRead(status="ok", version=app.version)

    @app.get("/status", response_model=StatusRead, dependencies=[Depends(_check_api_token)])
    def read_status(db: Annotated[Session, Depends(get_db)]) -> StatusRead:
        try:
            jobs = db.scalar(select(func.count()).select_from(Job)) or 0
            applications = db.scalar(select(func.count()).select_from(Application)) or 0
            pending = db.scalar(
                select(func.count())
                .select_from(PendingAction)
                .where(PendingAction.status == "pending")
            ) or 0
        except Exception:
            db.rollback()
            return StatusRead(
                status="starting",
                database="unavailable",
                jobs=0,
                applications=0,
                pending_actions=0,
            )
        return StatusRead(
            status="ok",
            database="connected",
            jobs=jobs,
            applications=applications,
            pending_actions=pending,
        )

    @app.get(
        "/dashboard",
        response_model=DashboardRead,
        dependencies=[Depends(_check_api_token)],
    )
    def dashboard_summary(db: Annotated[Session, Depends(get_db)]) -> DashboardRead:
        status_rows = db.execute(
            select(Job.status, func.count()).group_by(Job.status)
        ).all()
        source_rows = db.execute(
            select(Job.source, func.count()).group_by(Job.source)
        ).all()
        active_runs = db.scalar(
            select(func.count())
            .select_from(SearchRun)
            .where(SearchRun.status.in_(("queued", "running", "paused")))
        ) or 0
        latest_runs = list(
            db.scalars(select(SearchRun).order_by(SearchRun.created_at.desc()).limit(10))
        )
        average = db.scalar(select(func.avg(Job.match_score)))
        return DashboardRead(
            total_jobs=sum(count for _, count in status_rows),
            jobs_by_status={str(name): int(count) for name, count in status_rows},
            jobs_by_source={str(name): int(count) for name, count in source_rows},
            average_match_score=round(float(average), 1) if average is not None else None,
            active_search_runs=int(active_runs),
            latest_search_runs=latest_runs,
        )

    @app.get("/logs", dependencies=[Depends(_check_api_token)])
    def list_logs(
        db: Annotated[Session, Depends(get_db)],
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
        level: Annotated[str | None, Query(max_length=30)] = None,
    ) -> list[dict[str, Any]]:
        query = select(RunLog)
        if level:
            query = query.where(RunLog.level == level)
        logs = db.scalars(query.order_by(RunLog.created_at.desc()).limit(limit))
        return [{
            "id": log.id,
            "level": log.level,
            "category": log.category,
            "message": log.message,
            "details": log.details or {},
            "created_at": log.created_at,
        } for log in logs]

    @app.get("/data/export", dependencies=[Depends(_check_api_token)])
    def export_all_data(
        request: Request,
        db: Annotated[Session, Depends(get_db)],
    ) -> dict[str, Any]:
        def rows(model: Any, serializer: Any) -> list[dict[str, Any]]:
            return [
                serializer(item)
                for item in db.scalars(select(model).order_by(model.id))
            ]

        data_root = request.app.state.data_dir.resolve()
        resume_root = (data_root / "resumes").resolve()
        def serialize_resume(item: Resume) -> dict[str, Any]:
            file_path = Path(item.file_path).resolve()
            return {
                "id": item.id,
                "title": item.title,
                "original_filename": item.original_filename,
                "mime_type": item.mime_type,
                "is_primary": item.is_primary,
                "parsed_data": item.parsed_data,
                "content_text": item.content_text,
                "created_at": item.created_at,
                "updated_at": item.updated_at,
                "file_path": (
                    file_path.relative_to(data_root).as_posix()
                    if file_path.parent == resume_root and file_path.is_file()
                    else None
                ),
            }

        resumes = rows(Resume, serialize_resume)
        workspace_files = []
        screenshot_root = (data_root / "application-screenshots").resolve()
        def serialize_form_snapshots(snapshots: list[dict[str, Any]]) -> list[dict[str, Any]]:
            result = []
            for snapshot in snapshots or []:
                item = dict(snapshot)
                raw_path = item.get("screenshot")
                if raw_path and not str(raw_path).startswith("data:image/"):
                    resolved = Path(str(raw_path)).resolve()
                    if resolved.is_relative_to(screenshot_root):
                        item["screenshot"] = resolved.relative_to(data_root).as_posix()
                result.append(item)
            return result

        for folder in ("resumes", "tailored-resumes", "application-screenshots"):
            root = (data_root / folder).resolve()
            if root.parent != data_root or not root.is_dir():
                continue
            for path in root.rglob("*"):
                resolved = path.resolve()
                if path.is_file() and resolved.is_relative_to(root):
                    workspace_files.append({
                        "path": path.relative_to(data_root).as_posix(),
                        "mime_type": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                        "file_base64": base64.b64encode(path.read_bytes()).decode("ascii"),
                    })
        return {
            "format": "applypilot-export-v1",
            "exported_at": datetime.now(timezone.utc),
            "profile": rows(Profile, lambda item: {
                "id": item.id, "full_name": item.full_name, "email": item.email,
                "phone": item.phone, "location": item.location, "headline": item.headline,
                "summary": item.summary, "linkedin_url": item.linkedin_url,
                "portfolio_url": item.portfolio_url, "years_experience": item.years_experience,
                "created_at": item.created_at, "updated_at": item.updated_at,
            }),
            "jobs": rows(Job, lambda item: {
                "id": item.id, "external_id": item.external_id, "dedupe_key": item.dedupe_key,
                "source": item.source, "title": item.title,
                "company": item.company, "location": item.location, "job_url": item.job_url,
                "description": item.description, "status": item.status,
                "match_score": item.match_score, "posted_at": item.posted_at,
                "details": item.details, "created_at": item.created_at, "updated_at": item.updated_at,
            }),
            "applications": rows(Application, lambda item: {
                "id": item.id, "job_id": item.job_id, "status": item.status,
                "applied_at": item.applied_at, "tracking_url": item.tracking_url,
                "notes": item.notes, "form_state": item.form_state,
                "form_snapshots": serialize_form_snapshots(item.form_snapshots),
                "created_at": item.created_at,
                "updated_at": item.updated_at,
            }),
            "application_answers": rows(ApplicationAnswer, lambda item: {
                "id": item.id, "application_id": item.application_id,
                "question": item.question, "answer": item.answer, "source": item.source,
                "created_at": item.created_at,
            }),
            "pending_actions": rows(PendingAction, lambda item: {
                "id": item.id, "job_id": item.job_id, "application_id": item.application_id,
                "action_type": item.action_type, "title": item.title, "message": item.message,
                "details": item.details, "screenshot": item.screenshot, "ai_suggestion": item.ai_suggestion,
                "timeout_seconds": item.timeout_seconds, "status": item.status,
                "created_at": item.created_at, "expires_at": item.expires_at,
                "resolved_at": item.resolved_at,
            }),
            "qa_bank": rows(QABank, lambda item: {
                "id": item.id, "question": item.question, "answer": item.answer,
                "category": item.category, "tags": item.tags,
                "created_at": item.created_at, "updated_at": item.updated_at,
            }),
            "resumes": resumes,
            "tailored_resumes": rows(TailoredResume, lambda item: {
                "id": item.id, "application_id": item.application_id, "job_id": item.job_id,
                "resume_id": item.resume_id, "content_data": item.content_data,
                "cover_letter": item.cover_letter, "diff_data": item.diff_data,
                "status": item.status, "validation_issues": item.validation_issues,
                "output_path": (
                    Path(item.output_path).resolve().relative_to(data_root).as_posix()
                    if item.output_path
                    and Path(item.output_path).resolve().is_relative_to(data_root)
                    else None
                ),
                "created_at": item.created_at,
            }),
            "search_configs": rows(SearchConfig, lambda item: {
                "id": item.id, "name": item.name, "enabled": item.enabled,
                "platform": item.platform, "keywords": item.keywords,
                "locations": item.locations, "job_titles": item.job_titles, "filters": item.filters,
                "created_at": item.created_at, "updated_at": item.updated_at,
            }),
            "search_runs": rows(SearchRun, lambda item: {
                "id": item.id, "search_config_id": item.search_config_id,
                "platforms": item.platforms, "status": item.status, "control": item.control,
                "settings": item.settings, "found_count": item.found_count,
                "queued_count": item.queued_count, "skipped_count": item.skipped_count,
                "duplicate_count": item.duplicate_count, "error": item.error,
                "created_at": item.created_at, "started_at": item.started_at,
                "finished_at": item.finished_at,
            }),
            "settings": rows(Setting, lambda item: {
                "key": item.key, "value": item.value, "updated_at": item.updated_at,
            }),
            "logs": rows(RunLog, lambda item: {
                "id": item.id, "level": item.level, "category": item.category,
                "message": item.message, "details": item.details, "created_at": item.created_at,
            }),
            "files": workspace_files,
        }

    @app.delete("/data", status_code=status.HTTP_204_NO_CONTENT,
                dependencies=[Depends(_check_api_token)])
    def delete_all_data(request: Request, db: Annotated[Session, Depends(get_db)]) -> Response:
        for model in (
            ApplicationAnswer, PendingAction, TailoredResume, Application, Job,
            SearchRun, SearchConfig, Resume, Profile, QABank, RunLog, Setting,
        ):
            db.execute(delete(model))
        db.commit()
        for folder in ("resumes", "tailored-resumes", "application-screenshots"):
            path = (request.app.state.data_dir / folder).resolve()
            if path.parent == request.app.state.data_dir.resolve():
                shutil.rmtree(path, ignore_errors=True)
        with request.app.state.browser_profile_lock:
            browser = request.app.state.browser_profile
            request.app.state.browser_profile = None
            if browser is not None and callable(getattr(browser, "close", None)):
                try:
                    browser.close()
                except Exception:
                    pass
        browser_path = (request.app.state.data_dir / "browser-profile").resolve()
        if browser_path.parent == request.app.state.data_dir.resolve():
            shutil.rmtree(browser_path, ignore_errors=True)
        for name in _SECRET_NAMES:
            try:
                remove_secret(name)
            except Exception:
                pass
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/updates/check", dependencies=[Depends(_check_api_token)])
    def check_for_updates() -> dict[str, Any]:
        current = app.version
        try:
            response = httpx.get(
                "https://api.github.com/repos/asjathahamedma/ApplyPilot/releases/latest",
                headers={"Accept": "application/vnd.github+json"},
                timeout=2.5,
            )
            if response.status_code == 404:
                return {"current_version": current, "latest_version": None,
                        "update_available": False, "checked": True}
            response.raise_for_status()
            release = response.json()
            latest = str(release.get("tag_name", "")).removeprefix("v")
            current_parts = tuple(int(part) for part in current.split(".") if part.isdigit())
            latest_parts = tuple(int(part) for part in latest.split(".") if part.isdigit())
            return {
                "current_version": current,
                "latest_version": latest or None,
                "update_available": bool(latest_parts and latest_parts > current_parts),
                "url": release.get("html_url"),
                "checked": True,
            }
        except Exception:
            return {"current_version": current, "latest_version": None,
                    "update_available": False, "checked": False}

    @app.get("/jobs", response_model=list[JobRead], dependencies=[Depends(_check_api_token)])
    def list_jobs(
        db: Annotated[Session, Depends(get_db)],
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
        job_status: Annotated[str | None, Query(alias="status", max_length=50)] = None,
        source: Annotated[str | None, Query(max_length=100)] = None,
    ) -> list[Job]:
        query = select(Job)
        if job_status:
            query = query.where(Job.status == job_status)
        if source:
            query = query.where(Job.source == source)
        query = query.order_by(Job.created_at.desc()).limit(limit).offset(offset)
        return list(db.scalars(query))

    @app.post(
        "/applications",
        response_model=ApplicationRead,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_check_api_token)],
    )
    def create_application(
        payload: ApplicationCreate,
        db: Annotated[Session, Depends(get_db)],
    ) -> Application:
        job = db.get(Job, payload.job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        application = Application(
            job_id=job.id,
            tracking_url=payload.tracking_url or job.job_url,
            status="saved",
            form_state={},
            form_snapshots=[],
        )
        db.add(application)
        db.commit()
        db.refresh(application)
        return application

    @app.get(
        "/applications",
        response_model=list[dict[str, Any]],
        dependencies=[Depends(_check_api_token)],
    )
    def list_applications(
        db: Annotated[Session, Depends(get_db)],
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> list[dict[str, Any]]:
        applications = list(
            db.scalars(select(Application).order_by(Application.updated_at.desc()).limit(limit))
        )
        results = []
        for application in applications:
            job = db.get(Job, application.job_id) if application.job_id else None
            answers = list(
                db.scalars(
                    select(ApplicationAnswer)
                    .where(ApplicationAnswer.application_id == application.id)
                    .order_by(ApplicationAnswer.id)
                )
            )
            results.append({
                **ApplicationRead.model_validate(application).model_dump(mode="json"),
                "job": JobRead.model_validate(job).model_dump(mode="json") if job else None,
                "answers": [
                    {"id": answer.id, "question": answer.question, "answer": answer.answer,
                     "source": answer.source}
                    for answer in answers
                ],
            })
        return results

    @app.post(
        "/applications/manual",
        response_model=ApplicationRead,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_check_api_token)],
    )
    def create_manual_application(
        payload: ManualApplicationCreate,
        db: Annotated[Session, Depends(get_db)],
    ) -> Application:
        job = Job(
            source="manual",
            title=payload.title.strip(),
            company=payload.company.strip(),
            location=payload.location.strip(),
            job_url=payload.job_url.strip(),
            status="manual",
            description="",
            details={},
        )
        db.add(job)
        db.flush()
        application = Application(
            job_id=job.id,
            tracking_url=payload.job_url.strip(),
            notes=payload.notes.strip(),
            status="saved",
            form_state={},
            form_snapshots=[],
        )
        db.add(application)
        db.commit()
        db.refresh(application)
        return application

    @app.get(
        "/applications/{application_id}",
        response_model=ApplicationRead,
        dependencies=[Depends(_check_api_token)],
    )
    def get_application(
        application_id: int, db: Annotated[Session, Depends(get_db)]
    ) -> Application:
        application = db.get(Application, application_id)
        if application is None:
            raise HTTPException(status_code=404, detail="Application not found")
        return application

    @app.get(
        "/applications/{application_id}/screenshots/{index}",
        dependencies=[Depends(_check_api_token)],
    )
    def get_application_screenshot(
        application_id: int,
        index: int,
        request: Request,
        db: Annotated[Session, Depends(get_db)],
    ) -> FileResponse:
        application = db.get(Application, application_id)
        if application is None:
            raise HTTPException(status_code=404, detail="Application not found")
        snapshots = application.form_snapshots or []
        if index < 0 or index >= len(snapshots):
            raise HTTPException(status_code=404, detail="Screenshot not found")
        raw_path = snapshots[index].get("screenshot")
        if not raw_path:
            raise HTTPException(status_code=404, detail="Screenshot not found")
        screenshot_path = Path(str(raw_path)).resolve()
        screenshot_root = (request.app.state.data_dir / "application-screenshots").resolve()
        expected_parent = (screenshot_root / str(application_id)).resolve()
        if screenshot_path.parent != expected_parent or not screenshot_path.is_file():
            raise HTTPException(status_code=404, detail="Screenshot not found")
        return FileResponse(screenshot_path, media_type="image/png")

    @app.patch(
        "/applications/{application_id}",
        response_model=ApplicationRead,
        dependencies=[Depends(_check_api_token)],
    )
    def update_application(
        application_id: int,
        payload: ApplicationUpdate,
        db: Annotated[Session, Depends(get_db)],
    ) -> Application:
        application = db.get(Application, application_id)
        if application is None:
            raise HTTPException(status_code=404, detail="Application not found")
        for key, value in payload.model_dump(exclude_unset=True).items():
            setattr(application, key, value)
        if application.status == "applied" and application.applied_at is None:
            application.applied_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(application)
        return application

    @app.get("/applications/export/csv", dependencies=[Depends(_check_api_token)])
    def export_applications_csv(db: Annotated[Session, Depends(get_db)]) -> Response:
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow([
            "application_id", "status", "applied_at", "created_at", "title",
            "company", "location", "job_url", "tracking_url", "notes",
            "question", "answer", "answer_source",
        ])
        applications = db.scalars(select(Application).order_by(Application.created_at.desc()))
        for application in applications:
            job = db.get(Job, application.job_id) if application.job_id else None
            answers = list(db.scalars(
                select(ApplicationAnswer)
                .where(ApplicationAnswer.application_id == application.id)
                .order_by(ApplicationAnswer.id)
            ))
            rows = answers or [None]
            for answer in rows:
                writer.writerow([
                    application.id, application.status, application.applied_at,
                    application.created_at, job.title if job else "",
                    job.company if job else "", job.location if job else "",
                    job.job_url if job else "", application.tracking_url,
                    application.notes, answer.question if answer else "",
                    answer.answer if answer else "", answer.source if answer else "",
                ])
        return Response(
            content=output.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="applypilot-applications.csv"'},
        )

    def _application_browser(request: Request) -> Any:
        browser = request.app.state.browser_profile
        if browser is None:
            with request.app.state.browser_profile_lock:
                browser = request.app.state.browser_profile
                if browser is None:
                    from desktop.browser_profile import PersistentBrowserProfile

                    browser = PersistentBrowserProfile(request.app.state.data_dir / "browser-profile")
                    request.app.state.browser_profile = browser
        if not callable(getattr(browser, "run_application_form", None)):
            raise HTTPException(status_code=503, detail="The configured browser cannot run application forms")
        return browser

    def _form_ai_provider() -> Any:
        try:
            providers = []
            groq_key = read_secret("groq")
            gemini_key = read_secret("gemini") or read_secret("google")
            if groq_key:
                providers.append(GroqProvider(groq_key))
            if gemini_key:
                providers.append(GeminiProvider(gemini_key))
            return AIProviderChain(providers) if providers else None
        except Exception:
            return None

    def _tailoring_provider() -> Any:
        factory = app.state.tailoring_provider_factory
        return factory() if factory else _form_ai_provider()

    def _log_tailoring(
        db: Session, level: str, message: str, job_id: int, issues: list[str] | None = None
    ) -> None:
        db.add(
            RunLog(
                level=level,
                category="tailoring",
                message=message,
                details={"job_id": job_id, "issues": issues or []},
            )
        )

    def _tailor_for_job(
        db: Session,
        job: Job,
        *,
        base_resume: Resume | None = None,
        application: Application | None = None,
        make_cover_letter: bool = False,
        status_value: str = "pending_review",
        allow_unparsed_fallback: bool = False,
    ) -> TailoredResume:
        if base_resume is None:
            base_resume = db.scalar(
                select(Resume).where(Resume.is_primary.is_(True)).order_by(Resume.id.desc()).limit(1)
            )
        if base_resume is None:
            raise HTTPException(status_code=409, detail="Upload a base resume before tailoring")
        if not base_resume.parsed_data and allow_unparsed_fallback:
            original_path = Path(base_resume.file_path).resolve()
            resume_root = (data_dir / "resumes").resolve()
            if original_path.parent != resume_root or not original_path.is_file():
                raise HTTPException(status_code=409, detail="Parse the base resume before tailoring")
            issue = "Base resume is not parsed; used the original resume file"
            record = TailoredResume(
                application_id=application.id if application else None,
                job_id=job.id,
                resume_id=base_resume.id,
                content_data={},
                output_path=str(original_path),
                cover_letter="",
                diff_data=[],
                status="fallback",
                validation_issues=[issue],
            )
            db.add(record)
            db.flush()
            _log_tailoring(db, "warning", "Base resume was not parsed; retained original file", job.id, [issue])
            return record
        try:
            base = StructuredResume.model_validate(base_resume.parsed_data)
        except Exception as exc:
            raise HTTPException(status_code=409, detail="Parse the base resume before tailoring") from exc

        job_context = {
            "title": job.title,
            "company": job.company,
            "description": job.description,
        }
        provider = _tailoring_provider()
        tailored_result = tailor_resume(provider, base, job_context)
        issues = list(tailored_result.issues)
        cover_letter = ""
        if make_cover_letter:
            cover_letter, cover_issues = generate_cover_letter(
                provider, base, job_context
            )
            issues.extend(cover_issues)

        use_tailored = tailored_result.validated
        final_data = tailored_result.resume if use_tailored else base
        output_path = ""
        try:
            output_dir = data_dir / "tailored-resumes"
            output_dir.mkdir(parents=True, exist_ok=True)
            generated_path = output_dir / f"{uuid.uuid4().hex}.pdf"
            render_resume_pdf(final_data, generated_path)
            output_path = str(generated_path)
        except Exception as exc:
            issues.append(f"PDF rendering failed: {str(exc)[:300]}")
            use_tailored = False
            final_data = base
            original_path = Path(base_resume.file_path).resolve()
            resume_root = (data_dir / "resumes").resolve()
            if original_path.parent == resume_root and original_path.is_file():
                output_path = str(original_path)
            _log_tailoring(db, "warning", "Tailored PDF rendering failed; used base resume", job.id, issues)

        if not tailored_result.validated:
            _log_tailoring(db, "warning", "Tailoring validation failed; used base resume", job.id, issues)
        if make_cover_letter and not cover_letter:
            _log_tailoring(db, "warning", "Cover-letter validation failed", job.id, issues)

        original_data = base.model_dump()
        final_dict = final_data.model_dump()
        diff_data = [
            {"field": key, "before": original_data[key], "after": final_dict[key]}
            for key in original_data
            if original_data[key] != final_dict[key]
        ]
        record = TailoredResume(
            application_id=application.id if application else None,
            job_id=job.id,
            resume_id=base_resume.id,
            content_data=final_dict,
            output_path=output_path,
            cover_letter=cover_letter,
            diff_data=diff_data,
            status=status_value if use_tailored else "fallback",
            validation_issues=issues,
        )
        db.add(record)
        db.flush()
        _log_tailoring(
            db,
            "info" if use_tailored else "warning",
            "Tailored resume generated" if use_tailored else "Base resume retained after validation",
            job.id,
            issues,
        )
        return record

    def _run_form_callback(
        request: Request,
        application_id: int,
        callback: Any,
        url: str | None = None,
    ) -> dict[str, Any]:
        browser = _application_browser(request)

        def run_on_browser(page: Any) -> dict[str, Any]:
            with Session(app_engine, autoflush=False, expire_on_commit=False) as form_db:
                application = form_db.get(Application, application_id)
                if application is None:
                    raise ValueError("Application not found")
                result = callback(form_db, application, page)
                form_db.commit()
                return result

        try:
            return browser.run_application_form(application_id, run_on_browser, url=url)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Application form automation failed: {exc}") from exc

    @app.post(
        "/applications/{application_id}/forms/start",
        dependencies=[Depends(_check_api_token)],
    )
    async def start_application_form(
        application_id: int,
        request: Request,
        db: Annotated[Session, Depends(get_db)],
    ) -> dict[str, Any]:
        application = db.get(Application, application_id)
        if application is None:
            raise HTTPException(status_code=404, detail="Application not found")
        if application.form_state.get("status") == "submitted":
            raise HTTPException(status_code=409, detail="This application form is already submitted")
        if application.form_state.get("status") in {"running", "paused"}:
            raise HTTPException(status_code=409, detail="Resume the paused application form instead")
        if application.form_state.get("status") == "tailoring_review":
            return {
                "application_id": application_id,
                "status": "tailoring_review",
                "tailored_resume_id": application.form_state.get("tailored_resume_id"),
                "pending_action_id": application.form_state.get("pending_action_id"),
            }
        job = db.get(Job, application.job_id) if application.job_id else None
        mode_setting = db.scalar(select(Setting).where(Setting.key == "tailor_mode"))
        tailor_mode = mode_setting.value if mode_setting and mode_setting.value in {
            "auto", "tailor-and-ask", "never"
        } else "never"
        if job is not None and tailor_mode != "never":
            current_record_id = (application.form_state or {}).get("tailored_resume_id")
            current_record = (
                db.get(TailoredResume, current_record_id)
                if current_record_id is not None
                else None
            )
            if current_record is None:
                cover_setting = db.scalar(
                    select(Setting).where(Setting.key == "generate_cover_letter")
                )
                current_record = _tailor_for_job(
                    db,
                    job,
                    application=application,
                    make_cover_letter=bool(cover_setting.value) if cover_setting else False,
                    status_value="pending_review" if tailor_mode == "tailor-and-ask" else "approved",
                    allow_unparsed_fallback=True,
                )
            if current_record.status == "rejected":
                raise HTTPException(status_code=409, detail="The tailored resume was rejected")
            if tailor_mode == "tailor-and-ask" and current_record.status == "pending_review":
                action = create_pending_action(
                    db,
                    action_type="tailored_resume_review",
                    title="Review tailored resume",
                    message=f"Review the tailored resume for {job.title} at {job.company} before continuing.",
                    details={
                        "tailored_resume_id": current_record.id,
                        "diff_data": current_record.diff_data,
                        "validation_issues": current_record.validation_issues,
                        "cover_letter": current_record.cover_letter,
                    },
                    application_id=application.id,
                )
                application.status = "needs_attention"
                application.form_state = {
                    **(application.form_state or {}),
                    "status": "tailoring_review",
                    "pending_action_id": action.id,
                    "tailored_resume_id": current_record.id,
                    "tailored_resume_path": current_record.output_path,
                }
                db.commit()
                db.refresh(action)
                await broadcast_pending_action("pending_action.created", action)
                return {
                    "application_id": application_id,
                    "status": "tailoring_review",
                    "tailored_resume_id": current_record.id,
                    "pending_action_id": action.id,
                }
            if current_record.output_path and Path(current_record.output_path).is_file():
                application.form_state = {
                    **(application.form_state or {}),
                    "tailored_resume_id": current_record.id,
                    "tailored_resume_path": current_record.output_path,
                }
        elif tailor_mode == "never":
            state = dict(application.form_state or {})
            state.pop("tailored_resume_id", None)
            state.pop("tailored_resume_path", None)
            application.form_state = state
        url = application.tracking_url or (job.job_url if job else "")
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise HTTPException(status_code=422, detail="Application needs a valid HTTP(S) job URL")
        application.status = "applying"
        application.form_state = {**(application.form_state or {}), "status": "running"}
        db.commit()

        def fill(db_session: Session, current: Application, page: Any) -> dict[str, Any]:
            job = db_session.get(Job, current.job_id) if current.job_id else None
            handler = handler_for_job(job, request.app.state.application_handlers)
            return handler.apply(
                db_session,
                current,
                page,
                request.app.state.data_dir / "application-screenshots",
                _form_ai_provider(),
            )

        try:
            result = await run_in_threadpool(
                _run_form_callback, request, application_id, fill, url
            )
        except HTTPException as exc:
            application.form_state = {
                **(application.form_state or {}),
                "status": "failed",
                "error": str(exc.detail)[:1000],
            }
            db.commit()
            raise
        with Session(app_engine) as form_db:
            current = form_db.get(Application, application_id)
            pending_id = (current.form_state or {}).get("pending_action_id") if current else None
            action = form_db.get(PendingAction, pending_id) if pending_id else None
            if action is not None:
                await broadcast_pending_action("pending_action.created", action)
        result["application_id"] = application_id
        return result

    @app.post(
        "/applications/{application_id}/forms/resume",
        dependencies=[Depends(_check_api_token)],
    )
    async def resume_application_form(
        application_id: int,
        request: Request,
        db: Annotated[Session, Depends(get_db)],
    ) -> dict[str, Any]:
        application = db.get(Application, application_id)
        if application is None:
            raise HTTPException(status_code=404, detail="Application not found")
        state = application.form_state or {}
        action_id = state.get("pending_action_id")
        if not action_id:
            raise HTTPException(status_code=409, detail="No paused form action is available")
        action = db.get(PendingAction, action_id)
        if action is None:
            raise HTTPException(status_code=404, detail="Form review action not found")
        if action.status == "pending":
            raise HTTPException(status_code=409, detail="Resolve the pending action before resuming")
        response = (action.details or {}).get("response", {})
        decision = response.get("decision")
        if decision in {"stop", "timeout"} or action.status == "timed_out":
            application.form_state = {**state, "status": "stopped"}
            application.status = "stopped"
            db.commit()
            return {"application_id": application_id, "status": "stopped"}
        if decision == "skip":
            raise HTTPException(status_code=409, detail="The skipped form field must be answered before resuming")
        answer = str(response.get("answer") or "")

        def continue_form(db_session: Session, current: Application, page: Any) -> dict[str, Any]:
            current_action = db_session.get(PendingAction, action_id)
            if current_action is None:
                raise ValueError("Form review action not found")
            job = db_session.get(Job, current.job_id) if current.job_id else None
            handler = handler_for_job(job, request.app.state.application_handlers)
            return handler.resume(
                db_session,
                current,
                page,
                current_action,
                answer,
                request.app.state.data_dir / "application-screenshots",
                _form_ai_provider(),
            )

        result = await run_in_threadpool(_run_form_callback, request, application_id, continue_form)
        with Session(app_engine) as form_db:
            current = form_db.get(Application, application_id)
            pending_id = (current.form_state or {}).get("pending_action_id") if current else None
            next_action = form_db.get(PendingAction, pending_id) if pending_id else None
            if next_action is not None:
                await broadcast_pending_action("pending_action.created", next_action)
        result["application_id"] = application_id
        return result

    @app.get(
        "/applications/{application_id}/answers",
        response_model=list[dict[str, Any]],
        dependencies=[Depends(_check_api_token)],
    )
    def list_application_answers(
        application_id: int, db: Annotated[Session, Depends(get_db)]
    ) -> list[dict[str, Any]]:
        if db.get(Application, application_id) is None:
            raise HTTPException(status_code=404, detail="Application not found")
        return [
            {
                "id": answer.id,
                "question": answer.question,
                "answer": answer.answer,
                "source": answer.source,
            }
            for answer in db.scalars(
                select(ApplicationAnswer)
                .where(ApplicationAnswer.application_id == application_id)
                .order_by(ApplicationAnswer.id)
            )
        ]

    @app.post(
        "/search-runs",
        response_model=SearchRunRead,
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(_check_api_token)],
    )
    def start_search_run(
        payload: SearchRunCreate,
        request: Request,
        db: Annotated[Session, Depends(get_db)],
    ) -> SearchRun:
        saved_config = None
        if payload.search_config_id is not None:
            saved_config = db.get(SearchConfig, payload.search_config_id)
            if saved_config is None:
                raise HTTPException(status_code=404, detail="Search configuration not found")
            if payload.config is not None:
                raise HTTPException(
                    status_code=422,
                    detail="Use either search_config_id or inline config, not both.",
                )
        config = (
            payload.config.model_dump()
            if payload.config is not None
            else SearchOrchestrator._config_dict(saved_config)
        )
        platforms = list(
            dict.fromkeys(
                payload.platforms
                or ([payload.platform] if payload.platform else [config.get("platform", "manual")])
            )
        )
        available = request.app.state.searchers
        unsupported = [platform for platform in platforms if platform not in available]
        if unsupported:
            raise HTTPException(
                status_code=422,
                detail=f"Unsupported search platform: {unsupported[0]}",
            )
        if payload.search_config_id is None and payload.config is None:
            raise HTTPException(
                status_code=422,
                detail="Provide a saved search_config_id or an inline config.",
            )
        try:
            for platform in platforms:
                available[platform].build_search_url(
                    {**config, "filters": config.get("filters") or {}}
                )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        run = SearchRun(
            search_config_id=payload.search_config_id,
            platforms=platforms,
            status="queued",
            control="run",
            settings={
                "config": config if payload.search_config_id is None else {},
                "minimum_score": payload.minimum_score,
                "max_pages": payload.max_pages,
            },
        )
        db.add(run)
        db.commit()
        db.refresh(run)

        def execute_search() -> None:
            browser = request.app.state.browser_profile
            if browser is None:
                with request.app.state.browser_profile_lock:
                    browser = request.app.state.browser_profile
                    if browser is None:
                        from desktop.browser_profile import PersistentBrowserProfile

                        browser = PersistentBrowserProfile(
                            request.app.state.data_dir / "browser-profile"
                        )
                        request.app.state.browser_profile = browser
            providers = []
            if request.app.state.search_scorer is None:
                try:
                    groq_key = read_secret("groq")
                    gemini_key = read_secret("gemini") or read_secret("google")
                    if groq_key:
                        providers.append(GroqProvider(groq_key))
                    if gemini_key:
                        providers.append(GeminiProvider(gemini_key))
                except Exception:
                    providers = []
                scorer = JobScorer(AIProviderChain(providers) if providers else None)
            else:
                scorer = request.app.state.search_scorer
            orchestrator = SearchOrchestrator(
                lambda: Session(app_engine, autoflush=False, expire_on_commit=False),
                browser,
                request.app.state.searchers,
                scorer=scorer,
                stop_event=request.app.state.search_shutdown,
            )
            orchestrator.run(run.id)

        app.state.search_executor.submit(execute_search)
        return run

    @app.get(
        "/search-runs",
        response_model=list[SearchRunRead],
        dependencies=[Depends(_check_api_token)],
    )
    def list_search_runs(
        db: Annotated[Session, Depends(get_db)],
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> list[SearchRun]:
        return list(
            db.scalars(select(SearchRun).order_by(SearchRun.created_at.desc()).limit(limit))
        )

    @app.get(
        "/search-runs/{run_id}",
        response_model=SearchRunRead,
        dependencies=[Depends(_check_api_token)],
    )
    def get_search_run(run_id: int, db: Annotated[Session, Depends(get_db)]) -> SearchRun:
        run = db.get(SearchRun, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Search run not found")
        return run

    @app.post(
        "/search-runs/{run_id}/{action}",
        response_model=SearchRunRead,
        dependencies=[Depends(_check_api_token)],
    )
    def control_search_run(
        run_id: int,
        action: str,
        db: Annotated[Session, Depends(get_db)],
    ) -> SearchRun:
        run = db.get(SearchRun, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Search run not found")
        if action not in {"pause", "resume", "stop"}:
            raise HTTPException(status_code=404, detail="Unknown search control")
        if run.status not in {"queued", "running", "paused"}:
            raise HTTPException(status_code=409, detail="Search run is no longer active")
        run.control = {"pause": "pause", "resume": "run", "stop": "stop"}[action]
        if action == "pause":
            run.status = "paused"
        elif action == "resume":
            run.status = "running"
        elif run.status == "queued":
            run.status = "stopped"
            run.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
        return run

    @app.get(
        "/pending-actions",
        response_model=list[PendingActionRead],
        dependencies=[Depends(_check_api_token)],
    )
    async def list_pending_actions(
        db: Annotated[Session, Depends(get_db)],
        include_resolved: bool = False,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> list[PendingAction]:
        expired = expire_pending_actions(db)
        if expired:
            db.commit()
            for action in expired:
                await broadcast_pending_action("pending_action.updated", action)
        query = select(PendingAction).order_by(PendingAction.created_at.desc()).limit(limit)
        if not include_resolved:
            query = query.where(PendingAction.status == "pending")
        return list(db.scalars(query))

    @app.post(
        "/pending-actions",
        response_model=PendingActionRead,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_check_api_token)],
    )
    async def create_action(
        payload: PendingActionCreate,
        db: Annotated[Session, Depends(get_db)],
    ) -> PendingAction:
        try:
            action = create_pending_action(db, **payload.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        db.commit()
        db.refresh(action)
        await broadcast_pending_action("pending_action.created", action)
        return action

    @app.get(
        "/pending-actions/{action_id}",
        response_model=PendingActionRead,
        dependencies=[Depends(_check_api_token)],
    )
    def get_pending_action(
        action_id: int, db: Annotated[Session, Depends(get_db)]
    ) -> PendingAction:
        action = db.get(PendingAction, action_id)
        if action is None:
            raise HTTPException(status_code=404, detail="Pending action not found")
        return action

    @app.put(
        "/pending-actions/{action_id}",
        response_model=PendingActionRead,
        dependencies=[Depends(_check_api_token)],
    )
    @app.patch(
        "/pending-actions/{action_id}",
        response_model=PendingActionRead,
        dependencies=[Depends(_check_api_token)],
    )
    async def update_pending_action(
        action_id: int,
        payload: PendingActionUpdate,
        db: Annotated[Session, Depends(get_db)],
    ) -> PendingAction:
        action = db.get(PendingAction, action_id)
        if action is None:
            raise HTTPException(status_code=404, detail="Pending action not found")
        changes = payload.model_dump(exclude_unset=True)
        requested_status = changes.pop("status", None)
        for key, value in changes.items():
            if value is None and key not in {"screenshot", "ai_suggestion"}:
                continue
            setattr(action, key, value)
        if "timeout_seconds" in changes and changes["timeout_seconds"] is not None:
            action.expires_at = (
                datetime.now(timezone.utc) + timedelta(seconds=action.timeout_seconds)
                if action.timeout_seconds
                else None
            )
        if requested_status is not None:
            action.status = requested_status
            if requested_status != "pending":
                action.resolved_at = datetime.now(timezone.utc)
                if requested_status in {"stopped", "skipped", "dismissed", "resolved", "answered", "saved"}:
                    action.details = {
                        **(action.details or {}),
                        "response": {"decision": requested_status},
                    }
                    db.flush()
                    release_job_if_unblocked(
                        db,
                        action,
                        decision="stop" if requested_status == "stopped" else "answer",
                    )
        db.commit()
        db.refresh(action)
        await broadcast_pending_action("pending_action.updated", action)
        return action

    @app.patch(
        "/pending-actions/{action_id}/resolve",
        response_model=PendingActionRead,
        dependencies=[Depends(_check_api_token)],
    )
    @app.post(
        "/pending-actions/{action_id}/resolve",
        response_model=PendingActionRead,
        dependencies=[Depends(_check_api_token)],
    )
    async def resolve_action(
        action_id: int,
        payload: PendingActionResolve,
        db: Annotated[Session, Depends(get_db)],
    ) -> PendingAction:
        action = db.get(PendingAction, action_id)
        if action is None:
            raise HTTPException(status_code=404, detail="Pending action not found")
        resolve_pending_action(
            db, action, decision=payload.decision, answer=payload.answer
        )
        db.commit()
        db.refresh(action)
        await broadcast_pending_action("pending_action.updated", action)
        return action

    @app.delete(
        "/pending-actions/{action_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(_check_api_token)],
    )
    async def delete_pending_action(
        action_id: int, db: Annotated[Session, Depends(get_db)]
    ) -> Response:
        action = db.get(PendingAction, action_id)
        if action is None:
            raise HTTPException(status_code=404, detail="Pending action not found")
        action.status = "dismissed"
        action.resolved_at = datetime.now(timezone.utc)
        db.flush()
        release_job_if_unblocked(db, action, decision="skip")
        db.delete(action)
        db.commit()
        await broadcast_pending_action("pending_action.deleted")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get(
        "/profile",
        response_model=ProfileRead | None,
        dependencies=[Depends(_check_api_token)],
    )
    def read_profile(db: Annotated[Session, Depends(get_db)]) -> Profile | None:
        return db.scalar(select(Profile).order_by(Profile.id).limit(1))

    @app.put(
        "/profile",
        response_model=ProfileRead,
        dependencies=[Depends(_check_api_token)],
    )
    def save_profile(
        payload: ProfilePayload, db: Annotated[Session, Depends(get_db)]
    ) -> Profile:
        profile = db.scalar(select(Profile).order_by(Profile.id).limit(1))
        values = payload.model_dump()
        if profile is None:
            profile = Profile(**values)
            db.add(profile)
        else:
            for key, value in values.items():
                setattr(profile, key, value)
        db.commit()
        db.refresh(profile)
        return profile

    @app.get(
        "/settings",
        response_model=list[SettingRead],
        dependencies=[Depends(_check_api_token)],
    )
    def list_settings(db: Annotated[Session, Depends(get_db)]) -> list[Setting]:
        return list(db.scalars(select(Setting).order_by(Setting.key)))

    @app.put(
        "/settings/{key}",
        response_model=SettingRead,
        dependencies=[Depends(_check_api_token)],
    )
    def save_setting(
        key: str, payload: SettingUpdate, db: Annotated[Session, Depends(get_db)]
    ) -> Setting:
        setting = db.scalar(select(Setting).where(Setting.key == key))
        if setting is None:
            setting = Setting(key=key, value=payload.value)
            db.add(setting)
        else:
            setting.value = payload.value
        db.commit()
        db.refresh(setting)
        return setting

    @app.delete(
        "/settings/{key}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(_check_api_token)],
    )
    def delete_setting(key: str, db: Annotated[Session, Depends(get_db)]) -> Response:
        setting = db.scalar(select(Setting).where(Setting.key == key))
        if setting is not None:
            db.delete(setting)
            db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get(
        "/accounts",
        response_model=list[AccountRead],
        dependencies=[Depends(_check_api_token)],
    )
    def list_accounts(db: Annotated[Session, Depends(get_db)]) -> list[AccountRead]:
        setting = db.scalar(select(Setting).where(Setting.key == "account_statuses"))
        saved = setting.value if setting and isinstance(setting.value, dict) else {}
        return [
            AccountRead(
                platform=account.id,
                name=account.name,
                status=(
                    saved.get(account.id, {}).get("status", "not_checked")
                    if isinstance(saved.get(account.id), dict)
                    else "not_checked"
                ),
                checked_at=(
                    saved.get(account.id, {}).get("checked_at")
                    if isinstance(saved.get(account.id), dict)
                    else None
                ),
                message=(
                    saved.get(account.id, {}).get("message", "")
                    if isinstance(saved.get(account.id), dict)
                    else ""
                ),
            )
            for account in ACCOUNT_PLATFORMS
        ]

    @app.post(
        "/accounts/{platform}/login",
        response_model=AccountLoginResult,
        dependencies=[Depends(_check_api_token)],
    )
    def open_account_login(platform: str, request: Request) -> AccountLoginResult:
        try:
            account = get_platform(platform)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        browser = request.app.state.browser_profile
        if browser is None:
            from desktop.browser_profile import PersistentBrowserProfile

            browser = PersistentBrowserProfile(request.app.state.data_dir / "browser-profile")
            request.app.state.browser_profile = browser
        try:
            browser.open_login(account)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail="Could not open the persistent Chrome/Edge sign-in window. "
                "Check that Chrome or Edge is installed.",
            ) from exc
        return AccountLoginResult(
            platform=account.id,
            status="login_opened",
            message=f"{account.name} is open in your ApplyPilot browser profile. "
            "Complete sign-in, then click Check sign-in. ApplyPilot never collects "
            "or stores your password.",
        )

    @app.post(
        "/accounts/{platform}/check",
        response_model=AccountRead,
        dependencies=[Depends(_check_api_token)],
    )
    async def check_account_login(
        platform: str,
        request: Request,
        db: Annotated[Session, Depends(get_db)],
    ) -> AccountRead:
        try:
            account = get_platform(platform)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        browser = request.app.state.browser_profile
        if browser is None:
            from desktop.browser_profile import PersistentBrowserProfile

            browser = PersistentBrowserProfile(request.app.state.data_dir / "browser-profile")
            request.app.state.browser_profile = browser
        try:
            login_status = await run_in_threadpool(browser.check_login, account)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail="Could not check the account in the persistent browser. "
                "Open the account login and complete sign-in manually.",
            ) from exc
        if login_status not in {
            "connected",
            "login_required",
            "verification_required",
            "unknown",
        }:
            login_status = "unknown"

        checked_at = datetime.now(timezone.utc)
        messages = {
            "connected": "Sign-in detected in the persistent browser.",
            "login_required": "Sign in manually using Open login.",
            "verification_required": "Complete the site's verification manually in the browser.",
            "unknown": "Could not confirm sign-in. Open the site and check again.",
        }
        message = messages.get(login_status, messages["unknown"])
        setting = db.scalar(select(Setting).where(Setting.key == "account_statuses"))
        saved = setting.value if setting and isinstance(setting.value, dict) else {}
        saved[account.id] = {
            "status": login_status,
            "checked_at": checked_at.isoformat(),
            "message": message,
        }
        if setting is None:
            db.add(Setting(key="account_statuses", value=saved))
        else:
            setting.value = saved
        action = None
        existing_action = db.scalar(
            select(PendingAction.id)
            .where(
                PendingAction.status == "pending",
                PendingAction.action_type == login_status,
                PendingAction.details["platform"].as_string() == account.id,
            )
            .limit(1)
        )
        if login_status in {"login_required", "verification_required"}:
            action = create_login_required_action(
                db, account.id, action_type=login_status
            )
        db.commit()
        if action is not None and existing_action is None:
            await broadcast_pending_action("pending_action.created", action)
        return AccountRead(
            platform=account.id,
            name=account.name,
            status=login_status,
            checked_at=checked_at,
            message=message,
        )

    @app.get(
        "/qa-bank",
        response_model=list[QABankRead],
        dependencies=[Depends(_check_api_token)],
    )
    def list_qa(db: Annotated[Session, Depends(get_db)]) -> list[QABank]:
        rows = list(db.scalars(select(QABank).order_by(QABank.created_at, QABank.id)))
        seed_marker = db.scalar(select(Setting).where(Setting.key == "qa_seeded"))
        if not rows and seed_marker is None:
            rows = [
                QABank(question=question, answer=answer, category=category, tags=[])
                for question, answer, category in _DEFAULT_QA
            ]
            db.add_all(rows)
            db.add(Setting(key="qa_seeded", value=True))
            db.commit()
            for row in rows:
                db.refresh(row)
        return rows

    @app.post(
        "/qa-bank",
        response_model=QABankRead,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_check_api_token)],
    )
    def create_qa(payload: QABankPayload, db: Annotated[Session, Depends(get_db)]) -> QABank:
        item = QABank(**payload.model_dump())
        db.add(item)
        db.commit()
        db.refresh(item)
        return item

    @app.put(
        "/qa-bank/{item_id}",
        response_model=QABankRead,
        dependencies=[Depends(_check_api_token)],
    )
    def update_qa(
        item_id: int, payload: QABankPayload, db: Annotated[Session, Depends(get_db)]
    ) -> QABank:
        item = db.get(QABank, item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Answer not found")
        for key, value in payload.model_dump().items():
            setattr(item, key, value)
        db.commit()
        db.refresh(item)
        return item

    @app.delete(
        "/qa-bank/{item_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(_check_api_token)],
    )
    def delete_qa(item_id: int, db: Annotated[Session, Depends(get_db)]) -> Response:
        item = db.get(QABank, item_id)
        if item is not None:
            db.delete(item)
            db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get(
        "/resumes",
        response_model=list[ResumeRead],
        dependencies=[Depends(_check_api_token)],
    )
    def list_resumes(db: Annotated[Session, Depends(get_db)]) -> list[Resume]:
        return list(
            db.scalars(
                select(Resume).order_by(Resume.is_primary.desc(), Resume.created_at.desc())
            )
        )

    @app.post(
        "/resumes",
        response_model=ResumeRead,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_check_api_token)],
    )
    async def upload_resume(
        request: Request,
        file: Annotated[UploadFile, File()],
        db: Annotated[Session, Depends(get_db)],
    ) -> Resume:
        original_filename = (file.filename or "resume").replace("\\", "/").rsplit("/", 1)[-1]
        original_filename = "".join(
            character for character in original_filename if character >= " " and character != "\x7f"
        ).strip()
        extension = Path(original_filename).suffix.lower()
        if extension not in _RESUME_EXTENSIONS:
            raise HTTPException(status_code=415, detail="Upload a PDF, Word, or RTF resume")
        if not original_filename or len(original_filename) > 500:
            raise HTTPException(status_code=400, detail="Invalid filename")

        resume_dir = request.app.state.data_dir / "resumes"
        resume_dir.mkdir(parents=True, exist_ok=True)
        stored_name = f"{uuid.uuid4().hex}{extension}"
        final_path = resume_dir / stored_name
        partial_path = resume_dir / f"{stored_name}.part"
        size = 0
        try:
            with partial_path.open("wb") as destination:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > _MAX_RESUME_SIZE:
                        raise HTTPException(status_code=413, detail="Resume must be 20 MB or smaller")
                    destination.write(chunk)
            if size == 0:
                raise HTTPException(status_code=400, detail="The selected file is empty")
            partial_path.replace(final_path)
        except Exception:
            partial_path.unlink(missing_ok=True)
            final_path.unlink(missing_ok=True)
            raise
        finally:
            await file.close()

        is_primary = (
            db.scalar(
                select(func.count())
                .select_from(Resume)
                .where(Resume.is_primary.is_(True))
            )
            == 0
        )
        resume = Resume(
            title=Path(original_filename).stem[:200] or "My resume",
            original_filename=original_filename,
            file_path=str(final_path),
            mime_type=mimetypes.guess_type(original_filename)[0] or "application/octet-stream",
            is_primary=is_primary,
        )
        db.add(resume)
        try:
            db.commit()
            db.refresh(resume)
        except Exception:
            db.rollback()
            final_path.unlink(missing_ok=True)
            raise
        return resume

    @app.patch(
        "/resumes/{resume_id}",
        response_model=ResumeRead,
        dependencies=[Depends(_check_api_token)],
    )
    def update_resume(
        resume_id: int, payload: ResumeUpdate, db: Annotated[Session, Depends(get_db)]
    ) -> Resume:
        resume = db.get(Resume, resume_id)
        if resume is None:
            raise HTTPException(status_code=404, detail="Resume not found")
        resume.title = payload.title.strip()
        db.commit()
        db.refresh(resume)
        return resume

    @app.get(
        "/resumes/{resume_id}/file",
        dependencies=[Depends(_check_api_token)],
    )
    def download_resume(
        resume_id: int, request: Request, db: Annotated[Session, Depends(get_db)]
    ) -> FileResponse:
        resume = db.get(Resume, resume_id)
        if resume is None:
            raise HTTPException(status_code=404, detail="Resume not found")
        file_path = Path(resume.file_path).resolve()
        resume_root = (request.app.state.data_dir / "resumes").resolve()
        if file_path.parent != resume_root or not file_path.is_file():
            raise HTTPException(status_code=404, detail="Resume file not found")
        return FileResponse(
            file_path,
            media_type=resume.mime_type,
            filename=resume.original_filename,
        )

    @app.post(
        "/resumes/{resume_id}/primary",
        response_model=ResumeRead,
        dependencies=[Depends(_check_api_token)],
    )
    def set_primary_resume(
        resume_id: int, db: Annotated[Session, Depends(get_db)]
    ) -> Resume:
        resume = db.get(Resume, resume_id)
        if resume is None:
            raise HTTPException(status_code=404, detail="Resume not found")
        for item in db.scalars(select(Resume)):
            item.is_primary = item.id == resume_id
        db.commit()
        db.refresh(resume)
        return resume

    @app.delete(
        "/resumes/{resume_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(_check_api_token)],
    )
    def delete_resume(
        resume_id: int, request: Request, db: Annotated[Session, Depends(get_db)]
    ) -> Response:
        resume = db.get(Resume, resume_id)
        if resume is not None:
            was_primary = resume.is_primary
            file_path = Path(resume.file_path)
            resume_root = (request.app.state.data_dir / "resumes").resolve()
            db.delete(resume)
            db.flush()
            if was_primary:
                replacement = db.scalar(select(Resume).order_by(Resume.created_at, Resume.id).limit(1))
                if replacement is not None:
                    replacement.is_primary = True
            db.commit()
            if file_path.resolve().parent == resume_root:
                try:
                    file_path.unlink(missing_ok=True)
                except OSError:
                    pass
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post(
        "/resumes/{resume_id}/parse",
        response_model=ResumeParseResponse,
        dependencies=[Depends(_check_api_token)],
    )
    def parse_resume(
        resume_id: int,
        request: Request,
        db: Annotated[Session, Depends(get_db)],
    ) -> ResumeParseResponse:
        resume = db.get(Resume, resume_id)
        if resume is None:
            raise HTTPException(status_code=404, detail="Resume not found")
        file_path = Path(resume.file_path).resolve()
        resume_root = (request.app.state.data_dir / "resumes").resolve()
        if file_path.parent != resume_root or not file_path.is_file():
            raise HTTPException(status_code=404, detail="Resume file not found")
        if file_path.suffix.lower() != ".pdf":
            raise HTTPException(status_code=415, detail="PDF resume parsing is currently supported")
        try:
            text = extract_resume_text(file_path)
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        providers = []
        try:
            groq_key = read_secret("groq")
            gemini_key = read_secret("gemini") or read_secret("google")
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Secure credential storage is unavailable") from exc
        if groq_key:
            providers.append(GroqProvider(groq_key))
        if gemini_key:
            providers.append(GeminiProvider(gemini_key))
        if not providers:
            raise HTTPException(status_code=503, detail="Configure Groq or Gemini before parsing")
        try:
            parsed = ResumeAIConverter(AIProviderChain(providers)).convert(text)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"AI resume conversion failed: {exc}") from exc
        resume.content_text = text
        resume.parsed_data = parsed.model_dump()
        db.commit()
        db.refresh(resume)
        return ResumeParseResponse(
            resume_id=resume.id,
            content_text=text,
            parsed_data=parsed,
        )

    @app.put(
        "/resumes/{resume_id}/content",
        dependencies=[Depends(_check_api_token)],
    )
    def save_resume_content(
        resume_id: int,
        payload: ResumeContentUpdate,
        db: Annotated[Session, Depends(get_db)],
    ) -> dict[str, Any]:
        resume = db.get(Resume, resume_id)
        if resume is None:
            raise HTTPException(status_code=404, detail="Resume not found")
        try:
            content = StructuredResume.model_validate(payload.parsed_data)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Invalid structured resume: {exc}") from exc
        resume.parsed_data = content.model_dump()
        db.commit()
        return {"resume_id": resume.id, "parsed_data": resume.parsed_data}

    @app.get(
        "/resumes/{resume_id}/content",
        dependencies=[Depends(_check_api_token)],
    )
    def get_resume_content(
        resume_id: int,
        db: Annotated[Session, Depends(get_db)],
    ) -> dict[str, Any]:
        resume = db.get(Resume, resume_id)
        if resume is None:
            raise HTTPException(status_code=404, detail="Resume not found")
        return {
            "resume_id": resume.id,
            "content_text": resume.content_text,
            "parsed_data": resume.parsed_data or {},
        }

    @app.post(
        "/resumes/{resume_id}/review",
        response_model=ResumeReviewResponse,
        dependencies=[Depends(_check_api_token)],
    )
    def review_resume(
        resume_id: int,
        db: Annotated[Session, Depends(get_db)],
        payload: ResumeReviewRequest | None = None,
    ) -> ResumeReviewResponse:
        payload = payload or ResumeReviewRequest()
        tailored = db.get(Resume, resume_id)
        if tailored is None:
            raise HTTPException(status_code=404, detail="Resume not found")
        base = (
            db.get(Resume, payload.base_resume_id)
            if payload.base_resume_id is not None
            else db.scalar(select(Resume).where(Resume.is_primary.is_(True)).limit(1))
        )
        if base is None:
            raise HTTPException(status_code=404, detail="Base resume not found")
        if not base.parsed_data:
            raise HTTPException(status_code=409, detail="Parse the base resume before review")
        if not tailored.parsed_data:
            raise HTTPException(status_code=409, detail="Parse the resume before review")
        try:
            return validate_no_fabrication(
                StructuredResume.model_validate(tailored.parsed_data),
                StructuredResume.model_validate(base.parsed_data),
            )
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Invalid structured resume: {exc}") from exc

    @app.post(
        "/resumes/{resume_id}/pdf",
        dependencies=[Depends(_check_api_token)],
    )
    def render_resume_pdf_endpoint(
        resume_id: int,
        db: Annotated[Session, Depends(get_db)],
    ) -> Response:
        resume = db.get(Resume, resume_id)
        if resume is None:
            raise HTTPException(status_code=404, detail="Resume not found")
        if not resume.parsed_data:
            raise HTTPException(status_code=409, detail="Parse the resume before rendering")
        try:
            structured = StructuredResume.model_validate(resume.parsed_data)
            pdf_bytes = render_resume_pdf(structured)
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"PDF rendering unavailable: {exc}") from exc
        return Response(content=pdf_bytes, media_type="application/pdf")

    @app.post(
        "/cover-letters/placeholder",
        response_model=CoverLetterDraft,
        dependencies=[Depends(_check_api_token)],
    )
    def cover_letter_placeholder(payload: CoverLetterRequest) -> CoverLetterDraft:
        return create_cover_letter_placeholder(
            resume_id=payload.resume_id,
            job_title=payload.job_title,
            company=payload.company,
            job_description=payload.job_description,
        )

    @app.post(
        "/jobs/{job_id}/tailor",
        response_model=TailoredResumeRead,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_check_api_token)],
    )
    def tailor_job_resume(
        job_id: int,
        payload: TailorRequest,
        db: Annotated[Session, Depends(get_db)],
    ) -> TailoredResume:
        job = db.get(Job, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        application = db.get(Application, payload.application_id) if payload.application_id else None
        if payload.application_id and (
            application is None or application.job_id != job.id
        ):
            raise HTTPException(status_code=404, detail="Application not found for this job")
        resume = db.get(Resume, payload.resume_id) if payload.resume_id else None
        if payload.resume_id and resume is None:
            raise HTTPException(status_code=404, detail="Resume not found")
        record = _tailor_for_job(
            db,
            job,
            base_resume=resume,
            application=application,
            make_cover_letter=payload.generate_cover_letter,
        )
        db.commit()
        db.refresh(record)
        return record

    @app.get(
        "/tailored-resumes",
        response_model=list[TailoredResumeRead],
        dependencies=[Depends(_check_api_token)],
    )
    def list_tailored_resumes(db: Annotated[Session, Depends(get_db)]) -> list[TailoredResume]:
        return list(db.scalars(select(TailoredResume).order_by(TailoredResume.created_at.desc())))

    @app.get(
        "/tailored-resumes/{tailored_resume_id}",
        response_model=TailoredResumeRead,
        dependencies=[Depends(_check_api_token)],
    )
    def get_tailored_resume(
        tailored_resume_id: int,
        db: Annotated[Session, Depends(get_db)],
    ) -> TailoredResume:
        record = db.get(TailoredResume, tailored_resume_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Tailored resume not found")
        return record

    @app.get(
        "/tailored-resumes/{tailored_resume_id}/pdf",
        dependencies=[Depends(_check_api_token)],
    )
    def download_tailored_resume(
        tailored_resume_id: int,
        db: Annotated[Session, Depends(get_db)],
    ) -> FileResponse:
        record = db.get(TailoredResume, tailored_resume_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Tailored resume not found")
        path = Path(record.output_path).resolve()
        allowed_roots = {
            (data_dir / "resumes").resolve(),
            (data_dir / "tailored-resumes").resolve(),
        }
        if path.parent not in allowed_roots or not path.is_file():
            raise HTTPException(status_code=404, detail="Tailored resume PDF not found")
        return FileResponse(path, media_type="application/pdf", filename=f"resume-{record.id}.pdf")

    @app.post(
        "/tailored-resumes/{tailored_resume_id}/decision",
        response_model=TailoredResumeRead,
        dependencies=[Depends(_check_api_token)],
    )
    async def decide_tailored_resume(
        tailored_resume_id: int,
        payload: TailoredResumeDecision,
        db: Annotated[Session, Depends(get_db)],
    ) -> TailoredResume:
        record = db.get(TailoredResume, tailored_resume_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Tailored resume not found")
        if record.status != "pending_review":
            raise HTTPException(status_code=409, detail="This tailored resume is not awaiting review")
        approved = payload.decision == "approve"
        action_to_broadcast = None
        record.status = "approved" if approved else "rejected"
        if record.application_id is not None:
            application = db.get(Application, record.application_id)
            if application is not None:
                state = dict(application.form_state or {})
                if approved:
                    state.update(
                        status="ready",
                        tailored_resume_id=record.id,
                        tailored_resume_path=record.output_path,
                    )
                    application.status = "saved"
                else:
                    state.update(status="stopped")
                    application.status = "stopped"
                action_id = state.get("pending_action_id")
                application.form_state = state
                action = db.get(PendingAction, action_id) if action_id else None
                if action is not None and action.status == "pending":
                    resolve_pending_action(
                        db, action, decision="answer" if approved else "stop"
                    )
                    action_to_broadcast = action
        db.commit()
        db.refresh(record)
        if action_to_broadcast is not None:
            await broadcast_pending_action("pending_action.updated", action_to_broadcast)
        return record

    @app.get(
        "/search-configs",
        response_model=list[SearchConfigRead],
        dependencies=[Depends(_check_api_token)],
    )
    def list_search_configs(db: Annotated[Session, Depends(get_db)]) -> list[SearchConfig]:
        return list(db.scalars(select(SearchConfig).order_by(SearchConfig.created_at.desc())))

    @app.post(
        "/search-configs",
        response_model=SearchConfigRead,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_check_api_token)],
    )
    def create_search_config(
        payload: SearchConfigPayload, db: Annotated[Session, Depends(get_db)]
    ) -> SearchConfig:
        config = SearchConfig(**payload.model_dump())
        db.add(config)
        db.commit()
        db.refresh(config)
        return config

    @app.put(
        "/search-configs/{config_id}",
        response_model=SearchConfigRead,
        dependencies=[Depends(_check_api_token)],
    )
    def update_search_config(
        config_id: int,
        payload: SearchConfigPayload,
        db: Annotated[Session, Depends(get_db)],
    ) -> SearchConfig:
        config = db.get(SearchConfig, config_id)
        if config is None:
            raise HTTPException(status_code=404, detail="Search configuration not found")
        for key, value in payload.model_dump().items():
            setattr(config, key, value)
        db.commit()
        db.refresh(config)
        return config

    @app.delete(
        "/search-configs/{config_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(_check_api_token)],
    )
    def delete_search_config(
        config_id: int, db: Annotated[Session, Depends(get_db)]
    ) -> Response:
        config = db.get(SearchConfig, config_id)
        if config is not None:
            db.delete(config)
            db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get(
        "/secrets",
        response_model=list[SecretStatus],
        dependencies=[Depends(_check_api_token)],
    )
    def list_secret_statuses() -> list[SecretStatus]:
        try:
            return [
                SecretStatus(name=name, configured=read_secret(name) is not None)
                for name in sorted(_SECRET_NAMES)
            ]
        except Exception as exc:
            raise HTTPException(
                status_code=503, detail="Secure credential storage is unavailable"
            ) from exc

    @app.put(
        "/secrets/{name}",
        response_model=SecretStatus,
        dependencies=[Depends(_check_api_token)],
    )
    def store_secret(name: str, payload: SecretPayload) -> SecretStatus:
        if name not in _SECRET_NAMES:
            raise HTTPException(status_code=404, detail="Unknown credential")
        try:
            save_secret(name, payload.value)
        except Exception as exc:
            raise HTTPException(
                status_code=503, detail="Secure credential storage is unavailable"
            ) from exc
        return SecretStatus(name=name, configured=True)

    @app.delete(
        "/secrets/{name}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(_check_api_token)],
    )
    def delete_secret(name: str) -> Response:
        if name not in _SECRET_NAMES:
            raise HTTPException(status_code=404, detail="Unknown credential")
        try:
            remove_secret(name)
        except Exception as exc:
            raise HTTPException(
                status_code=503, detail="Secure credential storage is unavailable"
            ) from exc
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post(
        "/secrets/{provider}/test",
        response_model=SecretTestResult,
        dependencies=[Depends(_check_api_token)],
    )
    def test_api_secret(provider: str) -> SecretTestResult:
        if provider not in _API_PROVIDERS:
            raise HTTPException(status_code=404, detail="Unknown API provider")
        try:
            api_key = read_secret(provider)
        except Exception as exc:
            raise HTTPException(
                status_code=503, detail="Secure credential storage is unavailable"
            ) from exc
        if not api_key:
            raise HTTPException(status_code=404, detail="Save an API key before testing it")
        try:
            if provider == "openai":
                response = httpx.get(
                    "https://api.openai.com/v1/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                    timeout=10,
                )
            elif provider == "anthropic":
                response = httpx.get(
                    "https://api.anthropic.com/v1/models",
                    headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
                    timeout=10,
                )
            elif provider in {"groq"}:
                response = httpx.get(
                    "https://api.groq.com/openai/v1/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                    timeout=10,
                )
            else:
                response = httpx.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    params={"key": api_key},
                    timeout=10,
                )
        except httpx.RequestError:
            return SecretTestResult(
                configured=True, valid=False, message="Could not reach the provider. Check your connection."
            )
        if 200 <= response.status_code < 300:
            return SecretTestResult(configured=True, valid=True, message="Connection verified.")
        if response.status_code in (401, 403):
            return SecretTestResult(configured=True, valid=False, message="The provider rejected this key.")
        return SecretTestResult(
            configured=True,
            valid=False,
            message=f"Provider check failed (HTTP {response.status_code}).",
        )

    if frontend_dist is not None:
        app.mount(
            "/",
            StaticFiles(directory=str(frontend_dist), html=True),
            name="frontend",
        )

    return app


def _session_for_engine(db_engine: Engine):
    with Session(db_engine, autoflush=False, expire_on_commit=False) as session:
        yield session


app = create_app()
