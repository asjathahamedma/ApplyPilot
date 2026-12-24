import pytest
from pydantic import ValidationError

from backend.app.schemas.resume import StructuredResume
from backend.app.services.resume import parse_structured_json, validate_no_fabrication


def test_strict_resume_json_rejects_malformed_and_unknown_fields():
    with pytest.raises(ValueError, match="Invalid JSON"):
        parse_structured_json("{not json", StructuredResume)

    with pytest.raises(ValidationError):
        parse_structured_json(
            '{"contact":{"full_name":"Avery"},"invented_field":true}',
            StructuredResume,
        )


def test_resume_json_accepts_complete_minimal_shape():
    resume = parse_structured_json(
        '{"contact":{"full_name":"Avery Applicant","email":"avery@example.com"},'
        '"skills":["Python"]}',
        StructuredResume,
    )
    assert resume.contact.full_name == "Avery Applicant"
    assert resume.skills == ["Python"]


def test_no_fabrication_rejects_content_outside_base_resume():
    base = StructuredResume(
        contact={"full_name": "Avery Applicant"},
        skills=["Python", "SQL"],
        experience=[
            {
                "title": "Engineer",
                "company": "Example Co",
                "bullets": ["Built Python APIs"],
            }
        ],
    )
    tailored = StructuredResume(
        contact={"full_name": "Avery Applicant"},
        headline="Award-winning rocket scientist",
        summary="Led a Mars colony team",
        skills=["Python", "Quantum Computing"],
        experience=[
            {
                "title": "Engineer",
                "company": "Example Co",
                "bullets": ["Built Python APIs"],
            }
        ],
    )

    result = validate_no_fabrication(tailored, base)
    assert result.valid is False
    assert result.issues
