import json
from dataclasses import dataclass
from typing import Any

from backend.app.schemas.resume import StructuredResume
from backend.app.services.ai_provider import AIProvider
from backend.app.services.resume import validate_no_fabrication


@dataclass(frozen=True)
class TailoringResult:
    resume: StructuredResume
    validated: bool
    issues: list[str]


def _job_context(job: dict[str, Any]) -> str:
    return "\n".join(
        str(job.get(field) or "")
        for field in ("title", "company", "description")
    )[:12000]


def tailor_resume(
    provider: AIProvider | None,
    base: StructuredResume,
    job: dict[str, Any],
) -> TailoringResult:
    if provider is None:
        return TailoringResult(base, False, ["No AI provider is configured"])
    prompt = (
        "Tailor this resume for the job below. Return JSON only, matching the resume schema "
        "exactly. Use only candidate facts present in the base resume. Reorder or concisely "
        "rephrase existing skills and experience to improve relevance. Do not add, infer, "
        "or change any employer, job title, degree, certification, date, tool, skill, "
        "contact detail, achievement, or metric. Preserve all factual fields exactly. "
        "Do not copy job requirements into the candidate's qualifications.\n"
        f"JOB:\n{_job_context(job)}\n"
        f"BASE RESUME JSON:\n{json.dumps(base.model_dump(), ensure_ascii=False)}"
    )
    issues: list[str] = []
    for _attempt in range(2):
        try:
            candidate = StructuredResume.model_validate(provider.generate_json(prompt, max_attempts=1))
            review = validate_no_fabrication(candidate, base)
            if review.valid:
                return TailoringResult(candidate, True, [])
            issues = review.issues
        except Exception as exc:
            issues = [f"Tailoring attempt failed: {str(exc)[:300]}"]
    return TailoringResult(base, False, issues or ["Tailoring validation failed"])


def generate_cover_letter(
    provider: AIProvider | None,
    base: StructuredResume,
    job: dict[str, Any],
) -> tuple[str, list[str]]:
    if provider is None:
        return "", ["No AI provider is configured for cover-letter generation"]
    context = _job_context(job)
    prompt = (
        "Write a concise, professional cover letter for this job as a JSON object with one "
        'string field named "cover_letter". Use only candidate experience, skills, and '
        "education facts in the base resume. Do not claim any unlisted title, employer, "
        "degree, certification, date, tool, skill, achievement, or metric. The job title "
        "and company may be mentioned only as application context.\n"
        f"JOB:\n{context}\n"
        f"BASE RESUME JSON:\n{json.dumps(base.model_dump(), ensure_ascii=False)}"
    )
    issues: list[str] = []
    for _attempt in range(2):
        try:
            value = provider.generate_json(prompt, max_attempts=1).get("cover_letter")
            if not isinstance(value, str) or not value.strip():
                raise ValueError("AI returned an empty cover letter")
            review = validate_no_fabrication(
                StructuredResume(summary=value.strip()),
                base,
                context_text=f"{job.get('title', '')} {job.get('company', '')}",
            )
            if review.valid:
                return value.strip(), []
            issues = review.issues
        except Exception as exc:
            issues = [f"Cover-letter attempt failed: {str(exc)[:300]}"]
    return "", issues or ["Cover-letter validation failed"]
