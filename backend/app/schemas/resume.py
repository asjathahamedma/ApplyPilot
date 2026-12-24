from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ContactInfo(StrictModel):
    full_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    linkedin_url: str = ""
    portfolio_url: str = ""


class Experience(StrictModel):
    title: str = ""
    company: str = ""
    location: str = ""
    start_date: str = ""
    end_date: str = ""
    bullets: list[str] = Field(default_factory=list)


class Education(StrictModel):
    degree: str = ""
    institution: str = ""
    location: str = ""
    start_date: str = ""
    end_date: str = ""
    details: list[str] = Field(default_factory=list)


class Project(StrictModel):
    name: str = ""
    description: str = ""
    url: str = ""
    technologies: list[str] = Field(default_factory=list)


class Certification(StrictModel):
    name: str = ""
    issuer: str = ""
    date: str = ""
    url: str = ""


class Language(StrictModel):
    language: str = ""
    proficiency: str = ""


class StructuredResume(StrictModel):
    contact: ContactInfo = Field(default_factory=ContactInfo)
    headline: str = ""
    summary: str = ""
    experience: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)


class ResumeParseResponse(StrictModel):
    resume_id: int
    content_text: str
    parsed_data: StructuredResume


class ResumeReviewRequest(StrictModel):
    base_resume_id: int | None = None


class ResumeReviewResponse(StrictModel):
    valid: bool
    issues: list[str] = Field(default_factory=list)


class CoverLetterRequest(StrictModel):
    resume_id: int
    job_title: str = Field(min_length=1)
    company: str = Field(min_length=1)
    job_description: str = ""


class CoverLetterDraft(StrictModel):
    status: Literal["placeholder"] = "placeholder"
    message: str = "Cover-letter generation will be implemented in a later tailoring phase."


class TailorRequest(BaseModel):
    resume_id: int | None = Field(default=None, ge=1)
    application_id: int | None = Field(default=None, ge=1)
    generate_cover_letter: bool = False


class TailoredResumeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int | None
    job_id: int | None
    resume_id: int | None
    content_data: dict
    output_path: str
    cover_letter: str
    diff_data: list[dict]
    status: str
    validation_issues: list[str]
    created_at: datetime


class TailoringModeUpdate(BaseModel):
    mode: Literal["auto", "tailor-and-ask", "never"]


class TailoredResumeDecision(BaseModel):
    decision: Literal["approve", "reject"]
