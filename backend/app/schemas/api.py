from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ProfilePayload(BaseModel):
    full_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    headline: str = ""
    summary: str = ""
    linkedin_url: str = ""
    portfolio_url: str = ""
    years_experience: int | None = Field(default=None, ge=0, le=100)


class ProfileRead(ProfilePayload):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class QABankPayload(BaseModel):
    question: str = Field(min_length=1, max_length=5000)
    answer: str = Field(default="", max_length=20000)
    category: str = Field(default="general", max_length=100)
    tags: list[str] = Field(default_factory=list, max_length=30)


class QABankRead(QABankPayload):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class SearchConfigPayload(BaseModel):
    name: str = Field(default="New search", max_length=200)
    enabled: bool = False
    platform: str = Field(default="manual", max_length=100)
    keywords: list[str] = Field(default_factory=list, max_length=50)
    locations: list[str] = Field(default_factory=list, max_length=50)
    job_titles: list[str] = Field(default_factory=list, max_length=50)
    filters: dict[str, Any] = Field(default_factory=dict)


class SearchConfigRead(SearchConfigPayload):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class ResumeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    original_filename: str
    mime_type: str
    is_primary: bool
    created_at: datetime
    updated_at: datetime


class ResumeUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ResumeContentUpdate(BaseModel):
    parsed_data: dict[str, Any]


class SecretPayload(BaseModel):
    value: str = Field(min_length=1, max_length=10000)


class SecretStatus(BaseModel):
    name: str
    configured: bool


class SecretTestResult(BaseModel):
    configured: bool
    valid: bool
    message: str


class AccountRead(BaseModel):
    platform: str
    name: str
    status: str
    checked_at: datetime | None = None
    message: str = ""


class AccountLoginResult(BaseModel):
    platform: str
    status: str
    message: str


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    external_id: str | None
    source: str
    title: str
    company: str
    location: str
    job_url: str
    description: str
    status: str
    match_score: float | None
    posted_at: datetime | None
    created_at: datetime
    details: dict[str, Any]


class ApplicationCreate(BaseModel):
    job_id: int = Field(ge=1)
    tracking_url: str = Field(default="", max_length=1500)


class ManualApplicationCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    company: str = Field(default="", max_length=300)
    location: str = Field(default="", max_length=300)
    job_url: str = Field(default="", max_length=1500)
    notes: str = Field(default="", max_length=20000)


class ApplicationUpdate(BaseModel):
    status: str | None = Field(default=None, min_length=1, max_length=50)
    notes: str | None = Field(default=None, max_length=20000)
    tracking_url: str | None = Field(default=None, max_length=1500)


class ApplicationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int | None
    status: str
    tracking_url: str
    notes: str
    form_state: dict[str, Any]
    form_snapshots: list[dict[str, Any]]
    applied_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SearchRunCreate(BaseModel):
    search_config_id: int | None = Field(default=None, ge=1)
    platform: str | None = Field(default=None, min_length=1, max_length=100)
    platforms: list[str] = Field(default_factory=list, max_length=6)
    config: SearchConfigPayload | None = None
    minimum_score: int | None = Field(default=None, ge=0, le=100)
    max_pages: int | None = Field(default=None, ge=1, le=1000)


class SearchRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    search_config_id: int | None
    platforms: list[str]
    status: str
    control: str
    settings: dict[str, Any]
    found_count: int
    queued_count: int
    skipped_count: int
    duplicate_count: int
    error: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class DashboardRead(BaseModel):
    total_jobs: int
    jobs_by_status: dict[str, int]
    jobs_by_source: dict[str, int]
    average_match_score: float | None
    active_search_runs: int
    latest_search_runs: list[SearchRunRead]


class PendingActionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int | None
    application_id: int | None
    action_type: str
    title: str
    message: str
    details: dict[str, Any]
    screenshot: str | None
    ai_suggestion: str | None
    timeout_seconds: int
    status: str
    created_at: datetime
    expires_at: datetime | None
    resolved_at: datetime | None


class PendingActionCreate(BaseModel):
    job_id: int | None = None
    application_id: int | None = None
    action_type: str = Field(default="human_review", min_length=1, max_length=100)
    title: str = Field(default="Action needed", min_length=1, max_length=300)
    message: str = Field(default="", max_length=20000)
    details: dict[str, Any] = Field(default_factory=dict)
    screenshot: str | None = Field(default=None, max_length=10_000_000)
    ai_suggestion: str | None = Field(default=None, max_length=20000)
    timeout_seconds: int | None = Field(default=None, ge=0, le=86400)


class PendingActionUpdate(BaseModel):
    status: str | None = Field(
        default=None, pattern="^(resolved|dismissed|answered|saved|skipped|stopped)$"
    )
    title: str | None = Field(default=None, min_length=1, max_length=300)
    action_type: str | None = Field(default=None, min_length=1, max_length=100)
    message: str | None = Field(default=None, max_length=20000)
    details: dict[str, Any] | None = None
    screenshot: str | None = Field(default=None, max_length=10_000_000)
    ai_suggestion: str | None = Field(default=None, max_length=20000)
    timeout_seconds: int | None = Field(default=None, ge=0, le=86400)


class PendingActionResolve(BaseModel):
    decision: str = Field(pattern="^(answer|save|skip|stop)$")
    answer: str = Field(default="", max_length=20000)


class SettingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    value: Any
    updated_at: datetime


class SettingUpdate(BaseModel):
    value: Any


class HealthRead(BaseModel):
    status: str
    version: str


class StatusRead(BaseModel):
    status: str
    database: str
    jobs: int
    applications: int
    pending_actions: int
