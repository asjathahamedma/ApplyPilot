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


def test_no_fabrication_checks_employers_titles_degrees_certifications_dates_tools_and_skills():
    base = StructuredResume(
        experience=[{
            "title": "Software Engineer",
            "company": "Northwind",
            "start_date": "2020",
            "end_date": "2023",
            "bullets": ["Built Python services"],
        }],
        education=[{"degree": "BS Computer Science", "institution": "State University"}],
        certifications=[{"name": "Cloud Associate", "issuer": "Cloud Org", "date": "2022"}],
        projects=[{"name": "Metrics", "technologies": ["Python", "PostgreSQL"]}],
        skills=["Python", "SQL"],
    )
    invalid_resumes = [
        base.model_copy(update={
            "experience": [base.experience[0].model_copy(update={"company": "Contoso"})],
        }),
        base.model_copy(update={
            "experience": [base.experience[0].model_copy(update={"title": "Principal Engineer"})],
        }),
        base.model_copy(update={
            "education": [base.education[0].model_copy(update={"degree": "PhD Computer Science"})],
        }),
        base.model_copy(update={
            "certifications": [base.certifications[0].model_copy(update={"name": "Cloud Architect"})],
        }),
        base.model_copy(update={
            "experience": [base.experience[0].model_copy(update={"start_date": "2018"})],
        }),
        base.model_copy(update={
            "projects": [base.projects[0].model_copy(update={"technologies": ["Python", "Kubernetes"]})],
        }),
        base.model_copy(update={"skills": ["Python", "Kubernetes"]}),
    ]
    for tailored in invalid_resumes:
        result = validate_no_fabrication(tailored, base)
        assert not result.valid
        assert result.issues


def test_no_fabrication_allows_job_context_in_a_cover_letter_without_allowing_new_claims():
    base = StructuredResume(
        summary="Built Python services for production teams",
        skills=["Python"],
    )
    contextual_letter = StructuredResume(
        summary="I am excited about the Software Engineer opportunity at Northwind. "
        "I built Python services for production teams."
    )
    assert validate_no_fabrication(
        contextual_letter, base, context_text="Software Engineer Northwind"
    ).valid
    fabricated_letter = StructuredResume(
        summary="I am excited about the Software Engineer opportunity at Northwind. "
        "I built Python services and managed 50 engineers."
    )
    assert not validate_no_fabrication(
        fabricated_letter, base, context_text="Software Engineer Northwind"
    ).valid
