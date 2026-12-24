import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from backend.app.db.base import Base
from backend.app.db.session import engine as default_engine, get_db, make_engine
from backend.app.models import Application, Job, PendingAction, Profile, Setting
from backend.app.schemas.api import (
    HealthRead,
    JobRead,
    PendingActionRead,
    PendingActionUpdate,
    ProfilePayload,
    ProfileRead,
    SettingRead,
    SettingUpdate,
    StatusRead,
)


def _check_api_token(
    request: Request,
    token_header: Annotated[str | None, Header(alias="X-ApplyPilot-Token")] = None,
) -> None:
    expected = request.app.state.api_token
    if expected and (
        token_header is None or not secrets.compare_digest(token_header, expected)
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API token")


def create_app(api_token: str | None = None, db_engine: Engine | None = None) -> FastAPI:
    app_engine = db_engine or default_engine

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        Base.metadata.create_all(bind=app_engine)
        yield

    app = FastAPI(
        title="ApplyPilot API",
        version="0.1.0",
        description="Local API for the ApplyPilot desktop application.",
        lifespan=lifespan,
    )
    app.state.api_token = api_token
    app.state.database_engine = app_engine

    def session_override():
        yield from _session_for_engine(app_engine)

    app.dependency_overrides[get_db] = session_override
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "null"],
        allow_methods=["GET", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-ApplyPilot-Token"],
    )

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

    @app.get("/jobs", response_model=list[JobRead], dependencies=[Depends(_check_api_token)])
    def list_jobs(
        db: Annotated[Session, Depends(get_db)],
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> list[Job]:
        return list(db.scalars(select(Job).order_by(Job.created_at.desc()).limit(limit).offset(offset)))

    @app.get(
        "/pending-actions",
        response_model=list[PendingActionRead],
        dependencies=[Depends(_check_api_token)],
    )
    def list_pending_actions(
        db: Annotated[Session, Depends(get_db)],
        include_resolved: bool = False,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> list[PendingAction]:
        query = select(PendingAction).order_by(PendingAction.created_at.desc()).limit(limit)
        if not include_resolved:
            query = query.where(PendingAction.status == "pending")
        return list(db.scalars(query))

    @app.patch(
        "/pending-actions/{action_id}",
        response_model=PendingActionRead,
        dependencies=[Depends(_check_api_token)],
    )
    def update_pending_action(
        action_id: int,
        payload: PendingActionUpdate,
        db: Annotated[Session, Depends(get_db)],
    ) -> PendingAction:
        action = db.get(PendingAction, action_id)
        if action is None:
            raise HTTPException(status_code=404, detail="Pending action not found")
        action.status = payload.status
        action.resolved_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(action)
        return action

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

    return app


def _session_for_engine(db_engine: Engine):
    with Session(db_engine, autoflush=False, expire_on_commit=False) as session:
        yield session


app = create_app()
