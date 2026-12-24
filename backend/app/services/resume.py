import json
import re
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from backend.app.schemas.resume import ResumeReviewResponse, StructuredResume

T = TypeVar("T", bound=BaseModel)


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
        if len(token) >= 3
    }


def validate_no_fabrication(
    tailored: StructuredResume | dict,
    base: StructuredResume | dict,
) -> ResumeReviewResponse:
    """Check that every substantive tailor string is attributable to the base resume."""
    tailored_obj = tailored if isinstance(tailored, StructuredResume) else StructuredResume.model_validate(tailored)
    base_obj = base if isinstance(base, StructuredResume) else StructuredResume.model_validate(base)
    base_text = json.dumps(base_obj.model_dump(exclude_defaults=True), ensure_ascii=False).lower()
    base_words = _tokens(base_text)
    issues: list[str] = []

    for field in ("summary", "headline"):
        value = getattr(tailored_obj, field)
        if value and not _tokens(value).issubset(base_words):
            issues.append(f"Unverified text found in {field}")
    if tailored_obj.contact.full_name and (
        tailored_obj.contact.full_name.lower() not in base_obj.contact.full_name.lower()
        and base_obj.contact.full_name.lower() not in tailored_obj.contact.full_name.lower()
    ):
        issues.append("Contact name differs from base resume")

    for kind, items in (
        ("experience", tailored_obj.experience),
        ("education", tailored_obj.education),
        ("projects", tailored_obj.projects),
        ("certifications", tailored_obj.certifications),
    ):
        for index, item in enumerate(items):
            text = json.dumps(item.model_dump(exclude_defaults=True), ensure_ascii=False).lower()
            unknown = _tokens(text) - base_words
            if len(unknown) > 2:
                issues.append(f"Unverified content in {kind}[{index}]")

    for skill in tailored_obj.skills:
        if skill.lower() not in base_text:
            issues.append(f"Skill not present in base resume: {skill}")
    return ResumeReviewResponse(valid=not issues, issues=issues)


validate_resume_against_base = validate_no_fabrication
