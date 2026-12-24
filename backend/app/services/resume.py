import json
import re
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from backend.app.schemas.resume import ResumeReviewResponse, StructuredResume

T = TypeVar("T", bound=BaseModel)
_GENERIC_WRITING_TOKENS = {
    "about", "application", "apply", "appreciate", "consideration", "dear",
    "excited", "hiring", "interest", "interested", "opportunity", "position",
    "regards", "role", "sincerely", "thank", "thanks", "team", "the", "this",
    "with", "would", "your", "you",
}


def parse_structured_json(text: str, model: type[T]) -> T:
    """Strictly parse one JSON object and reject unknown fields."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ValueError("AI response must be a JSON object")
    return model.model_validate(data)


strict_parse_json = parse_structured_json
parse_resume_json = parse_structured_json


def extract_resume_text(pdf_path: str | Path) -> str:
    """Extract PDF text with PyMuPDF, falling back to pdfplumber."""
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(path)
    try:
        import fitz  # PyMuPDF

        with fitz.open(path) as document:
            text = "\n".join(page.get_text("text") for page in document)
        if text.strip():
            return text.strip()
    except ImportError:
        pass

    try:
        import pdfplumber

        pages = []
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                pages.append(page.extract_text() or "")
        text = "\n".join(pages).strip()
        if text:
            return text
    except ImportError as exc:
        raise RuntimeError("Install pymupdf or pdfplumber to parse PDF resumes") from exc
    raise ValueError("Could not extract text from resume PDF")


def _tokens(value: object) -> set[str]:
    if not isinstance(value, str):
        return set()
    return {
        token.lower()
        for token in re.findall(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", value, flags=re.UNICODE)
        if len(token) >= 3 or token.isdigit()
    }


def _normalized_fact(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def validate_no_fabrication(
    tailored: StructuredResume | dict,
    base: StructuredResume | dict,
    *,
    context_text: str = "",
) -> ResumeReviewResponse:
    """Reject unsupported resume facts and substantive claims not grounded in source data."""
    tailored_obj = tailored if isinstance(tailored, StructuredResume) else StructuredResume.model_validate(tailored)
    base_obj = base if isinstance(base, StructuredResume) else StructuredResume.model_validate(base)
    base_text = json.dumps(base_obj.model_dump(exclude_defaults=True), ensure_ascii=False).lower()
    base_words = _tokens(base_text)
    context_words = _tokens(context_text)
    allowed_words = base_words | context_words | _GENERIC_WRITING_TOKENS
    issues: list[str] = []

    for field in ("summary", "headline"):
        value = getattr(tailored_obj, field)
        if value and not _tokens(value).issubset(allowed_words):
            issues.append(f"Unverified text found in {field}")
    if tailored_obj.contact != base_obj.contact:
        issues.append("Contact information differs from base resume")

    fact_fields = {
        "experience": ("title", "company", "location", "start_date", "end_date"),
        "education": ("degree", "institution", "location", "start_date", "end_date"),
        "certifications": ("name", "issuer", "date", "url"),
        "projects": ("name", "url"),
        "languages": ("language", "proficiency"),
    }
    for kind, fields in fact_fields.items():
        originals = [item.model_dump() for item in getattr(base_obj, kind)]
        for index, item in enumerate(getattr(tailored_obj, kind)):
            values = item.model_dump()
            if not any(
                all(
                    not values[field]
                    or _normalized_fact(values[field]) == _normalized_fact(original[field])
                    for field in fields
                )
                for original in originals
            ):
                issues.append(f"Unverified factual details in {kind}[{index}]")
            original_details = {
                _normalized_fact(detail)
                for original in originals
                for detail in original.get("details", [])
            }
            original_bullets = {
                _normalized_fact(bullet)
                for original in originals
                for bullet in original.get("bullets", [])
            }
            for field in ("details", "bullets"):
                if field in values:
                    allowed = original_details if field == "details" else original_bullets
                    if any(_normalized_fact(value) not in allowed for value in values[field]):
                        issues.append(f"Unverified content in {kind}[{index}].{field}")
            if kind in {"education", "projects"}:
                text = values.get("description", "")
                if text and not _tokens(text).issubset(base_words | context_words):
                    issues.append(f"Unverified content in {kind}[{index}].description")
    allowed_skills = {
        _normalized_fact(skill)
        for skill in base_obj.skills
    } | {
        _normalized_fact(tool)
        for project in base_obj.projects
        for tool in project.technologies
    }
    for skill in tailored_obj.skills:
        if _normalized_fact(skill) not in allowed_skills:
            issues.append(f"Skill not present in base resume: {skill}")

    for index, project in enumerate(tailored_obj.projects):
        base_technologies = {
            _normalized_fact(tool)
            for original in base_obj.projects
            for tool in original.technologies
        }
        if any(_normalized_fact(tool) not in base_technologies for tool in project.technologies):
            issues.append(f"Unverified tool in projects[{index}]")

    for index, item in enumerate(tailored_obj.experience):
        for bullet in item.bullets:
            tokens = _tokens(bullet)
            if tokens and not tokens.issubset(allowed_words):
                issues.append(f"Unverified content in experience[{index}].bullets")
                break

    return ResumeReviewResponse(valid=not issues, issues=issues)


validate_resume_against_base = validate_no_fabrication
