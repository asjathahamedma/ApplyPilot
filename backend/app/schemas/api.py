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


class PendingActionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int | None
    action_type: str
    title: str
    message: str
    details: dict[str, Any]
    status: str
    created_at: datetime
    resolved_at: datetime | None


class PendingActionUpdate(BaseModel):
    status: str = Field(pattern="^(resolved|dismissed)$")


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
